"""What this computer has, what is free right now, and how much of it the terminal may use."""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import sys
from pathlib import Path

from .core.errors import ApertureError

log = logging.getLogger(__name__)
IN_BROWSER = sys.platform == "emscripten"
CGROUP = Path("/sys/fs/cgroup")
NEED_MB = 300  # free memory below which a heavy calculation is not started
DISK_RESERVE_MB = 200  # kept free, so that the system and your own portfolios and notes can still be saved


def _cgroup(name: str) -> list[str]:
    """A container's own limit, which is often far below what the host reports."""
    try:
        return (CGROUP / name).read_text().split()
    except OSError:
        return []


def cores() -> int:
    """Processor cores this program may use."""
    n = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
    quota = _cgroup("cpu.max")
    if len(quota) == 2 and quota[0].isdigit():
        n = min(n, max(1, int(quota[0]) // int(quota[1])))
    return max(1, n)


def memory() -> tuple[float, float] | None:
    """Total and free memory in MB. None inside a web page, which is not told."""
    import psutil

    vm = psutil.virtual_memory()
    if vm is None:
        return None
    total, free = vm.total, vm.available
    limit, used = _cgroup("memory.max"), _cgroup("memory.current")
    if limit and limit[0].isdigit() and int(limit[0]) < total:
        total = int(limit[0])
        stats = _cgroup("memory.stat")  # file cache counts as used there, but is given back on demand
        cache = int(stats[stats.index("inactive_file") + 1]) if "inactive_file" in stats else 0
        free = min(free, max(0, total - int(used[0]) + cache)) if used else min(free, total)
    return total / 2**20, free / 2**20


def disk_free_mb(path: Path) -> float | None:
    if IN_BROWSER:
        return None
    try:
        return shutil.disk_usage(path).free / 2**20
    except OSError:
        return None


def need_space(path: Path, mb: float, what: str) -> None:
    """Refuse before writing when that would leave too little room on the disk."""
    free = disk_free_mb(path)
    if free is not None and free < mb + DISK_RESERVE_MB:
        raise ApertureError(f"The disk has only {free:,.0f} MB free, so {what}. Free some space and try again.")


def suited(cores: int, total_mb: float, free_mb: float) -> dict[str, int]:
    """Limits for a computer. 4 cores and 16 GB, mostly free, give 2 jobs of 2 threads, 4096 MB and 512 MB."""
    def within(low, value, high):
        return int(max(low, min(value, high)))
    return {"workers": within(1, cores // 2, 4) if total_mb >= 3000 else 1, "threads": within(1, cores // 2, 2),
            "memory": within(512, min(total_mb / 4, free_mb / 2), 4096), "duckdb": within(128, min(total_mb / 32, free_mb / 8), 1024)}


def limits() -> dict[str, int]:
    total, free = memory() or (4096, 2048)
    return suited(cores(), total, free)


def threads() -> int:
    """Threads for one calculation."""
    return suited(cores(), 4096, 4096)["threads"]


def limit_libraries() -> None:
    """Keep numerical libraries from taking every core. They read this once, when first imported; your own values win."""
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        os.environ.setdefault(name, str(threads()))


class Gate:
    """Admits heavy calculations: fewer at once while the computer is busy, none while memory is nearly used up."""

    def __init__(self, workers: int, release, measure=memory):
        self.workers, self.release, self.measure = max(1, workers), release, measure
        self.running = 0
        self.others_cpu = 0.0  # share of the processor used by other programs, 0 to 1
        self._freed = asyncio.Event()

    def free_mb(self) -> float | None:
        m = self.measure()
        return m[1] if m else None

    @property
    def limit(self) -> int:
        free = self.free_mb()
        return 1 if self.others_cpu > 0.75 or free is not None and free < 3 * NEED_MB else self.workers

    async def __aenter__(self) -> None:
        while self.running >= self.limit:
            self._freed.clear()
            await self._freed.wait()
        free = self.free_mb()
        if free is not None and free < NEED_MB:
            self.release()
            free = self.free_mb()
            if free < NEED_MB:
                raise ApertureError(f"This computer has only {free:,.0f} MB of memory free, so the calculation was not started. Close other programs and try again.")
        self.running += 1

    async def __aexit__(self, *_) -> None:
        self.running -= 1
        self._freed.set()

import asyncio

import fakeworld
import pytest

from aperture.config import Settings
from aperture.terminal import Terminal


@pytest.fixture
def settings(tmp_path, monkeypatch):
    for k in ("APERTURE_CONTACT", "APERTURE_OFFLINE"):
        monkeypatch.delenv(k, raising=False)
    return Settings(home=tmp_path, contact="tests@example.org")


@pytest.fixture
async def terminal(settings, monkeypatch):
    t = Terminal(settings, fakeworld.transport())
    no_waiting(t)
    await t.start()
    await t._tasks[0]  # the listed universe
    yield t
    await t.close()


@pytest.fixture(scope="session")
def shared_home(tmp_path_factory):
    return tmp_path_factory.mktemp("shared")


def no_waiting(t):
    """Provider pacing protects real services; the fake world needs none."""
    for p in t.providers.items.values():
        p.http._limiter.per_second, p.http._limiter.burst, p.http._limiter._tokens = 1e6, 10**6, 1e6


@pytest.fixture
def no_sleep(monkeypatch):
    waits = []
    real = asyncio.sleep

    async def fake(s, *a):
        waits.append(s)
        await real(0)
    monkeypatch.setattr("aperture.core.http.asyncio.sleep", fake)
    return waits

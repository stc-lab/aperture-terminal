"""Local sentence embeddings: all-MiniLM-L6-v2 (Apache-2.0) on ONNX Runtime, CPU only.

The model is downloaded once, on explicit request, verified against a pinned SHA-256 and unloaded after
ten idle minutes. Search still works without it, using full-text ranking alone.
"""

from __future__ import annotations

import hashlib
import io
import logging
import tarfile
import threading
import time
from pathlib import Path

import httpx
import numpy as np

from .. import machine
from ..config import IN_BROWSER
from ..core.errors import ApertureError, ProviderUnavailable

log = logging.getLogger(__name__)
MODEL_ID = "all-MiniLM-L6-v2"
MODEL_URL = "https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz"
MODEL_SHA256 = "913d7300ceae3b2dbc2c50d1de4baacab4be7b9380491c27fab7418616a16ec3"
DIM, MAX_TOKENS, IDLE_SECONDS = 384, 256, 600
FILES = ("model.onnx", "tokenizer.json")


class Embedder:
    def __init__(self, models_dir: Path, offline: bool = False):
        self.dir, self.offline = models_dir / MODEL_ID, offline
        self._session = self._tokenizer = None
        self._lock, self._used = threading.Lock(), 0.0

    @property
    def installed(self) -> bool:
        return all((self.dir / f).exists() for f in FILES)

    @property
    def loaded(self) -> bool:
        return self._session is not None

    def install(self) -> None:
        if self.installed:
            return
        if IN_BROWSER:
            raise ApertureError("The embedding model needs the installed version of Aperture. Keyword search works here.")
        if self.offline:
            raise ProviderUnavailable("offline mode is on")
        machine.need_space(self.dir.parent, 400, "the model was not downloaded")
        digest, buf = hashlib.sha256(), io.BytesIO()
        try:
            with httpx.stream("GET", MODEL_URL, timeout=60) as r:
                r.raise_for_status()
                for chunk in r.iter_bytes():
                    digest.update(chunk)
                    buf.write(chunk)
                    if buf.tell() > 200 * 2**20:
                        raise ApertureError("model download larger than expected")
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(f"model download failed ({type(exc).__name__})") from exc
        if digest.hexdigest() != MODEL_SHA256:
            raise ApertureError("model checksum mismatch; nothing was installed")
        self.dir.mkdir(parents=True, exist_ok=True)
        buf.seek(0)
        with tarfile.open(fileobj=buf, mode="r:gz") as tar:
            for member in tar:
                name = Path(member.name).name
                if member.isfile() and name in FILES:  # only known names, never archive paths
                    tmp = self.dir / (name + ".tmp")
                    tmp.write_bytes(tar.extractfile(member).read())
                    tmp.replace(self.dir / name)
        if not self.installed:
            raise ApertureError("model archive did not contain the expected files")

    def _load(self) -> None:
        import onnxruntime as ort
        from tokenizers import Tokenizer

        options = ort.SessionOptions()
        options.intra_op_num_threads = machine.threads()
        options.enable_cpu_mem_arena = False  # give memory back after each batch
        self._session = ort.InferenceSession(str(self.dir / "model.onnx"), options, providers=["CPUExecutionProvider"])
        self._tokenizer = Tokenizer.from_file(str(self.dir / "tokenizer.json"))
        self._tokenizer.enable_truncation(MAX_TOKENS)
        self._tokenizer.enable_padding()

    def encode(self, texts: list[str], batch: int = 16) -> np.ndarray:
        if not self.installed:
            raise ApertureError("Embedding model is not installed. Run MODEL INSTALL (one 79 MB download).")
        out = np.empty((len(texts), DIM), np.float32)
        with self._lock:
            if self._session is None:
                self._load()
            order = np.argsort([len(t) for t in texts])  # similar lengths together, so less padding
            for i in range(0, len(texts), batch):
                pick = order[i:i + batch]
                enc = self._tokenizer.encode_batch([texts[j] for j in pick])
                ids = np.array([e.ids for e in enc], np.int64)
                mask = np.array([e.attention_mask for e in enc], np.int64)
                hidden = self._session.run(None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)})[0]
                m = mask[..., None].astype(np.float32)
                v = (hidden * m).sum(1) / np.clip(m.sum(1), 1e-9, None)
                out[pick] = v / np.clip(np.linalg.norm(v, axis=1, keepdims=True), 1e-9, None)
            self._used = time.monotonic()
        return out

    def unload_if_idle(self, force: bool = False) -> bool:
        with self._lock:
            if self._session is not None and (force or time.monotonic() - self._used > IDLE_SECONDS):
                self._session = self._tokenizer = None
                return True
        return False

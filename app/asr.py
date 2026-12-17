"""GigaAM model registry: download (HF) + sherpa-onnx loading + decode."""
import logging
import threading
from pathlib import Path

import numpy as np

from paths import MODELS_DIR

log = logging.getLogger(__name__)

# id -> registry entry. All nemo_ctc models load via OfflineRecognizer.from_nemo_ctc.
MODELS = {
    "gigaam-multilingual": {
        "label": "GigaAM Multilingual  (RU + EN-terms, recommended)",
        "repo": "i2z1/gigaam-multilingual-ctc-onnx-int8",
        "files": ["model.int8.onnx", "tokens.txt"],
        "type": "nemo_ctc",
        "size": "~215 MB",
        "ram": "~410 MB",
    },
    "gigaam-v3-ru": {
        "label": "GigaAM v3 CTC  (RU only, most accurate RU)",
        "repo": "csukuangfj/sherpa-onnx-nemo-ctc-giga-am-v3-russian-2025-12-16",
        "files": ["model.int8.onnx", "tokens.txt"],
        "type": "nemo_ctc",
        "size": "~225 MB",
        "ram": "~420 MB",
    },
}


def model_dir(mid: str) -> Path:
    d = MODELS_DIR / mid
    d.mkdir(parents=True, exist_ok=True)
    return d


def is_downloaded(mid: str) -> bool:
    d = model_dir(mid)
    return all((d / f).exists() for f in MODELS[mid]["files"])


def download_model(mid: str, progress=None) -> Path:
    """Blocking download. progress(str) for UI. Returns model dir."""
    from huggingface_hub import hf_hub_download

    info = MODELS[mid]
    d = model_dir(mid)
    for f in info["files"]:
        target = d / f
        if target.exists():
            continue
        if progress:
            progress(f"downloading {f} ({info['size']})...")
        hf_hub_download(
            repo_id=info["repo"],
            filename=f,
            local_dir=str(d),
        )
    return d


class Engine:
    """Holds one loaded recognizer; lazy-loads and swaps on config change."""

    def __init__(self, model_id: str, num_threads: int = 2):
        self.model_id = model_id
        self.num_threads = num_threads
        self._rec = None
        self._lock = threading.Lock()

    @property
    def loaded(self) -> bool:
        return self._rec is not None

    def load(self, model_id: str | None = None):
        with self._lock:
            mid = model_id or self.model_id
            if self._rec is not None and self.model_id == mid:
                return
            if not is_downloaded(mid):
                raise RuntimeError(f"model {mid} is not downloaded")
            d = model_dir(mid)
            info = MODELS[mid]
            if info["type"] == "nemo_ctc":
                import sherpa_onnx

                self._rec = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
                    model=str(d / "model.int8.onnx"),
                    tokens=str(d / "tokens.txt"),
                    num_threads=self.num_threads,
                    provider="cpu",
                )
            self.model_id = mid
            log.info("recognizer loaded: %s", mid)

    def decode(self, samples: np.ndarray) -> str:
        """samples: mono float32 16 kHz -> recognized text."""
        with self._lock:
            if self._rec is None:
                raise RuntimeError("recognizer not loaded")
            stream = self._rec.create_stream()
            stream.accept_waveform(16000, np.ascontiguousarray(samples, dtype=np.float32))
            self._rec.decode_stream(stream)
            return (stream.result.text or "").strip()

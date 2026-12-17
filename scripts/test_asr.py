"""ASR sanity test: decode bundled Russian test wav with each downloaded model.

Usage: python scripts/test_asr.py [path.wav]
"""
import sys
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "app"))
import asr  # noqa: E402


def load_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        assert w.getnchannels() == 1, "need mono wav"
        data = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
    sr = w.getframerate()
    x = data.astype(np.float32) / 32768.0
    if sr != 16000:  # naive linear resample
        idx = np.linspace(0, len(x) - 1, int(len(x) * 16000 / sr))
        x = np.interp(idx, np.arange(len(x)), x).astype(np.float32)
    return x


def main():
    wav = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    if wav is None:  # grab a test wav from the GigaAM v3 repo
        from huggingface_hub import hf_hub_download
        wav = Path(hf_hub_download(
            asr.MODELS["gigaam-v3-ru"]["repo"],
            "test_wavs/example.wav", local_dir=str(asr.model_dir("_test"))))
        # local_dir puts files under a subfolder mirroring the repo
        alt = asr.model_dir("_test") / "test_wavs" / "example.wav"
        if alt.exists():
            wav = alt
    samples = load_wav(wav)
    print(f"audio: {wav} ({len(samples)/16000:.1f}s)")
    for mid in asr.MODELS:
        if not asr.is_downloaded(mid):
            print(f"[{mid}] SKIP - not downloaded")
            continue
        eng = asr.Engine(mid)
        eng.load(mid)
        text = eng.decode(samples)
        print(f"[{mid}] -> {text!r}")


if __name__ == "__main__":
    main()

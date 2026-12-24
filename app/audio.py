"""Push-to-talk microphone capture with live level metering."""
import collections
import logging

import numpy as np
import sounddevice as sd

log = logging.getLogger(__name__)

SAMPLE_RATE = 16000
BLOCK = 160  # 10 ms
N_BINS = 24  # overlay columns


def _err_text(e: Exception) -> str:
    """Full error description incl. PortAudio code, for the log."""
    code = getattr(e, "error_code", None)
    name = type(e).__name__
    return f"{name}(code={code}): {e}"


def probe_input(device=None) -> tuple[bool, str]:
    """Try to open+close an input stream. Returns (ok, error_text).

    This both reveals device/privacy problems and makes Windows register the
    app under Settings -> Privacy -> Microphone -> desktop apps.
    """
    try:
        with sd.InputStream(
            samplerate=SAMPLE_RATE, blocksize=BLOCK, channels=1,
            dtype="float32", device=device,
        ):
            pass
        return True, ""
    except Exception as e:  # noqa: BLE001
        return False, _err_text(e)


def log_diagnostics(device=None) -> None:
    """Dump the whole audio environment to the log so it can be sent for
    remote debugging of 'no microphone' issues."""
    log.info("=== AUDIO DIAGNOSTICS begin ===")
    try:
        pa_ver = getattr(sd, "get_portaudio_version", lambda: "?")()
        log.info("sounddevice=%s portaudio=%s numpy=%s",
                 sd.__version__, pa_ver, np.__version__)
    except Exception as e:  # noqa: BLE001
        log.warning("version query failed: %s", _err_text(e))
    try:
        log.info("default.device=%s", sd.default.device)
    except Exception as e:  # noqa: BLE001
        log.warning("default.device failed: %s", _err_text(e))
    try:
        log.info("hostapis: %s",
                 [(i, h["name"]) for i, h in enumerate(sd.query_hostapis())])
        devs = sd.query_devices()
        log.info("devices total=%d", len(devs))
        for i, d in enumerate(devs):
            log.info("  [%d] in=%d out=%d hostapi=%r name=%r default=%s",
                     i, d["max_input_channels"], d["max_output_channels"],
                     d["hostapi"], d["name"],
                     (i == sd.default.device[0], i == sd.default.device[1]))
    except Exception as e:  # noqa: BLE001
        log.error("query_devices failed: %s", _err_text(e))
    ok, err = probe_input(device)
    log.info("probe_input(device=%r) -> %s %s",
             device, "OK" if ok else "FAIL", err)
    log.info("=== AUDIO DIAGNOSTICS end ===")


class Recorder:
    def __init__(self, device=None):
        self.device = device
        self._stream = None
        self._chunks: list[np.ndarray] = []
        self.levels = collections.deque([0.0] * N_BINS, maxlen=N_BINS)
        self.recording = False
        self.last_error = ""

    def _callback(self, indata, frames, t, status):
        if status:
            log.debug("audio status: %s", status)
        mono = indata[:, 0].astype(np.float32, copy=True)
        self._chunks.append(mono)
        # log-spaced spectrum bins for the overlay meter
        win = mono * np.hanning(len(mono))
        mag = np.abs(np.fft.rfft(win, n=1024))
        edges = np.logspace(np.log10(2), np.log10(mag.size - 1), N_BINS + 1).astype(int)
        vals = []
        for i in range(N_BINS):
            seg = mag[edges[i]:max(edges[i + 1], edges[i] + 1)]
            vals.append(float(np.mean(seg)) if seg.size else 0.0)
        vals = np.asarray(vals, dtype=np.float64)
        vals = np.log1p(vals * 40.0)
        vals = vals / max(vals.max(), 1e-6) if vals.max() > 0.08 else vals * 0.0
        for i, v in enumerate(vals):
            self.levels[i] = max(self.levels[i] * 0.78, min(float(v), 1.0))

    def start(self) -> bool:
        if self._stream is not None:
            return True
        self._chunks = []
        self.levels = collections.deque([0.0] * N_BINS, maxlen=N_BINS)
        try:
            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                blocksize=BLOCK,
                channels=1,
                dtype="float32",
                device=self.device,
                callback=self._callback,
            )
            self._stream.start()
            self.last_error = ""
        except Exception as e:  # noqa: BLE001
            self.last_error = _err_text(e)
            log.error("mic open failed device=%r -> %s", self.device, self.last_error)
            self._stream = None
            return False
        self.recording = True
        return True

    def stop(self) -> np.ndarray | None:
        """Stop capture and return mono float32 samples (may be empty)."""
        self.recording = False
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:  # noqa: BLE001
                pass
            self._stream = None
        if not self._chunks:
            return None
        audio = np.concatenate(self._chunks)
        self._chunks = []
        return audio


def list_input_devices() -> list[tuple[int, str]]:
    out = []
    try:
        for i, d in enumerate(sd.query_devices()):
            if d["max_input_channels"] > 0:
                mark = "*" if i == sd.default.device[0] else " "
                out.append((i, f"{mark}[{i}] {d['name']}"))
    except Exception:  # noqa: BLE001
        pass
    return out

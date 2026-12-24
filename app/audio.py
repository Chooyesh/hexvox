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


def _open_attempts(device=None):
    """Yield (device, rate, channels, blocksize) combos to try, most-likely-first.

    Starts with the exact legacy request (so healthy machines are unchanged), then
    falls back across host APIs (WASAPI > DirectSound > MME > WDM-KS) and parameters
    (default period blocksize=0, native sample rate, 2-channel) — this self-heals on
    fragile drivers like Intel Smart Sound (SST) over MME (MME error 11).
    """
    yield (device, SAMPLE_RATE, 1, BLOCK)
    yield (device, SAMPLE_RATE, 1, 0)
    try:
        devs = sd.query_devices()
        has = sd.query_hostapis()

        def hname(i):
            return has[devs[i]["hostapi"]]["name"]

        def pref(i):
            n = hname(i)
            return 0 if "WASAPI" in n else 1 if "DirectSound" in n else 2 if "MME" in n else 3

        inputs = [i for i, d in enumerate(devs) if d["max_input_channels"] > 0]
        if device is not None and device in inputs:
            inputs.remove(device)
        inputs.sort(key=lambda i: (pref(i), i))
        for i in inputs[:14]:  # bound the scan
            d = devs[i]
            dr = int(d.get("default_samplerate") or SAMPLE_RATE)
            mc = max(1, int(d.get("max_input_channels") or 1))
            # WASAPI shared mode needs the device's NATIVE rate (and often its mix
            # channel count); 16 kHz is rejected with "Invalid sample rate". So try
            # native rate first (mono, then stereo), 16 kHz only as a last resort.
            yield (i, dr, 1, 0)
            if mc >= 2:
                yield (i, dr, 2, 0)
            if dr != SAMPLE_RATE:
                yield (i, SAMPLE_RATE, 1, 0)
    except Exception:  # noqa: BLE001
        pass


def probe_input(device=None) -> tuple[bool, str]:
    """Try to open+close an input stream over the fallback matrix. Returns (ok, detail).

    This reveals device/driver/privacy problems and makes Windows register the app
    under Settings -> Privacy -> Microphone -> desktop apps.
    """
    last = "no input devices"
    for dev, rate, ch, block in _open_attempts(device):
        try:
            with sd.InputStream(samplerate=rate, blocksize=block, channels=ch,
                                dtype="float32", device=dev):
                pass
            return True, f"ok[dev={dev} r={rate} c={ch} b={block}]"
        except Exception as e:  # noqa: BLE001
            last = f"[dev={dev} r={rate} c={ch} b={block}] {_err_text(e)}"
    return False, last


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
        self._capture_rate = SAMPLE_RATE

    def _callback(self, indata, frames, t, status):
        if status:
            log.debug("audio status: %s", status)
        ch0 = indata[:, 0].astype(np.float32, copy=True)
        if self._capture_rate and self._capture_rate != SAMPLE_RATE and frames > 1:
            n_out = int(round(frames * SAMPLE_RATE / self._capture_rate))
            mono = np.interp(np.linspace(0, frames - 1, n_out), np.arange(frames), ch0).astype(np.float32)
        else:
            mono = ch0
        if mono.size == 0:
            return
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
        errs = []
        for dev, rate, ch, block in _open_attempts(self.device):
            st = None
            try:
                st = sd.InputStream(samplerate=rate, blocksize=block, channels=ch,
                                    dtype="float32", device=dev, callback=self._callback)
                st.start()
            except Exception as e:  # noqa: BLE001
                if st is not None:
                    try:
                        st.close()
                    except Exception:  # noqa: BLE001
                        pass
                errs.append(f"[dev={dev} r={rate} c={ch} b={block}] {_err_text(e)}")
                continue
            self._stream = st
            self._capture_rate = rate
            self.last_error = ""
            log.info("mic opened: device=%r rate=%d ch=%d block=%d", dev, rate, ch, block)
            self.recording = True
            return True
        self._stream = None
        self.last_error = " | ".join(errs[-3:]) if errs else "no candidates"
        log.error("mic open failed after %d attempts; last: %s", len(errs), self.last_error)
        return False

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

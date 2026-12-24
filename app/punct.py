"""Offline punctuation restoration for ASR output (onnxruntime, no torch).

Levels (one settings dropdown):
  off      -> text as-is
  eco      -> heuristic only (no model, 0 MB, instant)
  balanced -> Horizon-Labs/punctuation-restoration-small (int8 ONNX)
  max      -> Horizon-Labs/punctuation-restoration-base  (int8 ONNX)

The models are multilingual token-classification (ModernBERT/mmBERT), Apache-2.0,
and label each word-end with one of: none / . / , / ? / - / :  (no truecasing,
no '!'). Capitalization is added by a light rule after sentence boundaries.
"""
import json
import logging
import re
import threading

import numpy as np

from paths import MODELS_DIR

log = logging.getLogger(__name__)

# HF repo + local folder for each punct model asset
PUNCT_MODELS = {
    "small": {"repo": "Horizon-Labs/punctuation-restoration-small",
              "dir": "punct-mmbert-small", "size": "~270 MB"},
    "base": {"repo": "Horizon-Labs/punctuation-restoration-base",
             "dir": "punct-mmbert-base", "size": "~500 MB"},
}
# files needed at inference (tokenizer.json carries the vocab; config.json the labels)
PUNCT_FILES = ["onnx/model_quantized.onnx", "config.json", "tokenizer.json",
               "tokenizer_config.json", "special_tokens_map.json"]

# level -> (which model or None, confidence threshold)
LEVELS = {
    "off": None,
    "eco": ("eco", 0.0),
    "balanced": ("small", 0.55),
    "max": ("base", 0.40),
}
LEVEL_LABELS = {"off": "Выкл", "eco": "Эконом", "balanced": "Баланс", "max": "Максимум"}

_MARKS = re.compile(r"[.,;:!?。，、；：！？؟،¿¡…।॥۔።፣፧]")
_LABEL_MARK = {"1": ".", "2": ",", "3": "?", "4": " — ", "5": ":"}
# conservative set for the eco heuristic (subordinating/contrastive conjunctions)
_ECO_COMMA = re.compile(r"(?<!\w)(а|но|даже|однако|поэтому|зато|если|когда|чтобы|что|как|котор\w+)(?!\w)")


def _strip_marks(t: str) -> str:
    """Remove existing punctuation marks, but keep .,: inside numbers (3.14, 10:30)."""
    def repl(m):
        ch, i = m.group(), m.start()
        if ch in ".," and 0 < i < len(t) - 1 and t[i - 1].isdigit() and t[i + 1].isdigit():
            return ch
        if ch == ":" and 0 < i < len(t) - 1 and t[i - 1].isdigit() and t[i + 1].isdigit():
            return ch
        return ""
    return _MARKS.sub(repl, t)


def _capitalize(text: str) -> str:
    text = text[:1].upper() + text[1:]
    return re.sub(r"([.?!]\s+)([а-яёa-z])", lambda m: m.group(1) + m.group(2).upper(), text)


def _finalize(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([,.\-:?!])", r"\1", text)  # no space before a mark
    return _capitalize(text)


# ---------------- heuristic (eco / fallback) ----------------
def heuristic(text: str) -> str:
    """No-model punctuation: commas before common conjunctions, one final period,
    sentence capitalization. Used by `eco` and as a fallback when the model fails."""
    text = re.sub(r"\s+", " ", _strip_marks(text)).strip()
    if not text:
        return text
    text = _ECO_COMMA.sub(lambda m: ", " + m.group(1), text)
    if text and text[-1] not in ".?!":
        text += "."
    return _finalize(text)


# ---------------- ONNX model punctuator ----------------
class Punctuator:
    """Lazily loads one ModernBERT punct ONNX per `which` and restores marks."""

    def __init__(self, num_threads: int = 2):
        self.num_threads = max(1, int(num_threads or 2))
        self._sessions: dict[str, object] = {}
        self._toks: dict[str, object] = {}
        self._labels: dict[str, dict] = {}
        self._lock = threading.Lock()

    # ---- asset management ----
    @staticmethod
    def model_dir(which: str):
        return MODELS_DIR / PUNCT_MODELS[which]["dir"]

    @classmethod
    def is_downloaded(cls, which: str) -> bool:
        d = cls.model_dir(which)
        return all((d / f).exists() for f in PUNCT_FILES)

    @classmethod
    def download(cls, which: str, progress=None) -> None:
        from huggingface_hub import hf_hub_download
        d = cls.model_dir(which)
        d.mkdir(parents=True, exist_ok=True)
        for f in PUNCT_FILES:
            if (d / f).exists():
                continue
            if progress:
                progress(f)
            hf_hub_download(repo_id=PUNCT_MODELS[which]["repo"], filename=f, local_dir=str(d))

    # ---- inference ----
    def _ensure(self, which: str):
        if which in self._sessions:
            return
        with self._lock:
            if which in self._sessions:
                return
            import onnxruntime as ort
            from tokenizers import Tokenizer
            d = self.model_dir(which)
            so = ort.SessionOptions()
            so.intra_op_num_threads = self.num_threads
            so.inter_op_num_threads = 1
            sess = ort.InferenceSession(str(d / "onnx" / "model_quantized.onnx"), so,
                                        providers=["CPUExecutionProvider"])
            tok = Tokenizer.from_file(str(d / "tokenizer.json"))
            cfg = json.loads((d / "config.json").read_text(encoding="utf-8"))
            self._sessions[which] = sess
            self._toks[which] = tok
            self._labels[which] = {int(k): v for k, v in cfg["id2label"].items()}
            log.info("punct model loaded: %s", which)

    def _labels_at(self, which: str, text: str, threshold: float,
                   chunk: int = 400, overlap: int = 50) -> dict[int, str]:
        sess, tok, id2label = self._sessions[which], self._toks[which], self._labels[which]
        enc = tok.encode(text, add_special_tokens=False)
        ids, offs = enc.ids, enc.offsets
        cls_id = tok.token_to_id("<bos>") or 2
        sep_id = tok.token_to_id("<eos>") or 1
        in_names = {i.name for i in sess.get_inputs()}
        out, start = {}, 0
        while start < len(ids):
            end = min(len(ids), start + chunk)
            x = np.array([[cls_id] + ids[start:end] + [sep_id]], dtype=np.int64)
            feed = {"input_ids": x}
            if "attention_mask" in in_names:
                feed["attention_mask"] = np.ones_like(x)
            logits = sess.run(["logits"], feed)[0][0, 1:-1]
            pred = logits.argmax(-1)
            prob = np.exp(logits - logits.max(-1, keepdims=True))
            prob = prob / prob.sum(-1, keepdims=True)
            keep_to = end if end == len(ids) else end - overlap
            for k in range(start, keep_to):
                if float(prob[k - start, pred[k - start]]) < threshold:
                    continue
                lab = id2label[int(pred[k - start])]
                if lab == "0":
                    continue
                s, e = offs[k]
                if e > s:
                    out[e] = lab
            if end == len(ids):
                break
            start = keep_to
        return out

    def restore_model(self, which: str, text: str, threshold: float) -> str:
        self._ensure(which)
        text = re.sub(r"\s+", " ", _strip_marks(text)).strip()
        if not text:
            return text
        labs = self._labels_at(which, text, threshold)
        res, prev = [], 0
        for e in sorted(labs):
            if not (e == len(text) or text[e] == " "):
                continue  # mark only at word boundaries
            res.append(text[prev:e] + _LABEL_MARK.get(labs[e], labs[e]))
            prev = e
        return _finalize("".join(res) + text[prev:])


# ---------------- top-level dispatcher ----------------
def restore(text: str, level: str, punctuator: "Punctuator | None" = None,
            num_threads: int = 2) -> str:
    """Apply the configured level. Falls back to `eco` if the model is missing/broken."""
    if level == "off" or not text.strip():
        return text
    spec = LEVELS.get(level)
    if spec is None or spec[0] == "eco":
        return heuristic(text)
    which, thr = spec
    try:
        pu = punctuator or Punctuator(num_threads)
        if not pu.is_downloaded(which):
            log.warning("punct model %r not downloaded -> heuristic fallback", which)
            return heuristic(text)
        return pu.restore_model(which, text, thr)
    except Exception as e:  # noqa: BLE001
        log.exception("punct restore failed -> heuristic fallback")
        return heuristic(text)

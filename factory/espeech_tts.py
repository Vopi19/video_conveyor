"""Russian narrator voice: ESpeech-TTS (F5-TTS fine-tune, Apache-2.0) cloned from a short sample.

Runs in its own environment (.venv-tts, Python 3.12 + PyTorch CUDA), not in the factory's venv:

    .venv-tts/Scripts/python factory/espeech_tts.py --ref projects/<slug>/assets/narrator_ref.wav \
        --text @voice.txt -o out.wav --speed 0.85

Blank lines in the text split it into blocks: each block is voiced in one pass (natural intonation
across sentences) in several takes, Whisper picks the take that matches the text best.

The sample's transcript is read from <ref>.txt next to it; if missing, Whisper large-v3-turbo writes
it once (check and fix it by hand: a wrong transcript makes the clone mumble). Stress marks come from
RUAccent. Models live in models/ (VC_MODELS_DIR): espeech/, vocos/, hf/ (Whisper, RUAccent cache).
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _models_dir() -> Path:
    """VC_MODELS_DIR from the environment or the repo's .env (as the factory reads it), else ./models."""
    if not os.environ.get("VC_MODELS_DIR") and (ROOT / ".env").exists():
        for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
            if line.strip().startswith("VC_MODELS_DIR=") and line.split("=", 1)[1].strip():
                return Path(line.split("=", 1)[1].strip().strip('"'))
    return Path(os.environ.get("VC_MODELS_DIR") or ROOT / "models")


MODELS = _models_dir()
os.environ.setdefault("HF_HOME", str(MODELS / "hf"))
# pydub and the Whisper pipeline call `ffmpeg`: models/bin/ffmpeg.exe (a copy of the factory's own)
os.environ["PATH"] = str(MODELS / "bin") + os.pathsep + os.environ.get("PATH", "")

MODEL_CFG = dict(dim=1024, depth=22, heads=16, ff_mult=2, text_dim=512, conv_layers=4)


_ASR = None


def asr(audio, sr: int | None = None, device: str | None = None) -> str:
    """Whisper large-v3-turbo, Russian. `audio` is a file path or a float array (then give sr).
    Runs on the GPU when there is a CUDA one, else on the CPU (slower, same result)."""
    global _ASR
    if _ASR is None:
        import torch
        from transformers import pipeline
        device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        _ASR = pipeline("automatic-speech-recognition", model="openai/whisper-large-v3-turbo", device=device)
    if not isinstance(audio, (str, Path)):
        audio = {"raw": audio, "sampling_rate": sr}
    else:
        import soundfile as sf
        data, rate = sf.read(str(audio), dtype="float32")
        audio = {"raw": data.mean(1) if data.ndim > 1 else data, "sampling_rate": rate}
    return _ASR(audio, generate_kwargs={"language": "russian"})["text"].strip()


def transcript(ref: Path, device: str) -> str:
    txt = ref.with_suffix(".txt")
    if txt.exists():
        return txt.read_text(encoding="utf-8").strip()
    text = asr(ref, device=device).rstrip("»")
    txt.write_text(text + "\n", encoding="utf-8")
    print(f"transcript written to {txt}: {text}", file=sys.stderr)
    return text


def score(text: str, heard: str) -> float:
    """1.0 = Whisper heard exactly the text (word-level similarity)."""
    import difflib
    import re
    w = lambda t: re.sub(r"[^а-яa-z0-9 ]", " ", t.lower().replace("ё", "е")).split()
    return difflib.SequenceMatcher(None, w(text), w(heard)).ratio()


def accentizer():
    from ruaccent import RUAccent
    acc = RUAccent()
    acc.load(omograph_model_size="turbo3.1", use_dictionary=True, tiny_mode=False,
             workdir=str(MODELS / "ruaccent"))
    return acc


def blocks(spec: str) -> list[str]:
    """Text or @file: blocks are separated by blank lines; each block is voiced in one pass
    (intonation flows across its sentences), and blocks are joined with a pause."""
    raw = Path(spec[1:]).read_text(encoding="utf-8") if spec.startswith("@") else spec
    return [" ".join(b.split()) for b in raw.split("\n\n") if b.strip()]


def block_speed(text: str, speed: float) -> tuple[str, float]:
    """A block may start with [×0.8]: its tempo relative to --speed (a slow, weighty hook line)."""
    import re
    m = re.match(r"\[×?([\d.]+)\]\s*", text)
    return (text[m.end():], speed * float(m.group(1))) if m else (text, speed)


def word_times(asr_out: dict, text: str, offset: float, dur: float) -> list[dict]:
    """Times of the script's words: Whisper word stamps when it heard the same number of words,
    otherwise the take's length spread over the words by their length."""
    words = text.split()
    chunks = [c for c in asr_out.get("chunks", []) if c.get("text", "").strip()]
    out = []
    if len(chunks) == len(words) and all(c["timestamp"][0] is not None for c in chunks):
        for w, c in zip(words, chunks):
            a, b = c["timestamp"]
            b = b if b is not None else dur
            out.append({"text": w, "start": round(offset + min(a, dur), 3), "end": round(offset + min(b, dur), 3)})
        return out
    total = sum(len(w) + 1 for w in words)
    t = 0.0
    for w in words:
        d = dur * (len(w) + 1) / total
        out.append({"text": w, "start": round(offset + t, 3), "end": round(offset + t + d * 0.9, 3)})
        t += d
    return out


def run_job(job_path: Path) -> None:
    """Factory entry: voice every beat of a video, pick the clearest take, time its words.
    job.json: {ref, speed, gap, takes, nfe, seed, beats: [{text, speed?}], out_wav, out_json}"""
    import json
    import numpy as np
    import soundfile as sf
    job = json.loads(job_path.read_text(encoding="utf-8"))
    tts = Synth(Path(job["ref"]), job.get("nfe", 64))
    parts, beats, words, t, sr = [], [None] * len(job["beats"]), [], 0.0, 24000
    # Units voiced in one TTS pass. By default one beat = one unit. Beats with the same `group`
    # (neighbours) share a unit, so intonation flows across them; `pause_before` (a word/phrase
    # of the beat) starts a new unit after an extra pause. Cuts stay on each beat's own words.
    units = []
    for i, b in enumerate(job["beats"]):
        text, pieces = b["text"], []
        pb = b.get("pause_before")
        if pb and pb in text:
            k = text.index(pb)
            pieces = [text[:k].strip(), text[k:].strip()]
        else:
            pieces = [text]
        for j, piece in enumerate(pieces):
            if (j == 0 and b.get("group") and units and units[-1]["group"] == b["group"]):
                units[-1]["text"] += " " + piece
                units[-1]["parts"].append((i, piece))
                units[-1]["gap"] = job.get("gap", 0.45) + b.get("pause_after", 0.0)
            else:
                units.append({"trim": bool(b.get("trim")), "text": piece, "speed": b.get("speed", 1.0), "group": b.get("group") if j == 0 else None,
                              "parts": [(i, piece)], "lead": job.get("split_gap", 0.8) if j > 0 else 0.0,
                              "gap": job.get("gap", 0.45) + b.get("pause_after", 0.0)})
    for u_i, u in enumerate(units):
        speed = job.get("speed", 1.0) * u["speed"]
        best = None
        for k in range(job.get("takes", 3)):
            wav, sr = tts(u["text"], speed, job.get("seed", 7) + k)
            sc = score(u["text"], asr(wav, sr))
            if best is None or sc > best[0]:
                best = (sc, wav)
            if sc >= 0.999:            # a take Whisper hears word for word: no need for more
                break
        wav = best[1].astype("float32")
        if u["trim"]:                          # cut the silence the model puts before the first word (keep 0.1 s)
            loud = np.flatnonzero(np.abs(wav) > 0.01)
            if len(loud):
                wav = wav[max(0, int(loud[0]) - int(0.1 * sr)):]
        dur = len(wav) / sr
        stamped = _ASR({"raw": wav, "sampling_rate": sr}, return_timestamps="word",
                       generate_kwargs={"language": "russian"})
        if u["lead"]:
            parts.append(np.zeros(int(sr * u["lead"]), dtype="float32"))
            t += u["lead"]
        uw = word_times(stamped, u["text"], t, dur)
        pos = 0
        for i, piece in u["parts"]:            # the words of every beat in this unit
            n = len(piece.split())
            ws = uw[pos:pos + n]
            pos += n
            words += ws
            if beats[i] is None:
                beats[i] = {"start": ws[0]["start"], "end": ws[-1]["end"], "match": round(best[0], 3)}
            else:
                beats[i]["end"] = ws[-1]["end"]
        if len(u["parts"]) == 1 and u["parts"][0][1] == job["beats"][u["parts"][0][0]]["text"]:
            beats[u["parts"][0][0]].update(start=round(t, 3), end=round(t + dur, 3))   # whole-beat unit: as before
        parts.append(wav)
        t += dur
        if u_i < len(units) - 1:
            parts.append(np.zeros(int(sr * u["gap"]), dtype="float32"))
            t += u["gap"]
        print(f"unit {u_i + 1}: {dur:.2f}s match {best[0]:.2f}", flush=True)
    sf.write(job["out_wav"], np.concatenate(parts), sr)
    Path(job["out_json"]).write_text(json.dumps({"duration": round(t, 3), "beats": beats, "words": words},
                                                ensure_ascii=False, indent=1), encoding="utf-8")


class Synth:
    """The cloned voice, loaded once."""

    def __init__(self, ref: Path, nfe: int = 64):
        import soundfile as sf
        import torch
        import torchaudio

        def _load(path, *args, **kwargs):   # torchaudio ≥2.9 loads via torchcodec, which needs ffmpeg DLLs
            data, sr = sf.read(str(path), dtype="float32", always_2d=True)
            return torch.from_numpy(data.T.copy()), sr
        torchaudio.load = _load
        from f5_tts.infer.utils_infer import infer_process, load_model, load_vocoder, preprocess_ref_audio_text
        from f5_tts.model import DiT
        self.torch, self.infer, self.nfe = torch, infer_process, nfe
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        ref_text = transcript(ref, self.device)
        self.acc = accentizer()
        self.model = load_model(DiT, MODEL_CFG, str(MODELS / "espeech" / "espeech_tts_rlv2.pt"),
                                vocab_file=str(MODELS / "espeech" / "vocab.txt"), device=self.device)
        self.vocoder = load_vocoder(vocoder_name="vocos", is_local=True, local_path=str(MODELS / "vocos"),
                                    device=self.device)
        self.ref_audio, self.ref_text = preprocess_ref_audio_text(str(ref), self.acc.process_all(ref_text))

    def __call__(self, text: str, speed: float, seed: int):
        self.torch.manual_seed(seed)
        wav, sr, _ = self.infer(self.ref_audio, self.ref_text, self.acc.process_all(text), self.model, self.vocoder,
                                nfe_step=self.nfe, speed=speed, device=self.device)
        return wav, sr


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "--job":
        return run_job(Path(sys.argv[2]))
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", required=True, type=Path)
    ap.add_argument("--text", required=True, help="text or @file.txt; blank line = new block (pause)")
    ap.add_argument("-o", "--out", required=True, type=Path, help="wav: all blocks joined; takes go next to it")
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--nfe", type=int, default=64, help="diffusion steps: more = cleaner, slower")
    ap.add_argument("--takes", type=int, default=3, help="takes per block; Whisper picks the clearest")
    ap.add_argument("--pause", type=float, default=0.9, help="seconds between blocks")
    ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()

    import numpy as np
    import soundfile as sf
    import torch
    import torchaudio

    def _load(path, *args, **kwargs):   # torchaudio ≥2.9 loads via torchcodec, which needs ffmpeg DLLs
        data, sr = sf.read(str(path), dtype="float32", always_2d=True)
        return torch.from_numpy(data.T.copy()), sr
    torchaudio.load = _load
    from f5_tts.infer.utils_infer import infer_process, load_model, load_vocoder, preprocess_ref_audio_text
    from f5_tts.model import DiT

    device = "cuda" if torch.cuda.is_available() else "cpu"
    ref_text = transcript(a.ref, device)
    acc = accentizer()
    model = load_model(DiT, MODEL_CFG, str(MODELS / "espeech" / "espeech_tts_rlv2.pt"),
                       vocab_file=str(MODELS / "espeech" / "vocab.txt"), device=device)
    vocoder = load_vocoder(vocoder_name="vocos", is_local=True, local_path=str(MODELS / "vocos"), device=device)
    ref_audio, ref_text = preprocess_ref_audio_text(str(a.ref), acc.process_all(ref_text))

    takes_dir = a.out.with_suffix("")
    takes_dir.mkdir(parents=True, exist_ok=True)
    parts, sr = [], 24000
    for bi, text in enumerate(blocks(a.text), 1):
        text, speed = block_speed(text, a.speed)
        best = None
        for k in range(a.takes):
            torch.manual_seed(a.seed + k)
            wav, sr, _ = infer_process(ref_audio, ref_text, acc.process_all(text), model, vocoder,
                                       nfe_step=a.nfe, speed=speed, device=device)
            sc = score(text, asr(wav, sr, device))
            sf.write(str(takes_dir / f"b{bi:02d}_take{k + 1}.wav"), wav, sr)
            print(f"block {bi} take {k + 1}: {len(wav) / sr:.2f}s  match {sc:.2f}", flush=True)
            if best is None or sc > best[0]:
                best = (sc, wav)
        print(f"block {bi}: take with match {best[0]:.2f}", flush=True)
        if parts:
            parts.append(np.zeros(int(sr * a.pause), dtype="float32"))
        parts.append(best[1].astype("float32"))
    sf.write(str(a.out), np.concatenate(parts), sr)
    print(f"{a.out}  {sum(len(p) for p in parts) / sr:.2f}s")


if __name__ == "__main__":
    main()

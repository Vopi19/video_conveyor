"""Clean a voice sample (runs in .venv-tts): Demucs htdemucs_ft takes the music out, optional
noisereduce strengths take the hiss. Usage: voice_separate.py in.wav out_stem [0.3 0.5 ...]
(the in-file must be wav: decode mp3 with ffmpeg first)."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from espeech_tts import MODELS  # noqa: E402  (also puts ffmpeg on PATH)
os.environ.setdefault("TORCH_HOME", str(MODELS / "torch"))
import numpy as np, soundfile as sf, torch, noisereduce as nr
from demucs.pretrained import get_model
from demucs.apply import apply_model
src, out = sys.argv[1], sys.argv[2]
wav, sr = sf.read(src, dtype="float32", always_2d=True)
model = get_model("htdemucs_ft"); model.eval()
x = torch.from_numpy(wav.T.copy())
ref = x.mean(0); x = (x - ref.mean()) / ref.std()
with torch.no_grad():
    stems = apply_model(model, x[None], device="cuda", shifts=2, overlap=0.5, progress=False)[0]
stems = stems * ref.std() + ref.mean()
voc = stems[model.sources.index("vocals")].mean(0).cpu().numpy()
# out is a stem: <out>_raw.wav = Demucs only, <out>_nrXX.wav = plus noisereduce at that strength
sf.write(out + "_raw.wav", voc, sr)
for p in [float(x) for x in sys.argv[3:]]:
    sf.write(out + f"_nr{int(p * 100):02d}.wav", nr.reduce_noise(y=voc, sr=sr, stationary=True, prop_decrease=p), sr)
print("ok", len(voc) / sr)

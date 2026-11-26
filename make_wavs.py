#!/usr/bin/env python3
"""
Generate the two test signals that spl_meter.py measures, as WAV files:

  wavs/white_noise.wav     -> "Curve: white noise" in spl_meter.py
  wavs/stepped_tones.wav   -> "Curve: stepped tones" in spl_meter.py

Format: 192 kHz, 32-bit integer PCM (S32_LE), stereo (same signal on both channels).
This is a format the Raspberry Pi DAC Pro accepts directly on its hw: device, so the
files are played sample-exact, with no resampling or conversion:

    aplay -D hw:CARD=DACPro wavs/stepped_tones.wav

Do NOT play them through a desktop player or PulseAudio/PipeWire ("default" device):
those usually resample to 48 kHz and everything above ~22 kHz is lost.

Each file starts with 2 s of silence and every signal has 10 ms fades (no clicks).
The tone settings (f_min, f_max, tones per octave, tone length, gap) must be the same
as in spl_meter.py. The defaults here match spl_meter.py's defaults.

Run:  python3 make_wavs.py                       # defaults
      python3 make_wavs.py --amp 0.2 --noise 20  # other amplitude / noise length
"""
import argparse
import os
import wave

import numpy as np

RATE = 192000                # fixed: 192 kHz needed to reach 40 kHz cleanly
DEFAULTS = {
    "amplitude": 0.3,        # 0..1 of full scale (tone peak; noise peak ~ this value)
    "noise_s": 10.0,
    "f_min": 100.0,
    "f_max": 40000.0,
    "steps_per_oct": 6,
    "tone_s": 0.5,
    "gap_s": 0.2,
    "start_delay_s": 2.0,    # silence before the signal starts
}
RAMP_S = 0.01                # 10 ms fade in/out to avoid clicks
NOISE_SEED = 0               # fixed seed: the same noise file every time


def tone_frequencies(f_min, f_max, steps_per_oct):
    """Same list as spl_meter.py."""
    n = int(np.floor(steps_per_oct * np.log2(f_max / f_min) + 1e-9))
    return f_min * 2 ** (np.arange(n + 1) / steps_per_oct)


def ramp(n, fs):
    """Envelope with RAMP_S raised-cosine fades at both ends."""
    env = np.ones(n)
    k = min(int(RAMP_S * fs), n // 2)
    if k > 0:
        r = 0.5 - 0.5 * np.cos(np.pi * np.arange(k) / k)
        env[:k] = r
        env[-k:] = r[::-1]
    return env


def make_noise(cfg, fs):
    n = int(cfg["noise_s"] * fs)
    x = np.random.default_rng(NOISE_SEED).standard_normal(n)
    x = np.clip(x / 3.0, -1, 1)              # RMS = 1/3 of peak, clip rare >3-sigma peaks
    return x * cfg["amplitude"] * ramp(n, fs)


def make_tones(cfg, fs):
    freqs = tone_frequencies(cfg["f_min"], cfg["f_max"], cfg["steps_per_oct"])
    nt = int(cfg["tone_s"] * fs)
    ng = int(cfg["gap_s"] * fs)
    t = np.arange(nt) / fs
    env = ramp(nt, fs)
    out = np.zeros(len(freqs) * (nt + ng))
    for i, f in enumerate(freqs):
        a = i * (nt + ng)
        out[a:a + nt] = cfg["amplitude"] * env * np.sin(2 * np.pi * f * t)
    return out, freqs


def write_wav(path, x, cfg, fs):
    """Add the start delay + 0.2 s tail, duplicate to stereo, write as 32-bit PCM."""
    x = np.concatenate([np.zeros(int(cfg["start_delay_s"] * fs)), x, np.zeros(int(0.2 * fs))])
    pcm = np.round(np.clip(x, -1, 1) * (2 ** 31 - 1)).astype("<i4")
    stereo = np.column_stack([pcm, pcm])
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(4)
        w.setframerate(fs)
        w.writeframes(stereo.tobytes())
    return len(x) / fs


def main():
    ap = argparse.ArgumentParser(description="Generate the spl_meter test WAVs (192 kHz, S32_LE).")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "wavs"))
    ap.add_argument("--amp", dest="amplitude", type=float)
    ap.add_argument("--noise", dest="noise_s", type=float, help="white-noise length (s)")
    ap.add_argument("--fmin", dest="f_min", type=float)
    ap.add_argument("--fmax", dest="f_max", type=float)
    ap.add_argument("--steps", dest="steps_per_oct", type=int, help="tones per octave")
    ap.add_argument("--tone", dest="tone_s", type=float, help="tone length (s)")
    ap.add_argument("--gap", dest="gap_s", type=float, help="gap between tones (s)")
    ap.add_argument("--delay", dest="start_delay_s", type=float, help="initial silence (s)")
    args = ap.parse_args()

    cfg = dict(DEFAULTS)
    cfg.update({k: v for k, v in vars(args).items() if k in DEFAULTS and v is not None})
    if not 0 < cfg["amplitude"] <= 1:
        ap.error("--amp must be in (0, 1]")
    if cfg["f_max"] > 0.45 * RATE:
        ap.error(f"--fmax must be <= {0.45 * RATE:.0f} Hz at {RATE} Hz")
    os.makedirs(args.out, exist_ok=True)

    p = os.path.join(args.out, "white_noise.wav")
    d = write_wav(p, make_noise(cfg, RATE), cfg, RATE)
    print(f"{p}: white noise {cfg['noise_s']:g} s, {d:.1f} s total")

    x, freqs = make_tones(cfg, RATE)
    p = os.path.join(args.out, "stepped_tones.wav")
    d = write_wav(p, x, cfg, RATE)
    print(f"{p}: {len(freqs)} tones {freqs[0]:.0f} Hz – {freqs[-1] / 1000:.1f} kHz, "
          f"{cfg['steps_per_oct']}/octave, {cfg['tone_s']:g} s + {cfg['gap_s']:g} s gap, {d:.1f} s total")
    print(f"Amplitude {cfg['amplitude']:g} of full scale · {RATE} Hz · 32-bit · stereo")


if __name__ == "__main__":
    main()

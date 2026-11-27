# SPL meter — MCC USB-1608GX + measurement microphone

| File | Used on | Does |
|---|---|---|
| `spl_meter.py` | **Meter Pi** (in the box with the USB-1608GX and the mic) | measures dB, calibrates the mic, response curves, CSV |
| `wavs/white_noise.wav`, `wavs/stepped_tones.wav` | **Playback Pi** (the system being calibrated, with the Raspberry Pi DAC Pro) | test signals, played with `aplay` |
| `make_wavs.py` | any computer | regenerates the WAVs (only needed to change their settings) |
| `install_autostart.sh` | Meter Pi | starts `spl_meter.py --touch` automatically when the Pi boots |

Meter and playback are **not synchronised**; you just start one and then the other (details below).

## spl_meter.py (meter Pi)
- **Measure dB**: record for X s and show the average level (Leq, dB SPL, no weighting), to type into the
  sound-calibration software.
- **Calibrate**: with an acoustic calibrator (e.g. 94 dB @ 1 kHz) on the microphone, compute and save the
  microphone sensitivity (mV/Pa).
- **Curve: white noise**: records for "White-noise record time" while white noise plays and plots the
  spectrum in 1/12-octave bands up to 40 kHz. With "per Hz" ticked, a flat speaker gives a flat curve.
- **Curve: stepped tones**: records the whole tone sequence and measures the level of each tone (dB SPL).
  Tones that do not stand out from the background (speaker can't reach them) are left empty.
- **Save CSV** of the last curve.

Settings are saved in `~/.spl_meter.json`. Try it without hardware: `python3 spl_meter.py --sim`.

## Test signals (playback Pi)
| File | Content | Length |
|---|---|---|
| `wavs/white_noise.wav` | white noise | 10 s |
| `wavs/stepped_tones.wav` | 52 tones, 100 Hz – 36.2 kHz, 6 per octave, 0.5 s tone + 0.2 s gap | 36.4 s |

Both: **192 kHz, 32-bit integer PCM (S32_LE), stereo** (same signal on both channels), amplitude 0.3 of
full scale, 2 s of silence at the start, 10 ms fades (no clicks).

### ⚠️ Always play them with this command
```bash
aplay -D hw:CARD=DACPro wavs/white_noise.wav
aplay -D hw:CARD=DACPro wavs/stepped_tones.wav
```
- `hw:` sends the samples **straight to the DAC Pro**, at 192 kHz, with no resampling, mixing or software
  volume in between. `aplay` is already installed on Raspberry Pi OS (package `alsa-utils`).
- **Do not** play the files by double-clicking, with VLC or another desktop player, or with plain
  `aplay file.wav` (the "default" device). Those go through PipeWire/PulseAudio, which usually resamples to
  48 kHz: everything above ~22 kHz is lost and the curve is wrong. If the white-noise curve falls off
  sharply around 20–24 kHz, the file was resampled somewhere.
- `DACPro` is the card ID. Check it with `aplay -l`: it is the word after `card N:`. If yours differs, use
  that ID instead.
- Close any other program using the card (e.g. Training Village) first: a `hw:` device can only be opened
  by one program at a time. If it is busy, `aplay` says `Device or resource busy`.
- The card's own hardware volume still applies. Keep it at the same setting for every measurement
  (`alsamixer -c DACPro`, F6 to choose the card if needed).
- Ctrl+C stops playback.

### Changing the signals
The tone settings **must be identical in the WAV and in spl_meter.py**: f min, f max, tones per octave,
tone length, gap. The WAVs in the repo use spl_meter.py's defaults. To make WAVs with other settings
(needs Python 3 + numpy):
```bash
python3 make_wavs.py --help
python3 make_wavs.py --amp 0.2              # quieter
python3 make_wavs.py --noise 30             # 30 s of white noise
python3 make_wavs.py --fmin 200 --fmax 20000 --steps 3
```
They are always written at 192 kHz / 32-bit, to `wavs/` (overwrites the files there).

The amplitude is a fixed digital level, so the curve shows the real response of amplifier + speaker. For
calibration, set the amplitude/volume so the loudest tone stays below distortion (e.g. < 90 dB SPL).

## How to run a curve
**White noise**
1. Playback Pi: `aplay -D hw:CARD=DACPro wavs/white_noise.wav` (noise starts after 2 s and lasts 10 s).
2. Meter: once you hear the noise, press **Curve: white noise** (records 5 s, so it fits inside the 10 s).

**Stepped tones**
1. Meter: press **Curve: stepped tones**. It records for the sequence length + 8 s (≈ 44 s with the defaults).
2. Playback Pi: within the next ~5 s, run `aplay -D hw:CARD=DACPro wavs/stepped_tones.wav`.
3. The meter finds each tone by itself in the recording (no sync cable needed).

## Hardware notes
- Connect the microphone **through its conditioner/preamp** (measurement mics need polarisation or IEPE power;
  the USB-1608GX does not provide it). The sensitivity field is mV/Pa **at the DAQ input** (mic × preamp gain).
  Easiest: use the *Calibrate* button with a calibrator once.
- Sample rate ≥ 100 kS/s to measure up to 40 kHz (default 200 kS/s; the GX does up to 500 kS/s).
- Pick the smallest input range (±1/2/5/10 V) that does not clip; the program warns if it clips.
- **Playback Pi**: the WAVs are 192 kHz, so the DAC Pro can reproduce up to ~40 kHz; the amplifier and
  speaker must also reach 40 kHz for the top of the curve to mean anything.

## Lab equipment and settings
### System 1 (in use): PCB 378A06 + PCB 482C15 + USB-1608GX
| Part | Model / serial | From its calibration certificate |
|---|---|---|
| Microphone system | PCB **378A06**, SN **132931** (capsule 377A06 SN 177460 + preamp 426E01 SN 051949), ½" free-field, ICP | **14.02 mV/Pa** @ 251.2 Hz (−37.06 dB re 1 V/Pa), 17 Nov 2017. Free-field response at 0°: within +0.7 / −1.2 dB up to 40 kHz, so no frequency correction is needed |
| Signal conditioner | PCB **482C15**, SN **LW3128**, 4 channels | gain x1 = 1.000, x10 = 10.005–10.008, x100 = 99.8–99.9 (11 Sep 2017). Gain is set by a jumper inside the box |
| DAQ | MCC USB-1608GX | wiring: signal → **CH0H**, shield → **AGND**, wire bridge **CH0L–AGND** (works in SE and DIFF) |

Settings in spl_meter.py (the program defaults are the x1 column):

| Field | 482C15 at **x1** (default) | 482C15 at **x10** |
|---|---|---|
| Mic sensitivity (mV/Pa) | **14.02** | **140.3** |
| Range (±V) | 1 | 1 (up to ~105 dB SPL) or 2 |
| Input mode / Channel | SE / 0 | SE / 0 |
| Sample rate (S/s) | 200000 | 200000 |

- Don't use x100: the conditioner's bandwidth drops to ~17 kHz (−5 %).
- x10 is better for quiet-to-moderate sounds (50–90 dB SPL): 10× more signal above the DAQ's own noise,
  and still < 0.5 dB loss at 40 kHz. x1 for loud sounds.
- Not sure which gain the jumper is on? With 14.02, a quiet room reads ~30–45 dB and a normal voice at 1 m
  ~55–65 dB. If everything reads ~20 dB too high, it is at x10: use 140.3.
- **Point the microphone straight at the speaker, with the grid on.** It is a free-field mic: sound from the
  side reads low above ~5 kHz (≈ −9 dB at 20 kHz, −14 dB at 40 kHz at 90°).
- The certificates are from 2017. These mics are very stable, but check with a ½" calibrator (94 dB, 1 kHz)
  when you can: *Calibrate* should give ≈ 14 mV/Pa (x1) or ≈ 140 mV/Pa (x10).
- If a Pi already has `~/.spl_meter.json` from earlier runs, those saved values override the defaults.
  Type the values above once in the GUI, or delete that file.

### System 2 (spare): ACO Pacific 4012 + PS9200 (+ TDT MA3) + USB-1608GX
- Preamp ACO **4012**, SN 2050520-2: repaired and in spec (ACO certificate, 27 Jul 2016).
- The same certificate says the microphone ACO **7017**, SN **9606**, was **defective (damaged diaphragm)**.
  Check the serial number on the capsule that is mounted before using this system.
- Wiring: CH0H + AGND, **no** CH0L–AGND bridge, so use **SE** mode only (or add the bridge).
- TDT MA3 (optional extra gain): keep **BIAS off**. Include it when you calibrate, because its gain accuracy
  is ±1 dB.

## Install — meter Pi (Raspberry Pi OS / Ubuntu)
```bash
# 1) MCC library (UL for Linux)
sudo apt-get update
sudo apt-get install -y gcc g++ make libusb-1.0-0-dev
wget -N https://github.com/mccdaq/uldaq/releases/download/v1.2.2/libuldaq-1.2.2.tar.bz2
tar -xvjf libuldaq-1.2.2.tar.bz2
cd libuldaq-1.2.2 && ./configure && make && sudo make install && cd ..
sudo ldconfig
# unplug and re-plug the USB-1608GX after installing (udev rules)

# 2) Python packages
sudo apt-get install -y python3-tk python3-numpy python3-scipy python3-matplotlib
python3 -m venv --system-site-packages ~/splenv
~/splenv/bin/pip install uldaq

# 3) Run
~/splenv/bin/python spl_meter.py
```
A Raspberry Pi 4 (2 GB or more) is enough; use 64-bit Raspberry Pi OS and the official 5 V / 3 A supply.

## Touchscreen in the box (meter Pi)
Meant for a Pi inside the calibration box with the official **Raspberry Pi Touch Display 2** (7", DSI) and
no permanent keyboard or mouse.

**Touch mode:** `~/splenv/bin/python spl_meter.py --touch` (add `--sim` to try it without the DAQ).
- Full screen. The dB number and status are at the top, the plot in the middle and big buttons at the bottom:
  Measure dB · Calibrate · Noise curve · Tone curve · Save CSV · ⚙ Settings · ✕ Quit.
- The settings are in their own screen (**⚙ Settings**). **✓ Save and close** checks and saves them.
  Typing on the touchscreen is awkward, so keep a small wireless keyboard with touchpad in the box for when
  you change values. Day-to-day measuring only needs the buttons.
- Esc leaves full screen.
- If the USB-1608GX is not connected when the program starts, it asks you to connect it and press **Retry**
  (it does not just close).

**Start automatically at boot:**
```bash
cd ~/audio_calibration_tools          # wherever the repo is
./install_autostart.sh                # also adds "SPL meter" to the desktop menu
./install_autostart.sh --remove       # undo
```
It uses `~/splenv/bin/python`. Use `PYTHON=/path/to/python ./install_autostart.sh` for another one.
Also set, once:
- `sudo raspi-config` → *System Options* → *Boot / Auto Login* → **Desktop Autologin** (so the desktop,
  and with it the program, starts without typing a password).
- `sudo raspi-config` → *Display Options* → **Screen Blanking: off** (so the screen does not go black).
- Touch Display 2 is portrait by default: rotate it to landscape in *Preferences → Screen Configuration*
  (right-click the screen → Orientation). The layout also works in portrait.

If it does not start on its own after a reboot, check that `~/.config/autostart/spl_meter.desktop` exists
and run the `Exec=` line from that file in a terminal to see the error.

## Install — playback Pi
Nothing to install: copy the `wavs/` folder (or clone the repo) and use `aplay` as above.

## Windows (meter only)
Install **InstaCal / MCC DAQ software**, then `pip install mcculw numpy scipy matplotlib`.
The meter tries uldaq first on Linux and mcculw first on Windows.

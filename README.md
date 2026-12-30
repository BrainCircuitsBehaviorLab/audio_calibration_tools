# SPL meter — MCC USB-1608GX + measurement microphone

| File | Used on | Does |
|---|---|---|
| `spl_meter.py` | **Meter Pi** (in the box with the USB-1608GX and the mic) | measures dB, response curves, CSV |
| `wavs/white_noise.wav`, `wavs/stepped_tones.wav` | **Playback Pi** (the system being calibrated, with the Raspberry Pi DAC Pro) | test signals, played with `aplay` |
| `make_wavs.py` | any computer | regenerates the WAVs (only needed to change their settings) |
| `install.sh` | Meter Pi | installs everything with one command (see Install) |
| `install_autostart.sh` | Meter Pi | starts `spl_meter.py --touch` automatically when the Pi boots |

Meter and playback are **not synchronised**; you just start one and then the other (details below).

## spl_meter.py (meter Pi)
- **Measure dB**: record for X s and show the average level (Leq, dB SPL, no weighting), to type into the
  sound-calibration software.
- **Curve: white noise**: shows what to play and, after **Start**, records for "White-noise record time"
  while white noise plays and plots the spectrum in 1/12-octave bands up to 40 kHz. With "per Hz" ticked, a
  flat speaker gives a flat curve.
- **Curve: stepped tones**: shows what to play and, after **Start**, records the whole tone sequence and
  measures the level of each tone (dB SPL). Each tone is measured in a narrow band, so it can be read well
  below the total room level; tones that do not stand out from the background in their band are left empty
  (e.g. the speaker can't reach them). Low tones are only a few Hz apart: if one is ~20 dB weaker than its
  neighbours, below ~150 Hz it can still read a few dB too high.
- **Save CSV** of the last curve (columns `frequency_hz`, `db_spl`). In touch mode one tap saves it, without
  asking for a name, as `~/spl_curves/tones_DATE_TIME.csv` or `noise_DATE_TIME.csv`. To copy them to another
  computer: `scp 'pi@raspberrypi.local:spl_curves/*.csv' .`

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
2. Meter: press **Curve: white noise** and, once you hear the noise, **Start** (records 5 s, so it fits
   inside the 10 s).

**Stepped tones**
1. Meter: press **Curve: stepped tones**, then **Start**. It records for the sequence length + 8 s (≈ 44 s with the defaults).
2. Playback Pi: within the next ~5 s, run `aplay -D hw:CARD=DACPro wavs/stepped_tones.wav`.
3. The meter finds each tone by itself in the recording (no sync cable needed).

## Hardware notes
- Connect the microphone **through its conditioner/preamp** (measurement mics need polarisation or IEPE power;
  the USB-1608GX does not provide it). The sensitivity field is mV/Pa **at the DAQ input** (mic × preamp gain),
  taken from the microphone's calibration certificate.
- Sample rate ≥ 100 kS/s to measure up to 40 kHz (default 200 kS/s; the GX does up to 500 kS/s).
- Pick the smallest input range (±1/2/5/10 V) that does not clip; the program warns if it clips.
- **Playback Pi**: the WAVs are 192 kHz, so the DAC Pro can reproduce up to ~40 kHz; the amplifier and
  speaker must also reach 40 kHz for the top of the curve to mean anything.

## Lab equipment and settings
### System 1 (in use): PCB 378A06 + PCB 482C15 + USB-1608GX
| Part | Model / serial | From its calibration certificate |
|---|---|---|
| Microphone system | PCB **378A06**, SN **132931** (capsule 377A06 SN 177460 + preamp 426E01 SN 051949), ½" free-field, ICP | **14.02 mV/Pa** @ 251.2 Hz (−37.06 dB re 1 V/Pa), 17 Nov 2017. Free-field response at 0°: within +0.7 / −1.2 dB up to 40 kHz, so no frequency correction is needed |
| Signal conditioner | PCB **482C15**, SN **LW3128**, 4 channels | gain x1 = 1.000, x10 = 10.005–10.008, x100 = 99.8–99.9 (11 Sep 2017). Gain is set by a jumper inside the box, **one per channel** (see below) |
| DAQ | MCC USB-1608GX | wiring: signal → **CH0H**, shield → **AGND**, wire bridge **CH0L–AGND** (works in SE and DIFF) |

Settings in spl_meter.py (the program defaults are the channel 3 column):

| Field | **Channel 3**, x10 (default) | Channel 4, x1 |
|---|---|---|
| Mic sensitivity (mV/Pa) | **140.3** | **14.02** |
| Range (±V) | 1 (up to ~105 dB SPL) or 2 | 1 |
| Input mode / Channel | SE / 0 | SE / 0 |
| Sample rate (S/s) | 200000 | 200000 |

**Channel** in the program is the USB-1608GX input (CH0H → 0). It is *not* the conditioner channel: leave it at 0.

#### Conditioner channels (jumpers checked inside the box, 30 Dec 2026)
| 482C15 channel | Gain | Sensitivity to type | Use |
|---|---|---|---|
| 1 | x100 | 1399 | don't use |
| 2 | x100 | 1399 | don't use |
| **3** | **x10** | **140.3** | **normal use** |
| 4 | x1 | 14.02 | very loud sounds (above ~105 dB SPL) |

Mic → **INPUT 3**, and **OUTPUT 3** → USB-1608GX. Switch the conditioner off before moving cables, and never
connect the DAQ to an INPUT connector: it carries the microphone supply voltage.

- **Why x10:** the USB-1608GX adds its own noise, the same whatever the signal. With x10 the signal is 10×
  higher above it (background roughly 40–45 dB at x1, 20–25 dB or the microphone's own noise at x10;
  calculated, not measured), and it still reaches 40 kHz (< 0.5 dB loss).
- Don't use x100: the conditioner's bandwidth drops to ~17 kHz (−5 %).
- **Point the microphone straight at the speaker, with the grid on.** It is a free-field mic: sound from the
  side reads low above ~5 kHz (≈ −9 dB at 20 kHz, −14 dB at 40 kHz at 90°).
- The certificates are from 2017. These mics are very stable, but the absolute level has not been checked
  with an acoustic calibrator since (the program has no calibration function).
- If a Pi already has `~/.spl_meter.json` from earlier runs, those saved values override the defaults:
  press **Restore defaults** in Settings.

### System 2 (spare): ACO Pacific 4012 + PS9200 (+ TDT MA3) + USB-1608GX
- Preamp ACO **4012**, SN 2050520-2: repaired and in spec (ACO certificate, 27 Jul 2016).
- The same certificate says the microphone ACO **7017**, SN **9606**, was **defective (damaged diaphragm)**.
  Check the serial number on the capsule that is mounted before using this system.
- Wiring: CH0H + AGND, **no** CH0L–AGND bridge, so use **SE** mode only (or add the bridge).
- TDT MA3 (optional extra gain): keep **BIAS off**. Its gain accuracy is ±1 dB, and that error goes into the
  measured level.

## Install — meter Pi (Raspberry Pi OS)
A Raspberry Pi 4 (2 GB or more) is enough; use **64-bit Raspberry Pi OS with desktop** (not Lite) and the
official 5 V / 3 A supply. With internet, as your normal user (no `sudo`):
```bash
git clone https://github.com/BrainCircuitsBehaviorLab/audio_calibration_tools.git ~/audio_calibration_tools
~/audio_calibration_tools/install.sh
sudo reboot
```
[install.sh](install.sh) updates the system, installs the MCC library (UL for Linux) and the Python packages
(in `~/splenv`), turns on desktop auto-login, turns off screen blanking and runs `install_autostart.sh`.
After the reboot the meter opens by itself. It is safe to run again, e.g. to update:
```bash
cd ~/audio_calibration_tools && git pull && ./install.sh
```
Run it by hand: `~/splenv/bin/python spl_meter.py` (add `--sim` to try it without the DAQ).

## Touchscreen in the box (meter Pi)
Meant for a Pi inside the calibration box with the official **Raspberry Pi Touch Display 2** (7", DSI) and
no permanent keyboard or mouse.

**Touch mode:** `~/splenv/bin/python spl_meter.py --touch` (add `--sim` to try it without the DAQ).
- Full screen. The status is at the top, big buttons at the bottom and, in the middle, the dB number (after
  *Measure dB*), the instructions and countdown of a curve, or its plot. Buttons:
  Measure dB · Noise curve · Tone curve · Save CSV · ⚙ Settings · ✕ Quit.
- **✕ Quit** asks what to do: **Exit to desktop**, **Power off** (shuts the Raspberry Pi down; to switch it
  on again, unplug the power and plug it back in) or **Cancel**.
- The settings are in their own screen (**⚙ Settings**). **✓ Save and close** checks and saves them.
  Tap a value to change it with the on-screen numeric keypad: no keyboard is needed.
  **Restore defaults** puts back the values for System 1 on conditioner channel 3 (then press **✓ Save and close**).
- Esc leaves full screen.
- If the USB-1608GX is not connected when the program starts, it asks you to connect it and press **Retry**
  (it does not just close).

**Start automatically at boot:** `install.sh` already sets this up. To change only this:
```bash
cd ~/audio_calibration_tools
./install_autostart.sh                # also adds "SPL meter" to the menu and to the desktop
./install_autostart.sh --remove       # undo
```
It uses `~/splenv/bin/python`. Use `PYTHON=/path/to/python ./install_autostart.sh` for another one.
It needs desktop auto-login (`sudo raspi-config` → *System Options* → *Boot / Auto Login*). It also makes the
file manager open launchers without asking *Execute / Open* (for every executable file, not only this one).

- Touch Display 2 is portrait by default: rotate it to landscape in *Preferences → Screen Configuration*
  (right-click the screen → Orientation). The layout also works in portrait.

If it does not start on its own after a reboot, check that `~/.config/autostart/spl_meter.desktop` exists
and run the `Exec=` line from that file in a terminal to see the error.

## Is it working? (check with any computer)
The meter measures what reaches the microphone, so it never reads 0: there is always room noise and some
electronic noise (no A-weighting, so low-frequency rumble counts in full).

**1. Make two 1 kHz tones**, 10 dB apart (on the Mac or any computer with Python 3):
```bash
python3 - <<'EOF'
import math, struct, wave
for name, amp in (("tone_loud.wav", 0.3), ("tone_quiet.wav", 0.3 / 10 ** 0.5)):
    with wave.open(name, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000)
        w.writeframes(b"".join(struct.pack("<h", round(32767 * amp * math.sin(2 * math.pi * 1000 * i / 48000)))
                               for i in range(48000 * 20)))
EOF
```
**2.** Put the microphone 30–50 cm from the speakers, pointing at them, and don't move anything between
measurements. Play each tone (`afplay tone_loud.wav` on a Mac) and press **Measure dB**.

| Check | Expected |
|---|---|
| Peak frequency | **1.00 kHz** |
| Loud tone vs silence | at least 10 dB higher (if not, turn the volume up) |
| Loud tone vs quiet tone | up to 10 dB; laptop speakers may give only 6–8 dB (a phone saw 6 dB here) |
| Against a phone sound-level app next to the mic | within about ±5 dB |

Reference (30 Dec 2026, channel 3, MacBook speakers): quiet / loud tone = **58.7 / 66.7 dB** on the meter and
63 / 69 dB on the phone app.

**3. Curve:** press **Tone curve**, then **Start** and, within 5 s, play `wavs/stepped_tones.wav` on the computer. Points
appear up to about 20 kHz (computer speakers and sound card stop there); repeating it should give almost the
same curve.

## Troubleshooting (meter Pi)
| Symptom | Cause and fix |
|---|---|
| Everything reads ~20 dB too high or too low | The sensitivity does not match the conditioner channel: see the channel table above |
| Impossible level (e.g. 155 dB) | The sensitivity was changed: **Settings → Restore defaults → Save and close** |
| **-inf dB** and **CLIPPING** | The DAQ gets a fixed, out-of-range voltage. Right after powering the conditioner or plugging the mic, wait (it can take a few minutes). If it stays: switch off, check that the mic is on INPUT and the DAQ cable on OUTPUT of the same channel, and the screws (CH0H, AGND, CH0L–AGND) |
| **Measure dB** draws no line | It only gives the number. **Noise curve** plots the spectrum; to see low rumble set **Curve f min** to 20, then back to **100** (the tone curve needs it) |
| High level in silence | Look at the peak frequency: 0.05 or 0.10 kHz is mains hum (check the bridge and the shield); 0.02–0.04 kHz is rumble (traffic, ventilation). **High-pass** 100 removes most of it |
| The meter was closed | Desktop icon or menu → *Accessories* → **SPL meter** |

### Sending commands to the Pi without a keyboard
Enable SSH on the Pi (menu → *Preferences* → *Control Centre* → *Interfaces* → **SSH**), then from a computer
on the same network:
```bash
ssh pi@raspberrypi.local          # your user @ your Pi's name
```
- `Connection refused`: SSH is not enabled, or that name belongs to another Pi (`hostname -I` on the meter Pi
  gives its address: use `ssh pi@<address>`).
- `REMOTE HOST IDENTIFICATION HAS CHANGED` after writing a new SD card: `ssh-keygen -R raspberrypi.local`.

## Install — playback Pi
Nothing to install: copy the `wavs/` folder (or clone the repo) and use `aplay` as above.

## Windows (meter only)
Install **InstaCal / MCC DAQ software**, then `pip install mcculw numpy scipy matplotlib`.
The meter tries uldaq first on Linux and mcculw first on Windows.

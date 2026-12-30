#!/usr/bin/env python3
"""
SPL meter + frequency response for an MCC USB-1608G/GX + measurement microphone.

Buttons
  - Measure dB:      records for X s and shows the average level (Leq, dB SPL, unweighted).
  - Response curve (the sound is played by the system under test, e.g. the WAVs from make_wavs.py):
                     * "white noise": records while white noise plays and plots the spectrum
                       in 1/12-octave bands;
                     * "stepped tones": records the whole tone sequence
                       (wavs/stepped_tones.wav) and measures the level of each tone (no sync needed,
                       but the WAV must use the same tone settings).

Backends: uldaq (Linux / Raspberry Pi), mcculw (Windows), or a simulator (--sim) to try the GUI
without hardware.

Run:  python3 spl_meter.py          (real DAQ)
      python3 spl_meter.py --sim    (simulated signal)
      python3 spl_meter.py --touch  (full screen, big buttons, settings in a separate window
                                     with a numeric keypad; for a small touchscreen; can be
                                     combined with --sim)
"""
import json, os, subprocess, sys, threading, time, csv
import numpy as np
from scipy import signal

P0 = 20e-6                       # reference pressure, Pa
CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".spl_meter.json")
CSV_DIR = os.path.join(os.path.expanduser("~"), "spl_curves")   # touch mode saves the curves here
REPO_URL = "https://github.com/BrainCircuitsBehaviorLab/audio_calibration_tools.git"
# shown before a curve is recorded: (WAV to play, how to start)
CURVE_HELP = {
    "noise": ("white_noise.wav",
              "Run it, and when you hear the noise press Start here."),
    "tones": ("stepped_tones.wav",
              "Type the last command but do not press Enter yet.\n"
              "Press Start here and, within 5 seconds, press Enter there."),
}
DEFAULTS = {
    "channel": 0,
    "input_mode": "SE",          # "SE" (single-ended) or "DIFF"
    "range_v": 1.0,              # +-10, +-5, +-2 or +-1 V (1 V: PCB 378A06 with 482C15 at x10)
    "rate": 200000,              # samples/s (USB-1608GX: up to 500 kS/s; >= 100 kS/s for 40 kHz)
    "sensitivity_mv_pa": 140.3,  # mic sensitivity (mV/Pa) incl. conditioner gain; 140.3 = PCB 378A06
                                 # SN 132931 (14.02, 2017 certificate) x 10 (482C15 channel 3)
    "duration_s": 1.0,           # recording time for "Measure dB"
    "highpass_hz": 20.0,         # removes DC/drift before computing the level
    "curve_duration_s": 5.0,     # recording time for the external-source curve
    "f_min": 100.0, "f_max": 40000.0,
    "steps_per_oct": 6,          # stepped tones: same values as in make_wavs.py
    "tone_s": 0.5,
    "gap_s": 0.2,
    "per_hz": True,              # external curve: show spectral density (flat for white noise)
}

# --------------------------------------------------------------------------------------
# DAQ backends: each exposes  acquire(seconds) -> numpy array of volts
# --------------------------------------------------------------------------------------
def tone_frequencies(f_min, f_max, steps_per_oct):
    """Same list as make_wavs.py."""
    n = int(np.floor(steps_per_oct * np.log2(f_max / f_min) + 1e-9))
    return f_min * 2 ** (np.arange(n + 1) / steps_per_oct)

class SimBackend:
    name = "Simulator"
    def __init__(self, cfg): self.cfg = cfg
    def acquire(self, seconds):
        fs = self.cfg["rate"]; n = int(seconds * fs); t = np.arange(n) / fs
        sens = self.cfg["sensitivity_mv_pa"] / 1000.0
        if self.cfg.get("_sim") == "tones":       # simulated tone sequence starting at 2 s
            c = self.cfg; p = P0 * 10 ** (40 / 20) * np.random.randn(n)
            for i, f in enumerate(tone_frequencies(c["f_min"], c["f_max"], c["steps_per_oct"])):
                t0 = 2 + i * (c["tone_s"] + c["gap_s"]); m = (t >= t0) & (t < t0 + c["tone_s"])
                lvl = 75 - 12 * max(0, np.log2(f / 16000))       # roll-off above 16 kHz
                p[m] += np.sqrt(2) * P0 * 10 ** (lvl / 20) * np.sin(2 * np.pi * f * t[m])
            time.sleep(min(seconds, 2)); return sens * p
        p_tone = np.sqrt(2) * P0 * 10 ** (80 / 20)            # 80 dB SPL tone at 8 kHz
        p_noise = P0 * 10 ** (60 / 20) * np.random.randn(n)   # 60 dB SPL broadband noise
        time.sleep(seconds)
        return sens * (p_tone * np.sin(2 * np.pi * 8000 * t) + p_noise) + 0.01

class UldaqBackend:
    name = "uldaq (Linux)"
    def __init__(self, cfg):
        from uldaq import get_daq_device_inventory, DaqDevice, InterfaceType
        self.cfg = cfg
        devs = get_daq_device_inventory(InterfaceType.USB)
        if not devs:
            raise RuntimeError("No MCC USB device found (check the cable and the udev rules of libuldaq).")
        self.dev = DaqDevice(devs[0]); self.dev.connect()
        self.ai = self.dev.get_ai_device()
        self.name = f"uldaq: {devs[0].product_name}"
    def acquire(self, seconds):
        from uldaq import (AiInputMode, Range, ScanOption, AInScanFlag, ScanStatus,
                           create_float_buffer)
        c = self.cfg; n = int(seconds * c["rate"]); ch = int(c["channel"])
        rng = {10.0: Range.BIP10VOLTS, 5.0: Range.BIP5VOLTS, 2.0: Range.BIP2VOLTS,
               1.0: Range.BIP1VOLTS}[float(c["range_v"])]
        mode = AiInputMode.SINGLE_ENDED if c["input_mode"] == "SE" else AiInputMode.DIFFERENTIAL
        buf = create_float_buffer(1, n)
        actual = self.ai.a_in_scan(ch, ch, mode, rng, n, float(c["rate"]),
                                   ScanOption.DEFAULTIO, AInScanFlag.DEFAULT, buf)
        while True:
            status, _ = self.ai.get_scan_status()
            if status != ScanStatus.RUNNING: break
            time.sleep(0.02)
        self.ai.scan_stop()
        self.cfg["rate_actual"] = actual
        return np.array(buf[:n], dtype=float)
    def close(self):
        try: self.dev.disconnect(); self.dev.release()
        except Exception: pass

class MccUlwBackend:
    name = "mcculw (Windows)"
    def __init__(self, cfg):
        from mcculw import ul
        from mcculw.enums import InterfaceType
        self.cfg = cfg; self.ul = ul; self.board = 0
        ul.ignore_instacal()
        devs = ul.get_daq_device_inventory(InterfaceType.USB)
        if not devs: raise RuntimeError("No MCC USB device found.")
        ul.create_daq_device(self.board, devs[0])
        self.name = f"mcculw: {devs[0].product_name}"
    def acquire(self, seconds):
        import ctypes
        from mcculw.enums import ScanOptions, ULRange, AnalogInputMode
        ul = self.ul; c = self.cfg; n = int(seconds * c["rate"]); ch = int(c["channel"])
        ul.a_input_mode(self.board, AnalogInputMode.SINGLE_ENDED if c["input_mode"] == "SE"
                        else AnalogInputMode.DIFFERENTIAL)
        rng = {10.0: ULRange.BIP10VOLTS, 5.0: ULRange.BIP5VOLTS, 2.0: ULRange.BIP2VOLTS,
               1.0: ULRange.BIP1VOLTS}[float(c["range_v"])]
        mh = ul.scaled_win_buf_alloc(n)
        try:
            actual = ul.a_in_scan(self.board, ch, ch, n, int(c["rate"]), rng, mh,
                                  ScanOptions.FOREGROUND | ScanOptions.SCALEDATA)
            arr = ctypes.cast(mh, ctypes.POINTER(ctypes.c_double))
            data = np.ctypeslib.as_array(arr, shape=(n,)).copy()
        finally:
            ul.win_buf_free(mh)
        self.cfg["rate_actual"] = actual
        return data
    def close(self):
        try: self.ul.release_daq_device(self.board)
        except Exception: pass

def open_backend(cfg, sim=False):
    if sim: return SimBackend(cfg)
    errors = []
    for B in ((MccUlwBackend, UldaqBackend) if sys.platform.startswith("win")
              else (UldaqBackend, MccUlwBackend)):
        try: return B(cfg)
        except Exception as e: errors.append(f"{B.name}: {e}")
    raise RuntimeError("Could not open the DAQ:\n" + "\n".join(errors))

# --------------------------------------------------------------------------------------
# Signal processing
# --------------------------------------------------------------------------------------
def to_pascal(volts, cfg):
    v = volts - np.mean(volts)
    fs = cfg.get("rate_actual", cfg["rate"])
    if cfg["highpass_hz"] > 0:
        sos = signal.butter(4, cfg["highpass_hz"], "highpass", fs=fs, output="sos")
        v = signal.sosfiltfilt(sos, v)
    return v / (cfg["sensitivity_mv_pa"] / 1000.0)

def leq_db(p):
    return 20 * np.log10(np.sqrt(np.mean(p ** 2)) / P0)

def dominant_freq(p, fs):
    f, pxx = signal.welch(p, fs, nperseg=min(len(p), 16384))
    return f[np.argmax(pxx[1:]) + 1]

def band_levels(p, fs, f_min, f_max, frac=12, per_hz=False):
    """dB SPL per 1/frac-octave band (energy in each band).
    per_hz=True returns the mean spectral density in each band (dB re 20 uPa / sqrt(Hz)):
    with white noise as the source, a flat speaker then gives a flat curve."""
    f, pxx = signal.welch(p, fs, nperseg=min(len(p), 32768))
    df = f[1] - f[0]
    f_max = min(f_max, fs / 2 * 0.98)
    k = np.arange(np.floor(frac * np.log2(f_min / 1000)), np.ceil(frac * np.log2(f_max / 1000)) + 1)
    centers = 1000 * 2 ** (k / frac)
    out = []
    for fc in centers:
        lo, hi = fc * 2 ** (-1 / (2 * frac)), fc * 2 ** (1 / (2 * frac))
        m = (f >= lo) & (f < hi)
        if m.sum() == 0: continue
        val = np.mean(pxx[m]) if per_hz else np.sum(pxx[m]) * df
        out.append((fc, 10 * np.log10(val / P0 ** 2)))
    return np.array(out)

def tones_from_recording(p, fs, freqs, tone_s, rel_bw=0.04, low_hz=3000.0):
    """Level (dB SPL) of each tone in a long recording of the whole sequence.
    For each frequency: power in a narrow band over time, maximum over time. NaN if the tone does not
    stand out from the background (> 6 dB; > 8 dB below 150 Hz).
    Low tones are only a few Hz apart, so below `low_hz` the signal is downsampled and analysed with long
    windows (65 % of a tone): otherwise each band would also pick up the neighbouring tones."""
    def analyse(x, rate, nper, overlap, smooth_s, f_list):
        f, t, sxx = signal.spectrogram(x, rate, nperseg=nper, noverlap=overlap, scaling="density")
        df = f[1] - f[0]; dt = t[1] - t[0]
        win = max(1, int(smooth_s / dt))
        out = []
        for f0 in f_list:
            hw = max(rel_bw * f0, 2.0 * df)          # at least the Hann main lobe (+-2 bins)
            m = (f >= f0 - hw) & (f <= f0 + hw)
            band = sxx[m].sum(0) * df
            smooth = np.convolve(band, np.ones(win) / win, mode="valid")
            peak = smooth.max(); floor = np.median(band)
            db = 10 * np.log10(peak / P0 ** 2)
            min_ratio = 6.0 if f0 < 150 else 4.0    # the lowest bands are noisier: ask for more
            out.append((f0, db if peak > min_ratio * floor else np.nan))
        return out

    low = freqs[freqs < low_hz]; high = freqs[freqs >= low_hz]
    out = []
    if len(low):
        q = max(1, int(fs // (4 * low_hz)))          # keep the rate >= 4 x low_hz
        x = signal.resample_poly(p, 1, q) if q > 1 else p
        rate = fs / q
        nper = int(0.65 * tone_s * rate)
        out += analyse(x, rate, nper, nper - nper // 8, 0.25 * tone_s, low)
    if len(high):
        nper = 4096 if fs <= 250000 else 8192
        out += analyse(p, fs, nper, nper // 2, 0.6 * tone_s, high)
    return np.array(out)

def tone_level(p, fs, f0, rel_bw=0.05):
    """dB SPL inside +-5 % around f0 (rejects noise and harmonics)."""
    f, pxx = signal.welch(p, fs, nperseg=min(len(p), 32768))
    df = f[1] - f[0]
    m = (f >= f0 * (1 - rel_bw)) & (f <= f0 * (1 + rel_bw))
    return 10 * np.log10(np.sum(pxx[m]) * df / P0 ** 2)

# --------------------------------------------------------------------------------------
# GUI
# --------------------------------------------------------------------------------------
def go_fullscreen(window):
    """Full screen, asked again if it did not take effect: the Raspberry Pi desktop can ignore
    the request when the window is not on screen yet (e.g. at boot)."""
    def ensure():
        if (window.winfo_viewable() and (window.winfo_width() < window.winfo_screenwidth()
                                         or window.winfo_height() < window.winfo_screenheight())):
            window.attributes("-fullscreen", False)     # Tk only re-sends it after a change
            window.attributes("-fullscreen", True)
    window.attributes("-fullscreen", True)
    for ms in (300, 1000, 3000):
        window.after(ms, ensure)

def numeric_keypad(window, label, var, typ):
    """On-screen number pad covering `window`; OK writes the value into `var`.
    (The Raspberry Pi on-screen keyboard does not pop up for Tk programs.)"""
    import tkinter as tk
    from tkinter import ttk

    cover = ttk.Frame(window); cover.place(x=0, y=0, relwidth=1, relheight=1)
    pad = ttk.Frame(cover); pad.place(relx=0.5, rely=0.5, anchor="center")
    text = tk.StringVar(value=var.get())
    ttk.Label(pad, text=label).grid(row=0, column=0, columnspan=3)
    entry = ttk.Entry(pad, textvariable=text, width=14, justify="center")
    entry.grid(row=1, column=0, columnspan=3, sticky="ew", pady=8)
    entry.select_range(0, "end"); entry.icursor("end"); entry.focus_set()
    message = ttk.Label(pad, text=""); message.grid(row=7, column=0, columnspan=3)

    def delete_selection():
        if not entry.selection_present(): return False
        entry.delete("sel.first", "sel.last"); return True
    def type_key(ch):                 # the first key replaces the old (selected) value
        delete_selection(); entry.insert("insert", ch)
    def backspace():
        if not delete_selection() and entry.index("insert") > 0:
            entry.delete(entry.index("insert") - 1)
    def accept(event=None):
        value = text.get().strip().replace(",", ".")
        try: typ(value)
        except ValueError:
            message.config(text="Not a valid number"); return
        var.set(value); cover.destroy()

    for i, ch in enumerate("789456123.0⌫"):
        cmd = backspace if ch == "⌫" else (lambda ch=ch: type_key(ch))
        ttk.Button(pad, text=ch, width=5, command=cmd, takefocus=False).grid(
            row=2 + i // 3, column=i % 3, sticky="nsew", padx=3, pady=3)
    ttk.Button(pad, text="Cancel", width=5, command=cover.destroy).grid(
        row=6, column=0, sticky="nsew", padx=3, pady=(10, 3))
    ttk.Button(pad, text="OK", command=accept).grid(
        row=6, column=1, columnspan=2, sticky="nsew", padx=3, pady=(10, 3))
    entry.bind("<Return>", accept)
    entry.bind("<Escape>", lambda e: cover.destroy())
    return cover

def main():
    import tkinter as tk
    from tkinter import ttk, messagebox, filedialog
    import matplotlib
    matplotlib.use("TkAgg")
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

    cfg = dict(DEFAULTS)
    if os.path.exists(CONFIG_PATH):
        try: cfg.update(json.load(open(CONFIG_PATH)))
        except Exception: pass
    sim = "--sim" in sys.argv
    touch = "--touch" in sys.argv

    root = tk.Tk(); root.withdraw()
    while True:                      # DAQ unplugged at start-up: offer Retry instead of quitting
        try:
            daq = open_backend(cfg, sim); break
        except Exception as e:
            if not messagebox.askretrycancel(
                    "DAQ", f"{e}\n\nConnect the USB-1608GX and press Retry.", parent=root):
                root.destroy(); return
    root.deiconify(); root.title(f"SPL meter — {daq.name}")

    if touch:
        import tkinter.font as tkfont
        for name in ("TkDefaultFont", "TkTextFont", "TkHeadingFont", "TkMenuFont"):
            tkfont.nametofont(name).configure(size=16)
        tkfont.nametofont("TkFixedFont").configure(size=14)    # commands in the instructions
        style = ttk.Style(root)
        style.configure("TButton", padding=(12, 14))
        style.configure("TCheckbutton", padding=8)
        matplotlib.rcParams["font.size"] = 12
        go_fullscreen(root)
        root.bind("<Escape>", lambda e: root.attributes("-fullscreen", False))

    vars_ = {}
    fields = [("Channel", "channel", int), ("Input mode (SE/DIFF)", "input_mode", str),
              ("Range (±V: 10/5/2/1)", "range_v", float), ("Sample rate (S/s)", "rate", int),
              ("Mic sensitivity (mV/Pa)", "sensitivity_mv_pa", float),
              ("Measure time (s)", "duration_s", float), ("High-pass (Hz)", "highpass_hz", float),
              ("White-noise record time (s)", "curve_duration_s", float),
              ("Curve f min (Hz)", "f_min", float), ("Curve f max (Hz)", "f_max", float),
              ("Tones per octave", "steps_per_oct", int), ("Tone length (s)", "tone_s", float),
              ("Gap between tones (s)", "gap_s", float)]
    if touch:                        # settings live in their own full-screen window
        setwin = tk.Toplevel(root); setwin.title("Settings"); setwin.withdraw()
        frm = ttk.Frame(setwin, padding=16); frm.pack(fill="both", expand=True)
        rows = 8                     # two columns of label + entry
    else:
        frm = ttk.Frame(root, padding=8); frm.grid(row=0, column=0, sticky="ns")
        rows = len(fields)
    for i, (label, key, typ) in enumerate(fields):
        r, c = i % rows, 2 * (i // rows)
        ttk.Label(frm, text=label).grid(row=r, column=c, sticky="w", padx=(16 if c else 0, 6))
        v = tk.StringVar(value=str(cfg[key])); vars_[key] = (v, typ)
        if key == "input_mode":
            w = ttk.Combobox(frm, textvariable=v, values=("SE", "DIFF"), state="readonly",
                             width=8 if touch else 10)
        else:
            w = ttk.Entry(frm, textvariable=v, width=10 if touch else 12)
            if touch:
                w.bind("<ButtonRelease-1>", lambda e, l=label, v=v, t=typ: numeric_keypad(setwin, l, v, t))
        w.grid(row=r, column=c + 1, pady=4 if touch else 1)

    per_hz_var = tk.BooleanVar(value=bool(cfg["per_hz"]))
    ttk.Checkbutton(frm, text="White-noise curve per Hz (flat = flat speaker)", variable=per_hz_var).grid(
        row=rows, column=0, columnspan=4, sticky="w", pady=4)

    def restore_defaults():           # only fills the fields; saved like any other change
        for key, (v, _) in vars_.items():
            v.set(str(DEFAULTS[key]))
        per_hz_var.set(DEFAULTS["per_hz"])
    restore = ttk.Button(frm, text="Restore defaults", command=restore_defaults)
    if not touch:
        restore.grid(row=rows + 1, column=0, columnspan=2, sticky="ew", pady=(8, 0))

    def read_cfg():
        for key, (v, typ) in vars_.items():
            cfg[key] = typ(v.get())
        cfg["per_hz"] = bool(per_hz_var.get())
        if cfg["rate"] < 2.2 * cfg["f_max"]:
            raise ValueError("Sample rate must be > 2.2 × f max (e.g. 100 kS/s for 40 kHz).")
        json.dump({k: cfg[k] for k in DEFAULTS}, open(CONFIG_PATH, "w"), indent=1)

    big = tk.StringVar(value="— dB SPL"); info = tk.StringVar(value="Ready")
    try: fig = Figure(figsize=(7, 4.2), dpi=100, layout="constrained"); constrained = True
    except TypeError: fig = Figure(figsize=(7, 4.2), dpi=100); constrained = False  # matplotlib < 3.6
    ax = fig.add_subplot(111)
    # one area for the three views: the dB number, the instructions before a curve, or the plot
    center = ttk.Frame(root, width=700, height=420); center.grid_propagate(False)
    center.rowconfigure(0, weight=1); center.columnconfigure(0, weight=1)
    canvas = FigureCanvasTkAgg(fig, master=center)
    canvas.get_tk_widget().grid(row=0, column=0, sticky="nsew")
    panel = ttk.Frame(center); panel.grid(row=0, column=0, sticky="nsew")
    box = ttk.Frame(panel); box.place(relx=0.5, rely=0.5, anchor="center")
    message = tk.StringVar()
    big_label = ttk.Label(box, textvariable=big, font=("Helvetica", 96 if touch else 64, "bold"))
    message_label = ttk.Label(box, textvariable=message, justify="center")
    guide = ttk.Frame(box)
    guide_title = ttk.Label(guide); guide_title.pack(pady=(0, 8))
    guide_code = ttk.Label(guide, font="TkFixedFont", justify="left"); guide_code.pack()
    guide_foot = ttk.Label(guide, justify="center"); guide_foot.pack(pady=8)
    guide_buttons = ttk.Frame(guide); guide_buttons.pack()
    start_button = ttk.Button(guide_buttons, text="Start"); start_button.pack(side="left", padx=8)
    cancel_button = ttk.Button(guide_buttons, text="Cancel"); cancel_button.pack(side="left", padx=8)
    off_button = ttk.Button(guide_buttons, text="Power off")   # only shown when quitting
    btns = ttk.Frame(root, padding=6)
    if touch:                        # number + status on top, plot fills the middle, buttons below
        sw = root.winfo_screenwidth()
        ttk.Label(root, textvariable=info, wraplength=sw - 40, justify="center").grid(row=0, column=0)
        center.grid(row=1, column=0, sticky="nsew", padx=8)
        btns.grid(row=2, column=0, sticky="ew")
        root.rowconfigure(1, weight=1); root.columnconfigure(0, weight=1)
    else:
        center.grid(row=0, column=1, padx=8)
        ttk.Label(root, textvariable=info).grid(row=1, column=0, columnspan=2)
        btns.grid(row=2, column=0, columnspan=2)
    last_curve = {"data": None, "kind": None}

    buttons = []                     # disabled while recording
    def busy(flag):
        for b in buttons: b.config(state="disabled" if flag else "normal")

    def error(title, msg):
        messagebox.showerror(title, msg, parent=setwin if touch and setwin.winfo_viewable() else root)

    # "back" redraws the last result (after Cancel or an error); "id" stops an old countdown
    view = {"back": None, "id": 0}

    def show_panel(*widgets):
        view["id"] += 1
        canvas.get_tk_widget().grid_remove(); panel.grid()
        for w in (big_label, message_label, guide): w.pack_forget()
        for w in widgets: w.pack(pady=4)

    def show_value(value):
        big.set(value); show_panel(big_label)
        view["back"] = lambda: show_value(value)

    def show_plot():
        view["id"] += 1
        panel.grid_remove(); canvas.get_tk_widget().grid()
        root.update_idletasks()          # give the canvas its size before drawing
        view["back"] = show_plot

    def show_guide(kind, action):
        wav, how = CURVE_HELP[kind]
        guide_title.config(text="On the Raspberry Pi with the DAC Pro, open a terminal")
        guide_code.config(text=f"# first time only:\ngit clone {REPO_URL}\n\n"
                               f"cd audio_calibration_tools\naplay -D hw:CARD=DACPro wavs/{wav}")
        guide_foot.config(text=how)
        start_button.config(text="Start", command=action); off_button.pack_forget()
        info.set(""); show_panel(guide)

    def show_recording(seconds, text):
        show_panel(message_label)
        shown, end = view["id"], time.time() + seconds
        def tick():
            if view["id"] != shown: return       # the result is already on the screen
            left = int(np.ceil(end - time.time()))
            message.set(text(left) if left > 0 else "Processing…")
            root.after(200, tick)
        tick()

    def run_bg(fn, seconds, text):
        try: read_cfg()
        except Exception as e: error("Settings", str(e)); return
        busy(True); info.set("")
        show_recording(seconds(), text)
        def failed(msg):
            view["back"](); error("Error", msg)
        def worker():
            try: fn()
            except Exception as e:
                msg = str(e)
                root.after(0, lambda: failed(msg))
            finally:
                root.after(0, lambda: busy(False))
        threading.Thread(target=worker, daemon=True).start()

    def do_measure():
        v = daq.acquire(cfg["duration_s"]); fs = cfg.get("rate_actual", cfg["rate"])
        p = to_pascal(v, cfg); L = leq_db(p); fd = dominant_freq(p, fs)
        clip = np.max(np.abs(v)) > 0.98 * cfg["range_v"]
        root.after(0, lambda: show_value(f"{L:.1f} dB SPL"))
        root.after(0, lambda: info.set(
            f"Leq over {cfg['duration_s']} s · peak frequency {fd/1000:.2f} kHz · "
            f"max {np.max(np.abs(v)):.3f} V" + ("  ⚠ CLIPPING: use a larger range" if clip else "")))

    def plot_curve(fr, db, title, ylabel="dB SPL"):
        ax.clear(); ax.semilogx(fr, db, "o-", ms=3)
        ax.set_xlabel("Frequency (Hz)"); ax.set_ylabel(ylabel); ax.set_title(title)
        ax.grid(True, which="both", alpha=.3); ax.set_xlim(cfg["f_min"], cfg["f_max"])
        show_plot()
        if not constrained: fig.tight_layout()
        canvas.draw()

    def do_curve_external():
        v = daq.acquire(cfg["curve_duration_s"]); fs = cfg.get("rate_actual", cfg["rate"])
        p = to_pascal(v, cfg)
        bands = band_levels(p, fs, cfg["f_min"], cfg["f_max"], per_hz=cfg["per_hz"])
        last_curve.update(data=bands, kind="noise")
        ylab = "dB SPL / Hz (density)" if cfg["per_hz"] else "dB SPL per 1/12 octave"
        root.after(0, lambda: plot_curve(bands[:, 0], bands[:, 1],
                                         f"Spectrum, total {leq_db(p):.1f} dB SPL", ylab))
        root.after(0, lambda: info.set("Curve ready (Save CSV to keep it)"))

    def tones_seconds():                  # whole sequence + margin to start the playback
        n = len(tone_frequencies(cfg["f_min"], cfg["f_max"], cfg["steps_per_oct"]))
        return n * (cfg["tone_s"] + cfg["gap_s"]) + 8.0

    def do_curve_tones():
        freqs = tone_frequencies(cfg["f_min"], cfg["f_max"], cfg["steps_per_oct"])
        cfg["_sim"] = "tones"
        v = daq.acquire(tones_seconds()); cfg["_sim"] = None
        fs = cfg.get("rate_actual", cfg["rate"])
        res = tones_from_recording(to_pascal(v, cfg), fs, freqs, cfg["tone_s"])
        last_curve.update(data=res, kind="tones")
        ok = np.isfinite(res[:, 1]).sum()
        root.after(0, lambda: plot_curve(res[:, 0], res[:, 1], "Response, stepped tones"))
        root.after(0, lambda: info.set(
            f"{ok}/{len(freqs)} tones detected (Save CSV to keep it)"
            + ("" if ok == len(freqs) else " · missing ones were too quiet or beyond the speaker")))

    def save_csv():
        if last_curve["data"] is None:
            messagebox.showinfo("CSV", "No curve yet.", parent=root); return
        if touch:                     # no keyboard to type a name: date and time, one tap
            name = f"{last_curve['kind']}_{time.strftime('%Y-%m-%d_%H-%M-%S')}.csv"
            fn = os.path.join(CSV_DIR, name)
        else:
            fn = filedialog.asksaveasfilename(parent=root, defaultextension=".csv",
                                              filetypes=[("CSV", "*.csv")])
        if not fn: return
        try:
            if touch: os.makedirs(CSV_DIR, exist_ok=True)
            with open(fn, "w", newline="") as fh:
                w = csv.writer(fh); w.writerow(["frequency_hz", "db_spl"])
                w.writerows(last_curve["data"].tolist())
        except OSError as e:
            error("CSV", str(e)); return
        info.set(f"Saved: {fn}")

    def on_close():
        if hasattr(daq, "close"): daq.close()
        root.destroy()

    def recording(left):
        return f"Recording… {left} s left"

    def measure():
        run_bg(do_measure, lambda: cfg["duration_s"],
               lambda left: f"Measuring for {cfg['duration_s']:g} s…")

    def noise_curve():
        show_guide("noise", lambda: run_bg(do_curve_external, lambda: cfg["curve_duration_s"], recording))

    def tone_curve():
        show_guide("tones", lambda: run_bg(do_curve_tones, tones_seconds, recording))

    cancel_button.config(command=lambda: view["back"]())
    show_value("— dB SPL")
    actions = [("Measure dB", measure),
               ("Curve: white noise", noise_curve),
               ("Curve: stepped tones", tone_curve)]
    if not touch:
        for text, fn in actions:
            b = ttk.Button(btns, text=text, command=fn); b.pack(side="left", padx=4); buttons.append(b)
        ttk.Button(btns, text="Save CSV", command=save_csv).pack(side="left", padx=4)
    else:
        def open_settings():
            setwin.deiconify(); go_fullscreen(setwin)
            setwin.lift(); setwin.focus_force()
        def close_settings():
            try: read_cfg()
            except Exception as e: error("Settings", str(e)); return
            setwin.attributes("-fullscreen", False); setwin.withdraw()
        restore.grid(row=rows + 1, column=0, columnspan=2, sticky="ew", pady=(16, 0), padx=(0, 8))
        ttk.Button(frm, text="✓ Save and close", command=close_settings).grid(
            row=rows + 1, column=2, columnspan=2, sticky="ew", pady=(16, 0), padx=(8, 0))
        setwin.protocol("WM_DELETE_WINDOW", close_settings)
        def ask_quit():                # same panel as the curves: big buttons, no accidental taps
            guide_title.config(text="Quit the SPL meter?")
            guide_code.config(text="")
            guide_foot.config(text="After powering off, unplug the power and plug it back in to switch on again.")
            start_button.config(text="Exit to desktop", command=on_close)
            off_button.config(command=power_off); off_button.pack(side="left", padx=8, before=cancel_button)
            info.set(""); show_panel(guide)
        def power_off():
            problem = ""
            for cmd in (["systemctl", "poweroff"], ["sudo", "-n", "systemctl", "poweroff"]):
                try:
                    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
                    if r.returncode == 0:
                        message.set("Powering off…"); show_panel(message_label); return
                    problem = r.stderr.strip()
                except (OSError, subprocess.TimeoutExpired) as e:
                    problem = str(e)
            view["back"](); error("Power off", f"Could not power off:\n{problem}")
        short = {"Curve: white noise": "Noise curve", "Curve: stepped tones": "Tone curve"}
        ncol = 6 if sw >= 1000 else 3
        items = [(short.get(t, t), fn, True) for t, fn in actions] + [
            ("Save CSV", save_csv, False), ("⚙ Settings", open_settings, True), ("✕ Quit", ask_quit, False)]
        for i, (text, fn, lock) in enumerate(items):
            b = ttk.Button(btns, text=text, command=fn)
            b.grid(row=i // ncol, column=i % ncol, sticky="nsew", padx=4, pady=4)
            if lock: buttons.append(b)
        for c in range(ncol): btns.columnconfigure(c, weight=1)
    root.protocol("WM_DELETE_WINDOW", on_close)
    root.mainloop()

if __name__ == "__main__":
    main()

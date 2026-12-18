"""Tektronix MDO34 helper functions (pyvisa-py, LAN).

Output is ASCII only (the Windows console here is cp932).
"""
import csv
import os
import time

import numpy as np
import pyvisa

IP = "169.254.33.100"  # 12/02 later: scope came back at the panel-set address (was 169.254.8.199)
DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")
INVALID = 9.0e37  # Tek returns 9.91E37 for "no valid measurement"


KNOWN_IPS = ["169.254.33.100", "169.254.8.199"]  # the scope has switched between these two (12/02-12/03)


def connect(ip=None, timeout_ms=10000):
    rm = pyvisa.ResourceManager("@py")
    s = None
    for cand in ([ip] if ip else []) + KNOWN_IPS:
        try:
            s = rm.open_resource(f"TCPIP::{cand}::INSTR", open_timeout=3000)
            break
        except Exception:
            continue
    if s is None:
        found = rm.list_resources("TCPIP?*::INSTR")
        if not found:
            raise RuntimeError("scope not found on LAN")
        s = rm.open_resource(found[0])
    s.timeout = timeout_ms
    s.read_termination = "\n"
    s.write_termination = "\n"
    return s


def wait_opc(s, timeout_ms=30000):
    old = s.timeout
    s.timeout = timeout_ms
    try:
        s.query("*OPC?")
    finally:
        s.timeout = old


def setup_channel(s, ch, scale, position=0.0, offset=0.0, coupling="DC", bw="FULl"):
    s.write(f"SELect:CH{ch} ON")
    s.write(f"CH{ch}:COUPling {coupling}")
    s.write(f"CH{ch}:BANdwidth {bw}")
    s.write(f"CH{ch}:SCAle {scale}")
    s.write(f"CH{ch}:POSition {position}")
    s.write(f"CH{ch}:OFFSet {offset}")


def setup_edge_trigger(s, source="CH1", level=1.5, slope="RISe", mode="AUTO"):
    s.write("TRIGger:A:TYPe EDGe")
    s.write(f"TRIGger:A:EDGE:SOUrce {source}")
    s.write(f"TRIGger:A:EDGE:SLOpe {slope}")
    s.write("TRIGger:A:EDGE:COUPling DC")
    s.write(f"TRIGger:A:LEVel:{source} {level}")
    s.write(f"TRIGger:A:MODe {mode}")


def setup_horizontal(s, scale, reclen=None, position=50):
    s.write(f"HORizontal:SCAle {scale}")
    if reclen:
        s.write(f"HORizontal:RECOrdlength {reclen}")
    s.write(f"HORizontal:POSition {position}")


def run_continuous(s):
    s.write("ACQuire:STOPAfter RUNSTop")
    s.write("ACQuire:STATE RUN")


def single(s, timeout_s=30.0):
    """Arm a single acquisition and wait until it completes. Returns True if triggered."""
    s.write("ACQuire:STATE STOP")
    s.write("ACQuire:STOPAfter SEQuence")
    s.write("ACQuire:STATE RUN")
    time.sleep(0.3)  # avoid reading STATE before the acquisition has actually started
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        if s.query("ACQuire:STATE?").strip() in ("0", "OFF"):
            s.query("*OPC?")
            time.sleep(0.2)
            return True
        time.sleep(0.2)
    return False


def acquire_fresh(s, n_new=2, timeout_s=30.0):
    """Run until at least `n_new` complete acquisitions have been taken with the
    current settings, then stop. Use this after changing the timebase: stopping
    with a fixed sleep can return a record that is only partly refilled
    (12/02: part of the record read as ~0V)."""
    s.write("ACQuire:STOPAfter RUNSTop")
    s.write("ACQuire:STATE RUN")
    time.sleep(0.3)
    n0 = int(float(s.query("ACQuire:NUMACq?")))
    t0 = time.time()
    ok = False
    while time.time() - t0 < timeout_s:
        if int(float(s.query("ACQuire:NUMACq?"))) - n0 >= n_new:
            ok = True
            break
        time.sleep(0.2)
    s.write("ACQuire:STATE STOP")
    s.query("*OPC?")
    time.sleep(0.2)
    return ok


def measure(s, mtype, source="CH1"):
    s.write(f"MEASUrement:IMMed:SOUrce1 {source}")
    s.write(f"MEASUrement:IMMed:TYPe {mtype}")
    v = float(s.query("MEASUrement:IMMed:VALue?"))
    return None if abs(v) >= INVALID else v


def get_waveform(s, source="CH1"):
    """Return (t, v) numpy arrays for the displayed record of `source`."""
    s.write(f"DATa:SOUrce {source}")
    s.write("DATa:ENCdg RIBinary")
    s.write("WFMOutpre:BYT_Nr 2")
    n = int(float(s.query("HORizontal:RECOrdlength?")))
    s.write("DATa:STARt 1")
    s.write(f"DATa:STOP {n}")
    xinc = float(s.query("WFMOutpre:XINcr?"))
    xzero = float(s.query("WFMOutpre:XZEro?"))
    ymult = float(s.query("WFMOutpre:YMUlt?"))
    yoff = float(s.query("WFMOutpre:YOFf?"))
    yzero = float(s.query("WFMOutpre:YZEro?"))
    old = s.timeout
    s.timeout = max(old, 60000)
    try:
        raw = s.query_binary_values("CURVe?", datatype="h", is_big_endian=True, container=np.array)
    finally:
        s.timeout = old
    v = (raw.astype(float) - yoff) * ymult + yzero
    t = xzero + np.arange(len(v)) * xinc
    return t, v


def save_csv(path, t, cols, names):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t_s"] + list(names))
        for i in range(len(t)):
            w.writerow([f"{t[i]:.9e}"] + [f"{c[i]:.5f}" for c in cols])


def screenshot(s, path):
    """Save the scope screen as PNG on the PC."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = '"E:/claude_tmp.png"'
    try:
        s.write("SAVe:IMAGe:FILEFormat PNG")
        s.write(f"SAVe:IMAGe {tmp}")
        wait_opc(s)
        s.write(f"FILESystem:READFile {tmp}")
        data = s.read_raw()
        s.write(f"FILESystem:DELEte {tmp}")
    except Exception:
        # Fallback: hardcopy straight to the interface
        s.write("HARDCopy:FORMat PNG")
        s.write("HARDCopy:PORT ETHernet")
        s.write("HARDCopy STARt")
        data = s.read_raw()
    with open(path, "wb") as f:
        f.write(data)
    return len(data)


def pulse_stats(t, v, thr):
    """Edges of a digital-ish waveform: returns dict with freq, duty, high/low level."""
    hi = v > thr
    rises = np.where(~hi[:-1] & hi[1:])[0]
    falls = np.where(hi[:-1] & ~hi[1:])[0]
    out = {"vmax": float(v.max()), "vmin": float(v.min()), "vmean": float(v.mean()),
           "n_rise": int(len(rises)), "n_fall": int(len(falls)), "frac_high": float(hi.mean())}
    if len(rises) >= 2:
        per = np.diff(t[rises])
        out["period_s"] = float(np.median(per))
        out["freq_hz"] = 1.0 / out["period_s"]
        # duty from complete cycles
        d = []
        for r0, r1 in zip(rises[:-1], rises[1:]):
            f = falls[(falls > r0) & (falls < r1)]
            if len(f):
                d.append((t[f[0]] - t[r0]) / (t[r1] - t[r0]))
        if d:
            out["duty"] = float(np.median(d))
    return out

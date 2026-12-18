"""P1 (no card): J1 P+ voltage on CH1 (probe on the PSU lead), 20 mV/div around 3.8 V.
Unplugging USB -> battery current flows -> P+ dips by the lead drop; shutdown -> back to the idle level.

usage:
  python -I scripts/p1v.py idle            # print the P+ level now (AUTO)
  python -I scripts/p1v.py arm [hdiv]      # trigger = falling, idle - 8 mV (HF reject), single
  python -I scripts/p1v.py read <tag>
"""
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tek  # noqa: E402

VDIV = 0.02
STATE = os.path.join(tek.DATA_DIR, "_p1v_idle.txt")


def setup(s, offset):
    s.write("SELect:CH1 ON")
    s.write("CH1:COUPling DC")
    s.write("CH1:BANdwidth TWEnty")       # 20 MHz BW limit, less noise
    s.write(f"CH1:SCAle {VDIV}")
    s.write(f"CH1:OFFSet {offset}")
    s.write("CH1:POSition 0")
    for ch in (2, 3, 4):
        s.write(f"SELect:CH{ch} OFF")


def idle(s):
    s.write("ACQuire:STATE STOP")
    s.write("ACQuire:MODe HIRes")
    tek.setup_horizontal(s, 10e-3, reclen=100000, position=50)
    s.write("TRIGger:A:MODe AUTO")
    # coarse first (0.5 V/div from 0 V), so the fine window can be centred on the real level
    setup(s, 0.0)
    s.write("CH1:SCAle 0.5")
    s.write("CH1:POSition -3")
    tek.acquire_fresh(s, n_new=2, timeout_s=5)
    t, v = tek.get_waveform(s, "CH1")
    print(f"P+ coarse: {v.mean():.3f} V")
    if v.mean() < 2.5:
        print("  !! P+ below 2.5 V - PSU output off or probe not on P+")
    setup(s, round(float(v.mean()), 3))
    tek.acquire_fresh(s, n_new=2, timeout_s=5)
    t, v = tek.get_waveform(s, "CH1")
    print(f"P+ idle: mean={v.mean():.4f} V  min={v.min():.4f}  max={v.max():.4f}  sd={v.std()*1e3:.2f} mV")
    with open(STATE, "w") as f:
        f.write(f"{v.mean():.5f}")
    return v.mean()


def arm(hdiv):
    s = tek.connect()
    s.clear()
    s.write("*CLS")
    m = idle(s)
    setup(s, round(m, 3))
    s.write("ACQuire:MODe HIRes")
    tek.setup_horizontal(s, hdiv, reclen=1_000_000, position=10)
    tek.setup_edge_trigger(s, "CH1", level=m - 0.008, slope="FALL", mode="NORMal")
    s.write("TRIGger:A:EDGE:COUPling HFRej")
    s.query("*OPC?")
    s.write("ACQuire:STOPAfter SEQuence")
    s.write("ACQuire:STATE RUN")
    time.sleep(0.5)
    st = s.query("ACQuire:STATE?").strip()
    print(f"armed: falling {m-0.008:.4f} V, {hdiv}s/div, trigger at 10% (pre-fill {hdiv:.1f} s)"
          + ("" if st not in ("0", "OFF") else "  <-- ALREADY TRIGGERED"))
    s.close()


def roll(hdiv=10.0):
    """No trigger: one free-running 10-div record (default 100 s). Unplug USB while it runs."""
    s = tek.connect()
    s.clear()
    s.write("*CLS")
    m = float(open(STATE).read()) if os.path.exists(STATE) else 3.8
    s.write("ACQuire:STATE STOP")
    setup(s, round(m, 3))
    s.write(f"CH1:SCAle {os.environ.get('P1V_VDIV', '0.05')}")  # default 50 mV/div: +-250 mV around the idle level
    s.write("ACQuire:MODe HIRes")
    tek.setup_horizontal(s, hdiv, reclen=1_000_000, position=0)
    s.write("TRIGger:A:MODe AUTO")
    s.query("*OPC?")
    s.write("ACQuire:STOPAfter SEQuence")
    s.write("ACQuire:STATE RUN")
    with open(STATE + ".t0", "w") as f:
        f.write(f"{time.time():.3f}")
    print(f"ROLLING: {hdiv*10:.0f} s record started at {time.strftime('%H:%M:%S')}")
    s.close()


def read(tag):
    s = tek.connect()
    st = s.query("ACQuire:STATE?").strip()
    if st not in ("0", "OFF"):
        print(f"NOT TRIGGERED yet (state={st})")
        s.close()
        return
    t, v = tek.get_waveform(s, "CH1")
    m0 = float(open(STATE).read()) if os.path.exists(STATE) else np.median(v[t < 0])
    dt = t[1] - t[0]
    k = max(1, int(5e-3 / dt))                  # 5 ms moving average
    sm = np.convolve(v, np.ones(k) / k, mode="same")
    pre = sm[(t < -0.05) & (t > t[0] + 0.01)]
    print(f"n={len(v)} dt={dt:.2e}s span {t[0]:.2f}..{t[-1]:.2f}s  idle(file)={m0:.4f}  pre-trigger={pre.mean():.4f}")
    # per 100 ms summary
    for a in np.arange(np.floor(t[0] * 10) / 10, t[-1], max(0.1, (t[-1] - t[0]) / 40)):
        sel = (t >= a) & (t < a + max(0.1, (t[-1] - t[0]) / 40))
        if sel.any():
            dv = (sm[sel].mean() - pre.mean()) * 1e3
            print(f"  t={a:7.2f}s  mean {sm[sel].mean():.4f} V  (dV {dv:+6.1f} mV)  min {v[sel].min():.4f}")
    base = os.path.join(tek.DATA_DIR, tag)
    tek.save_csv(base + ".csv", t, [v], ["P+_V"])
    try:
        print("png bytes:", tek.screenshot(s, base + ".png"))
    except Exception as ex:
        print("screenshot failed:", type(ex).__name__, ex)
    s.write("TRIGger:A:MODe AUTO")
    s.close()


if __name__ == "__main__":
    c = sys.argv[1]
    if c == "idle":
        s = tek.connect(); s.clear(); idle(s); tek.run_continuous(s); s.close()
    elif c == "roll":
        roll(float(sys.argv[2]) if len(sys.argv) > 2 else 10.0)
    elif c == "arm":
        arm(float(sys.argv[2]) if len(sys.argv) > 2 else 2.0)
    else:
        read(sys.argv[2] if len(sys.argv) > 2 else time.strftime("P1v_%H%M%S"))

"""P1: power-off sequence after unplugging USB.  CH1 = VBUS, CH3 = DAT0.

usage:
  python -I scripts/p1.py arm            # quick level check + arm single (VBUS falling 4V)
  python -I scripts/p1.py read <tag>     # after the unplug: read both channels, analyse, save
"""
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tek  # noqa: E402

HDIV, RECLEN, HPOS = float(os.environ.get("P1_HDIV", "0.5")), 1_000_000, 10   # default 5 s window, trigger at 10 %


def level(s, ch):
    t, v = tek.get_waveform(s, f"CH{ch}")
    return v.mean(), v.min(), v.max()


def arm():
    s = tek.connect()
    s.clear()
    s.write("ACQuire:STATE STOP")
    s.write("*CLS")
    tek.setup_channel(s, 1, scale=2.0, position=-3.0)   # VBUS 0..5V
    tek.setup_channel(s, 3, scale=1.0, position=-3.0)   # DAT0 0..3.3V
    for ch in (2, 4):
        s.write(f"SELect:CH{ch} OFF")
    # quick idle check, short record
    s.write("ACQuire:MODe SAMple")
    tek.setup_horizontal(s, 1e-3, reclen=10000, position=50)
    tek.setup_edge_trigger(s, "CH1", level=4.0, slope="FALL", mode="AUTO")
    tek.acquire_fresh(s, n_new=1, timeout_s=3)
    for ch, name in ((1, "VBUS"), (3, "DAT0")):
        m, lo, hi = level(s, ch)
        print(f"{name}: mean={m:.2f} min={lo:.2f} max={hi:.2f}")
    s.write("ACQuire:MODe PEAKdetect")
    tek.setup_horizontal(s, HDIV, reclen=RECLEN, position=HPOS)
    s.write("TRIGger:A:MODe NORMal")
    s.query("*OPC?")
    s.write("ACQuire:STOPAfter SEQuence")
    s.write("ACQuire:STATE RUN")
    time.sleep(0.8)  # pre-trigger fill (0.5 s)
    st = s.query("ACQuire:STATE?").strip()
    print(f"armed (VBUS falling 4V, {HDIV}s/div, trigger at 10%)" + ("" if st not in ("0", "OFF") else "  <-- ALREADY TRIGGERED"))
    s.close()


def runs(t, x):
    """start/end times of True runs."""
    e = np.where(x[1:] != x[:-1])[0] + 1
    idx = np.r_[0, e, len(x)]
    out = [(t[a], t[b - 1], bool(x[a])) for a, b in zip(idx[:-1], idx[1:])]
    return out


def read(tag):
    s = tek.connect()
    st = s.query("ACQuire:STATE?").strip()
    if st not in ("0", "OFF"):
        print(f"NOT TRIGGERED yet (state={st})")
        s.close()
        return
    t, vb = tek.get_waveform(s, "CH1")
    _, d0 = tek.get_waveform(s, "CH3")
    dt = t[1] - t[0]
    print(f"n={len(t)} dt={dt:.2e}s span {t[0]:.3f}..{t[-1]:.3f}s")
    print(f"VBUS: before {vb[t < -0.05].mean():.2f}V  after+0.5s {vb[(t > 0.5) & (t < 0.6)].mean():.2f}V  end {vb[-1000:].mean():.2f}V")
    for thr in (4.0, 2.5, 1.0):
        i = np.where((t > -0.1) & (vb < thr))[0]
        print(f"  VBUS < {thr}V first at {t[i[0]]*1e3:.1f} ms" if len(i) else f"  VBUS never < {thr}V")
    # DAT0: activity = low samples (peak detect keeps the minima)
    lo = d0 < 1.65
    hiv = d0 > 2.5
    act = np.where(lo)[0]
    print(f"DAT0: before {np.median(d0[t < -0.05]):.2f}V  end {d0[-1000:].mean():.2f}V")
    # bursts: group low samples with gaps > 20 ms
    if len(act):
        ta = t[act]
        g = np.split(ta, np.where(np.diff(ta) > 0.02)[0] + 1)
        print(f"  DAT0 low-activity groups (gap>20ms): {len(g)}")
        for x in g:
            print(f"    {x[0]*1e3:9.1f} .. {x[-1]*1e3:9.1f} ms  len {(x[-1]-x[0])*1e3:7.1f} ms")
    # when does the DAT0 high level (pull-up to SD VDD) disappear for good?
    hi_idx = np.where(hiv)[0]
    if len(hi_idx):
        print(f"  DAT0 last sample > 2.5V at {t[hi_idx[-1]]*1e3:.1f} ms")
    for thr in (2.5, 1.5, 0.5):
        # after the last activity, first time the smoothed level falls below thr and stays
        k = max(1, int(1e-3 / dt))
        sm = np.convolve(d0, np.ones(k) / k, mode="same")
        stay = np.where(sm > thr)[0]
        if len(stay) and stay[-1] < len(t) - 1:
            print(f"  DAT0 (1ms avg) last above {thr}V at {t[stay[-1]]*1e3:.1f} ms")
    base = os.path.join(tek.DATA_DIR, tag)
    tek.save_csv(base + ".csv", t, [vb, d0], ["VBUS_V", "DAT0_V"])
    try:
        print("png bytes:", tek.screenshot(s, base + ".png"))
    except Exception as ex:
        print("screenshot failed:", type(ex).__name__, ex)
    s.write("TRIGger:A:MODe AUTO")
    s.write("ACQuire:MODe SAMple")
    s.close()


if __name__ == "__main__":
    if sys.argv[1] == "arm":
        arm()
    else:
        read(sys.argv[2] if len(sys.argv) > 2 else time.strftime("P1_%H%M%S"))

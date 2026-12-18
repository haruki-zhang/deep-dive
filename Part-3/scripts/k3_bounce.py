"""K3: key bounce on an ADC node (CH1).

usage:
  python -I scripts/k3_bounce.py arm  [fall|rise] [hscale_s]   # set up + arm single (returns at once)
  python -I scripts/k3_bounce.py read <tag> [thr_V]              # after the key press: read, analyse, save
"""
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tek  # noqa: E402


def arm(slope="fall", hscale=1e-3):
    s = tek.connect()
    s.write("*CLS")
    tek.setup_channel(s, 1, scale=1.0, position=-3.0)
    for ch in (2, 3, 4):
        s.write(f"SELect:CH{ch} OFF")
    s.write("ACQuire:MODe SAMple")
    tek.setup_horizontal(s, hscale, reclen=100000, position=20)  # trigger at 20% of the screen
    # idle level check (auto trigger, fresh record)
    tek.setup_edge_trigger(s, "CH1", level=1.65, slope="FALL", mode="AUTO")
    tek.acquire_fresh(s)
    t, v = tek.get_waveform(s, "CH1")
    print(f"idle: mean={v.mean():.3f} min={v.min():.2f} max={v.max():.2f}")
    tek.setup_edge_trigger(s, "CH1", level=1.65, slope="FALL" if slope == "fall" else "RISe", mode="NORMal")
    s.write("ACQuire:STOPAfter SEQuence")
    s.write("ACQuire:STATE RUN")
    time.sleep(0.5)
    print("armed:", slope, hscale, "s/div; state =", s.query("ACQuire:STATE?").strip())
    s.close()


def read(tag, thr=1.65):
    s = tek.connect()
    state = s.query("ACQuire:STATE?").strip()
    if state not in ("0", "OFF"):
        print("NOT TRIGGERED yet (state=%s)" % state)
        s.close()
        return
    t, v = tek.get_waveform(s, "CH1")
    hi = v > thr
    edges = np.where(hi[1:] != hi[:-1])[0]
    print(f"n={len(v)} dt={t[1]-t[0]:.2e}s  min={v.min():.2f} max={v.max():.2f}")
    print(f"threshold crossings: {len(edges)}")
    if len(edges):
        te = t[edges]
        print("first crossing t=%.3e s, last crossing t=%.3e s, bounce span = %.1f us"
              % (te[0], te[-1], (te[-1] - te[0]) * 1e6))
        print("crossing times (us):", np.round(te[:40] * 1e6, 2).tolist())
    # settled level after the edges
    tail = v[t > (t[edges[-1]] + 1e-3)] if len(edges) else v
    if len(tail):
        print(f"settled level (after last crossing + 1ms): mean={tail.mean():.3f}")
    base = os.path.join(tek.DATA_DIR, f"K3_{tag}")
    tek.save_csv(base + ".csv", t, [v], ["CH1_V"])
    try:
        print("png bytes:", tek.screenshot(s, base + ".png"))
    except Exception as e:
        print("screenshot failed:", type(e).__name__, e)
    s.close()


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "arm":
        arm(sys.argv[2] if len(sys.argv) > 2 else "fall",
            float(sys.argv[3]) if len(sys.argv) > 3 else 1e-3)
    else:
        read(sys.argv[2], float(sys.argv[3]) if len(sys.argv) > 3 else 1.65)

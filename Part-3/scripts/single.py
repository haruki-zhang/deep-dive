"""Generic single-shot capture on CH1 (one probe).

usage:
  python -I scripts/single.py arm  --vdiv 1 --pos -3 --hdiv 0.1 --hpos 10 --slope rise --level 1.5
  python -I scripts/single.py read <tag>
  python -I scripts/single.py idle            # just print the current CH1 level (auto trigger)

arm  : sets CH1, horizontal and edge trigger (NORMAL), prints the idle level, then arms a
       single acquisition and returns immediately.
read : if the scope has stopped (triggered), reads CH1, saves CSV + PNG to data/<tag>.*,
       prints a summary of threshold crossings at 10/50/90 % of the swing.
"""
import argparse
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tek  # noqa: E402


def idle_level(s):
    s.write("TRIGger:A:MODe AUTO")
    tek.acquire_fresh(s)
    t, v = tek.get_waveform(s, "CH1")
    print(f"idle: mean={v.mean():.3f} min={v.min():.2f} max={v.max():.2f}")
    return v


def save_pending(s):
    """If the scope is stopped, the record on screen may be a trigger that was never read
    (12/02: a triggered record was lost by re-arming). Save it before touching settings."""
    if s.query("ACQuire:STATE?").strip() in ("0", "OFF"):
        tag = time.strftime("_pending_%H%M%S")
        t, v = tek.get_waveform(s, "CH1")
        tek.save_csv(os.path.join(tek.DATA_DIR, tag + ".csv"), t, [v], ["CH1_V"])
        print(f"saved previous stopped record -> data/{tag}.csv (min={v.min():.2f} max={v.max():.2f})")


def arm(a):
    s = tek.connect()
    s.write("*CLS")
    save_pending(s)
    tek.setup_channel(s, 1, scale=a.vdiv, position=a.pos)
    for ch in (2, 3, 4):
        s.write(f"SELect:CH{ch} OFF")
    s.write(f"ACQuire:MODe {a.acq}")
    tek.setup_horizontal(s, a.hdiv, reclen=a.reclen, position=a.hpos)
    tek.setup_edge_trigger(s, "CH1", level=a.level, slope="RISe" if a.slope == "rise" else "FALL", mode="AUTO")
    idle_level(s)
    s.write("TRIGger:A:MODe NORMal")
    s.write("ACQuire:STOPAfter SEQuence")
    s.write("ACQuire:STATE RUN")
    time.sleep(0.5)
    st = s.query("ACQuire:STATE?").strip()
    print(f"armed: {a.slope} {a.level}V, {a.hdiv}s/div, hpos {a.hpos}%, state={st}"
          + ("" if st not in ("0", "OFF") else "  <-- already triggered (noise?)"))
    s.close()


def read(tag):
    s = tek.connect()
    st = s.query("ACQuire:STATE?").strip()
    if st not in ("0", "OFF"):
        print(f"NOT TRIGGERED yet (state={st})")
        s.close()
        return
    t, v = tek.get_waveform(s, "CH1")
    lo, hi_ = np.percentile(v, 1), np.percentile(v, 99)
    print(f"n={len(v)} dt={t[1]-t[0]:.3e}s span={t[-1]-t[0]:.4g}s  min={v.min():.3f} max={v.max():.3f}"
          f"  p1={lo:.3f} p99={hi_:.3f}")
    n5 = max(1, len(v) // 20)
    print(f"  first 5%: mean={v[:n5].mean():.3f} sd={v[:n5].std():.3f} | last 5%: mean={v[-n5:].mean():.3f} sd={v[-n5:].std():.3f}")
    for frac in (0.1, 0.5, 0.9):
        thr = lo + frac * (hi_ - lo)
        h = v > thr
        e = np.where(h[1:] != h[:-1])[0]
        txt = ", ".join(f"{t[i]*1e3:.4f}ms{'^' if h[i+1] else 'v'}" for i in e[:12])
        print(f"  thr {thr:.3f}V ({int(frac*100)}%): {len(e)} crossings  {txt}")
    base = os.path.join(tek.DATA_DIR, tag)
    tek.save_csv(base + ".csv", t, [v], ["CH1_V"])
    try:
        print("png bytes:", tek.screenshot(s, base + ".png"))
    except Exception as ex:
        print("screenshot failed:", type(ex).__name__, ex)
    s.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["arm", "read", "idle"])
    p.add_argument("tag", nargs="?", default="capture")
    p.add_argument("--vdiv", type=float, default=1.0)
    p.add_argument("--pos", type=float, default=-3.0)
    p.add_argument("--hdiv", type=float, default=1e-3)
    p.add_argument("--hpos", type=float, default=20)
    p.add_argument("--slope", choices=["rise", "fall"], default="rise")
    p.add_argument("--level", type=float, default=1.5)
    p.add_argument("--reclen", type=int, default=100000)
    p.add_argument("--acq", default="SAMple")
    a = p.parse_args()
    if a.cmd == "arm":
        arm(a)
    elif a.cmd == "read":
        read(a.tag)
    else:
        s = tek.connect()
        idle_level(s)
        s.write("ACQuire:STOPAfter RUNSTop")
        s.write("ACQuire:STATE RUN")
        s.close()

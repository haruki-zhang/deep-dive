"""S4/S5: fast DAT0 capture with a hand-held probe.

usage:
  python -I scripts/dat0.py prep          # configure + test now (probe not needed)
  python -I scripts/dat0.py go  [tag]     # run the moment the probe is on DAT0

go = 3 captures back to back, each copied into REF memory inside the scope so the
probe only has to stay on while the scope acquires (~6-8 s). Readout happens after
"RELEASE PROBE" is printed.
  A  4 s window, 400 ms/div, peak detect, 1M pts  -> burst period (S4)
  B  2 ms window, 200 us/div, sample, 1M pts      -> one burst / busy low (S5)
  C  400 us window (scope caps at 2.5 GS/s), 10 us/div, sample, 1M pts     -> bit-level, data rate (S2)
Trigger: DAT0 falling edge 1.65 V (idle is high). If no trigger within the wait time
the capture is forced, so the script never hangs.
"""
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tek  # noqa: E402

LEVEL = 1.65
CAPS = [  # name, s/div, reclen, acq mode, hpos %, wait for trigger (s), ref
    ("A_4s", 0.4, 1_000_000, "PEAKdetect", 10, 1.5, "REF1"),
    ("B_2ms", 200e-6, 1_000_000, "SAMple", 10, 1.5, "REF2"),
    ("C_400us", 10e-6, 1_000_000, "SAMple", 10, 1.5, "REF3"),
]


def base_setup(s):
    s.write("*CLS")
    tek.setup_channel(s, 1, scale=1.0, position=-3.0)
    for ch in (2, 3, 4):
        s.write(f"SELect:CH{ch} OFF")
    tek.setup_edge_trigger(s, "CH1", level=LEVEL, slope="FALL", mode="NORMal")


def quick_level(s):
    s.write("TRIGger:A:MODe AUTO")
    s.write("ACQuire:MODe SAMple")
    tek.setup_horizontal(s, 1e-3, reclen=10_000, position=50)
    tek.acquire_fresh(s, n_new=1, timeout_s=3)
    t, v = tek.get_waveform(s, "CH1")
    return float(v.mean()), float(v.min()), float(v.max())


def capture(s, name, hdiv, reclen, acq, hpos, wait, ref):
    s.write("ACQuire:STATE STOP")
    s.write(f"ACQuire:MODe {acq}")
    tek.setup_horizontal(s, hdiv, reclen=reclen, position=hpos)
    s.write("TRIGger:A:MODe NORMal")
    s.write("ACQuire:STOPAfter SEQuence")
    s.write("ACQuire:STATE RUN")
    t0 = time.time()
    time.sleep(0.2)
    forced = False
    win = hdiv * 10
    while True:
        if s.query("ACQuire:STATE?").strip() in ("0", "OFF"):
            break
        if not forced and time.time() - t0 > wait + win:
            s.write("TRIGger FORCe")
            forced = True
        if time.time() - t0 > wait + 3 * win + 5:
            s.write("ACQuire:STATE STOP")
            break
        time.sleep(0.05)
    s.query("*OPC?")
    s.write(f"SAVe:WAVEform CH1,{ref}")
    s.query("*OPC?")
    print(f"  {name}: {'FORCED (no DAT0 edge)' if forced else 'triggered'} in {time.time()-t0:.1f}s -> {ref}", flush=True)
    return forced


def read_ref(s, ref):
    s.write(f"DATa:SOUrce {ref}")
    s.write("DATa:ENCdg RIBinary")
    s.write("WFMOutpre:BYT_Nr 2")
    s.write("DATa:STARt 1")
    s.write("DATa:STOP 100000000")
    xinc = float(s.query("WFMOutpre:XINcr?"))
    xzero = float(s.query("WFMOutpre:XZEro?"))
    ymult = float(s.query("WFMOutpre:YMUlt?"))
    yoff = float(s.query("WFMOutpre:YOFf?"))
    yzero = float(s.query("WFMOutpre:YZEro?"))
    old = s.timeout
    s.timeout = 120000
    try:
        raw = s.query_binary_values("CURVe?", datatype="h", is_big_endian=True, container=np.array)
    finally:
        s.timeout = old
    v = (raw.astype(float) - yoff) * ymult + yzero
    t = xzero + np.arange(len(v)) * xinc
    return t, v


def summarize(name, t, v):
    lo = v < LEVEL
    e = np.where(lo[1:] != lo[:-1])[0]
    falls = e[lo[e + 1]]
    print(f"[{name}] n={len(v)} dt={t[1]-t[0]:.3e}s span={t[-1]-t[0]:.4g}s min={v.min():.2f} max={v.max():.2f} "
          f"low-fraction={lo.mean()*100:.2f}%  edges={len(e)}")
    if len(e) == 0:
        return
    # low runs (busy / data) and gaps between activity groups
    starts = e[lo[e + 1]] + 1
    ends = e[~lo[e + 1]] + 1
    if lo[0]:
        starts = np.r_[0, starts]
    if lo[-1]:
        ends = np.r_[ends, len(v)]
    widths = (ends - starts) * (t[1] - t[0])
    print(f"   low pulses: {len(widths)}  width min/median/max = {widths.min()*1e6:.3g}/{np.median(widths)*1e6:.3g}/{widths.max()*1e6:.3g} us")
    big = np.argsort(widths)[-5:][::-1]
    print("   longest lows: " + ", ".join(f"{widths[i]*1e6:.4g}us@{t[starts[i]]*1e3:.4g}ms" for i in big))
    # activity groups: edges closer than 1% of span belong to one burst
    te = t[e]
    gap = max((t[-1] - t[0]) / 1000, 5 * (t[1] - t[0]))
    grp = np.split(te, np.where(np.diff(te) > gap)[0] + 1)
    print(f"   activity groups (gap>{gap*1e3:.3g}ms): {len(grp)}")
    for g in grp[:12]:
        print(f"     {g[0]*1e3:10.4f} ms .. {g[-1]*1e3:10.4f} ms  len={(g[-1]-g[0])*1e3:.4g} ms  edges={len(g)}")
    if len(grp) >= 2:
        st = np.array([g[0] for g in grp])
        print(f"   group start intervals (ms): {np.round(np.diff(st)*1e3, 2).tolist()[:12]}")
    if len(falls) > 2 and (t[-1] - t[0]) < 1e-3:
        d = np.diff(t[falls])
        print(f"   min fall-to-fall {d.min()*1e9:.1f} ns -> rough upper bit rate {1/d.min()/1e6:.1f} Mb/s per line")


def go(tag):
    s = tek.connect()
    t0 = time.time()
    base_setup(s)
    m, lo_, hi_ = quick_level(s)
    print(f"probe level now: mean={m:.2f} min={lo_:.2f} max={hi_:.2f} ({time.time()-t0:.1f}s)", flush=True)
    # 12/02 run 01: probe read 0V for all captures and only touched at the end.
    # Wait (up to 30 s) until 3.3V is seen, then capture at once.
    while hi_ < 2.0 and time.time() - t0 < 30:
        m, lo_, hi_ = quick_level(s)
    if hi_ < 2.0:
        print("  !! no 3.3V within 30s - probe not on DAT0 (capturing anyway)", flush=True)
    else:
        print(f"  contact OK at {time.time()-t0:.1f}s (mean={m:.2f}) -> capturing", flush=True)
    for c in CAPS:
        capture(s, *c)
    m2, lo2, hi2 = quick_level(s)
    print(f"probe level at end: mean={m2:.2f} min={lo2:.2f} max={hi2:.2f}", flush=True)
    print(f"==> RELEASE PROBE  (held {time.time()-t0:.1f}s)", flush=True)
    for name, *_rest, ref in CAPS:
        t, v = read_ref(s, ref)
        summarize(name, t, v)
        tek.save_csv(os.path.join(tek.DATA_DIR, f"{tag}_{name}.csv"), t, [v], ["DAT0_V"])
    tek.run_continuous(s)
    s.write("TRIGger:A:MODe AUTO")
    s.close()
    print(f"saved data/{tag}_*.csv  (total {time.time()-t0:.1f}s)")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "prep"
    tag = sys.argv[2] if len(sys.argv) > 2 else time.strftime("S4_dat0_%H%M%S")
    if cmd == "go":
        go(tag)
    else:
        go("_dryrun")

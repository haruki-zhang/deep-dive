"""D3: backlight EN (U19 pin1) PWM check on CH1.

usage: python -I scripts/d3_backlight.py <tag>
Captures at several timebases, prints freq/duty/levels, saves CSV + PNG to data/.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tek  # noqa: E402

tag = sys.argv[1] if len(sys.argv) > 1 else "default"
s = tek.connect()
s.write("*CLS")
tek.setup_channel(s, 1, scale=1.0, position=-3.0)
for ch in (2, 3, 4):
    s.write(f"SELect:CH{ch} OFF")
tek.setup_edge_trigger(s, "CH1", level=1.65, slope="RISe", mode="AUTO")
s.write("ACQuire:MODe SAMple")

results = []
for hscale in (1e-3, 100e-6, 10e-6):
    tek.setup_horizontal(s, hscale, reclen=100000)
    tek.acquire_fresh(s)
    t, v = tek.get_waveform(s, "CH1")
    st = tek.pulse_stats(t, v, 1.65)
    st["hscale"] = hscale
    results.append(st)
    print(f"--- {hscale*1e6:.0f} us/div, {len(v)} pts")
    for k in ("vmax", "vmin", "vmean", "frac_high", "n_rise", "freq_hz", "duty"):
        if k in st:
            print(f"  {k:10s} = {st[k]:.6g}")
    base = os.path.join(tek.DATA_DIR, f"D3_{tag}_{int(hscale*1e6)}us")
    tek.save_csv(base + ".csv", t, [v], ["CH1_EN_V"])

# screenshot at the timebase that shows the most (first one with edges, else 1ms)
best = next((r for r in results if r["n_rise"] >= 2 and r["n_rise"] <= 200), results[0])
tek.setup_horizontal(s, best["hscale"], reclen=100000)
for mt in ("FREQuency", "PDUty", "HIGH", "LOW"):
    pass
tek.acquire_fresh(s)
png = os.path.join(tek.DATA_DIR, f"D3_{tag}.png")
try:
    n = tek.screenshot(s, png)
    print("screenshot:", png, n, "bytes")
except Exception as e:
    print("screenshot failed:", type(e).__name__, e)
tek.run_continuous(s)
s.close()

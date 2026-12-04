"""PI-Verhalten gegen Strecke mit Totzeit, Verzögerung und Messrauschen (python3 tests/pi_tuning.py)."""
import importlib.util, random, sys
from datetime import time
from pathlib import Path

p = Path(__file__).resolve().parents[1] / "custom_components" / "avocado_control" / "controller.py"
spec = importlib.util.spec_from_file_location("controller", p)
m = importlib.util.module_from_spec(spec); sys.modules["controller"] = m; spec.loader.exec_module(m)


def simulate(kp, ki, delay=1, lag=0.6, dt=5, noise=8.0, seed=1):
    random.seed(seed)
    s = m.Settings(kp=kp, ki=ki)
    c = m.Controller()
    queue = [0.0] * delay  # Totzeit in Zyklen
    flow = 0.0  # tatsächliche Entladeleistung
    load = 400.0
    trace = []
    for k in range(120):
        if k == 20: load = 700.0
        if k == 60: load = 250.0
        grid = load - flow + random.gauss(0, noise)
        d = c.step(s, grid, 60.0, time(12, 0), dt)
        cmd = d.power_w if d.command == m.DISCHARGE else 0.0
        queue.append(cmd)
        flow += (1 - lag) * (queue.pop(0) - flow)
        trace.append((k, load, load - flow, cmd))
    return trace


def metrics(trace):
    out = []
    for start in (20, 60):
        seg = [t for t in trace if t[0] >= start][:30]
        peak = max(abs(t[2] - 20) for t in seg[:12])
        settle = next((i for i in range(len(seg)) if all(abs(x[2] - 20) < 40 for x in seg[i:i + 6])), None)
        tail = [x[2] for x in seg[-10:]]
        out.append((peak, settle, max(tail) - min(tail)))
    return out


print(f"{'kp':>5} {'ki':>5} {'delay':>5} | Lastsprung hoch: Spitze/Zyklen bis ±40 W/Restwelligkeit | runter")
for delay in (0, 1, 2):
    for kp, ki in ((0.0, 0.14), (0.3, 0.08), (0.3, 0.15), (0.5, 0.15), (0.8, 0.3)):
        a, b = metrics(simulate(kp, ki, delay))
        f = lambda t: f"{t[0]:5.0f} W /{str(t[1]):>4} /{t[2]:4.0f} W"
        print(f"{kp:5.2f} {ki:5.2f} {delay:5d} | {f(a)} | {f(b)}")

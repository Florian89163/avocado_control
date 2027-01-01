"""Paritätstest: controller.py (Python) und der JS-Port in simulation/index.html müssen bei gleichen
Eingaben dieselben Entscheidungen (Befehl + Leistung) liefern. Braucht Node.js (sonst übersprungen)."""
import json
import random
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import time
from pathlib import Path

import importlib.util

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("controller", ROOT / "custom_components/avocado_control/controller.py")
ctl = importlib.util.module_from_spec(spec)
sys.modules["controller"] = ctl
spec.loader.exec_module(ctl)

if not shutil.which("node"):
    print("parity_test: Node.js fehlt – übersprungen")
    sys.exit(0)

html = (ROOT / "simulation/index.html").read_text(encoding="utf-8")
script = re.search(r"<script>(.*?)</script>", html, re.S).group(1)
js_ctrl = script[: script.index("function $(id)")]  # reine Logik, ohne DOM
js_ctrl = re.sub(r"window\.addEventListener\('error'.*?\n", "", js_ctrl)

RUNNER = js_ctrl + r"""
var cases=JSON.parse(require('fs').readFileSync(process.argv[2],'utf8')),out=[];
cases.forEach(function(c){
  var s=Object.assign({},c.settings),k=new Controller(),res=[];
  c.steps.forEach(function(st){
    var d=k.step(s,st.grid,st.soc,st.hour,5,st.wb,st.act,st.pv);
    res.push([d.cmd,d.p,k.hoyLimit]);
  });
  out.push(res);
});
console.log(JSON.stringify(out));
"""

rng = random.Random(42)
BOOLS = ["zero_export_on", "grid_charge_on", "winter_on", "winter_grid_charge_on", "soc_reserve_on",
         "max_soc_on", "deadband_on", "rate_limit_on", "idle_release_on", "wallbox_exclude_on",
         "surplus_on", "pv_reserve_on", "wallbox_battery_first_on", "hoymiles_on", "battery_priority_on"]


def make_case():
    s = ctl.Settings()
    for b in BOOLS:
        setattr(s, b, rng.random() < 0.5)
    s.zero_export_on = rng.random() < 0.9
    s.max_soc = rng.choice([80.0, 90.0, 95.0, 100.0])
    s.hoy_base_w = rng.choice([0.0, 120.0, 300.0])
    s.hoy_step_w = rng.choice([20.0, 50.0])
    s.hoy_throttle_soc = rng.choice([60.0, 83.0, 100.0])
    s.target_grid_w = rng.choice([-30.0, 0.0, 20.0])
    s.wallbox_battery_w = rng.choice([0.0, 200.0])
    steps = []
    soc = rng.uniform(5, 100)
    for _ in range(80):
        soc = min(100.0, max(0.0, soc + rng.uniform(-3, 3)))
        steps.append({
            "grid": rng.uniform(-900, 900) if rng.random() < 0.8 else rng.uniform(-100, 100),
            "soc": round(soc, 1),
            "hour": rng.choice([0.0, 2.5, 4.0, 12.0, 23.0]),
            "wb": rng.choice([None, 0.0, 1500.0, 4000.0]),
            "act": rng.choice([None, rng.uniform(-1200, 800)]),
            "pv": rng.choice([None, rng.uniform(0, 1500)]),
        })
    # Dauerhafter Netzbezug bei vollem Akku (Hoymiles-Anhebung): kommt in reinen Zufallswerten nicht vor
    grid = rng.uniform(0, 900)
    steps += [{"grid": grid, "soc": 100.0, "hour": 12.0, "wb": None, "act": 400.0, "pv": 400.0}] * 30
    # Dauerhafte Einspeisung bei nicht vollem Akku (Hoymiles-Drosselung, #20), danach Netzbezug
    for g, n in ((-rng.uniform(100, 900), 30), (rng.uniform(0, 900), 30)):
        steps += [{"grid": g, "soc": 50.0, "hour": 12.0, "wb": None, "act": -50.0, "pv": 1500.0}] * n
    for g, n in ((rng.uniform(100, 900), 70), (-rng.uniform(100, 900), 15)):  # ab SoC wie Akku voll (#22)
        steps += [{"grid": g, "soc": 90.0, "hour": 12.0, "wb": None, "act": 700.0, "pv": 400.0}] * n
    return s, steps


def py_run(s, steps):
    c = ctl.Controller()
    res = []
    for st in steps:
        h = int(st["hour"])
        d = c.step(s, st["grid"], st["soc"], time(h, int((st["hour"] - h) * 60)), 5.0, st["wb"], st["act"], st["pv"])
        res.append([d.command, d.power_w, c.hoy_limit_w])
    return res


def js_settings(s):
    d = s.to_dict()
    for k in ("winter_window_start", "winter_window_end"):
        h, m = d[k].split(":")
        d[k] = int(h) + int(m) / 60
    return d


cases = [make_case() for _ in range(300)]
with tempfile.TemporaryDirectory() as tmp:
    (Path(tmp) / "run.js").write_text(RUNNER, encoding="utf-8")
    (Path(tmp) / "cases.json").write_text(
        json.dumps([{"settings": js_settings(s), "steps": st} for s, st in cases]), encoding="utf-8")
    r = subprocess.run(["node", str(Path(tmp) / "run.js"), str(Path(tmp) / "cases.json")],
                       capture_output=True, text=True)
if r.returncode:
    print(r.stderr)
    sys.exit(1)
js = json.loads(r.stdout)

bad = 0
for i, (s, steps) in enumerate(cases):
    py = py_run(s, steps)
    for n, (a, b) in enumerate(zip(py, js[i])):
        if a[0] != b[0] or abs(a[1] - b[1]) > 0.11 or (a[2] is None) != (b[2] is None) \
                    or (a[2] is not None and abs(a[2] - b[2]) > 0.01):
            bad += 1
            if bad <= 5:
                print(f"Abweichung Fall {i} Schritt {n}: Python {a} / JS {b}")
                print("  Eingabe:", steps[n])
                print("  Schalter:", {k: v for k, v in s.to_dict().items() if v is True})
            break
import os
if os.environ.get("PARITY_STATS"):
    allv = [r[2] for s, st in cases for r in py_run(s, st) if r[2] is not None]
    print("Hoymiles-Werte:", len(allv), "davon Festwert-/Zwischenstufen:", sum(1 for v in allv if v < 1200))
print(f"parity_test: {len(cases)} Fälle, {bad} Abweichungen")
sys.exit(1 if bad else 0)

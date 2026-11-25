"""E54: does a separate router model pay off — or does it reload on every capture?

Runs the full pipeline on a throwaway instance (GUPPI_DATA_DIR) with gemma4:e4b as the standard model and context
32768 (the user's settings), alternating per capture between phi4-mini as router and "router empty = standard
model", in one process so that the GPU warming up hits both alike. Prints wall-clock per capture.

    GUPPI_DATA_DIR=EMPTY_DIR .venv/bin/python curious-agent/tools/router_swap.py
"""
import time
from guppi.bootstrap import init_app
init_app()
from guppi.services import settings, route_rule
settings.set("model_standard", "gemma4:e4b")
from guppi.llm import client as llm_client  # noqa: E402
from guppi.llm.client import default_client  # noqa: E402

# E54 measured at the user's window of then, 32768. The window is no setting any
# more (2026-11-25, fixed 8192); a re-run sets it here so it measures the same.
llm_client.DEFAULT_NUM_CTX = 32768
from guppi.pipeline import Pipeline
p = Pipeline(default_client())
short = ["Paket bei der Post abholen", "Rechnung an Müller schicken", "Morgen um 10 Lisa anrufen",
         "Zahnarzt am 3. Dezember um 8:30", "Präsentation für Freitag vorbereiten", "Brot und Milch kaufen"]
configs = {"phi4 router": "phi4-mini:latest", "same model": ""}
times = {k: [] for k in configs}
p.process("Notiz zum Aufwärmen")
for i, text in enumerate(short * 2):
    for name in (list(configs) if i % 2 == 0 else list(reversed(configs))):  # alternate the order
        settings.set("model_router", configs[name])
        t = time.monotonic(); p.process(text); times[name].append(time.monotonic() - t)
for name, ts in times.items():
    ts.sort(); print(f"{name:<12} median {ts[len(ts)//2]:5.1f}s  min {ts[0]:5.1f}s  max {ts[-1]:5.1f}s  n={len(ts)}")

"""E55: do we need a router at all? (the user's question, 2026-11-24)

Idea: the parse call that runs for every new entry anyway also says whether the input changes existing entries or
asks a question. Then a plainly new capture costs one call instead of two; only commands and questions need a second.

This compares, on the labelled corpus of E53 (curious-agent/tools/route_rule.py: CORPUS + HELD_OUT, 80 sentences),
with the user's standard model for both:

    router  — today's router call: is its three-way decision right?
    unified — parse_items with two more fields (changes_existing, asks_question) and two more sentences of prompt:
              are the flags right, and does a command or a question wrongly become an entry?

    GUPPI_DATA_DIR=EMPTY_DIR .venv/bin/python curious-agent/tools/no_router.py [MODEL] [--app]
"""
import sys
import time
from datetime import datetime

from pydantic import Field, create_model

sys.path.insert(0, "curious-agent/tools")
from route_rule import CORPUS, HELD_OUT  # noqa: E402

# The examples are deliberately NOT from the corpus (a first version had two corpus sentences in it — stopped
# before any result, journal E55).
UNIFIED_RULE = """

Besides the entries, say what else the input does:
- changes_existing: true if it asks to change, complete, delete, move or rename an entry that ALREADY exists
  ("die Steuer ist gemacht", "Friseur auf Dienstag", "Pizza-Bestellung kann raus"). Such a part creates NO entry.
- asks_question: true if it asks about the user's existing entries or schedule ("was liegt Montag an",
  "alles zum Thema Umzug"). Such a part creates NO entry.
An input that only states something new to record has both false — even when it is phrased as an order.
"""


def expected(kind: str) -> tuple[bool, bool, bool]:
    """(creates entries, changes existing, asks a question) for a corpus label."""
    return {
        "new": (True, False, False),
        "command": (False, True, False),
        "question": (False, False, True),
    }[kind]


def main() -> None:
    from guppi.bootstrap import init_app

    init_app()
    from guppi.services import settings, taxonomy

    model = sys.argv[1] if len(sys.argv) > 1 else "gemma4:e4b"
    settings.set("model_standard", model)
    settings.set("model_router", "")
    from guppi.llm import prompts
    from guppi.llm.client import default_client
    from guppi.llm.schemas import RouterResult, parsed_items_schema
    from guppi.pipeline import _category_line, _model, _user_message

    client = default_client()
    base = parsed_items_schema(taxonomy.categories())
    unified = create_model(
        "UnifiedItems", __base__=base,
        changes_existing=(bool, Field(default=False, description="The input changes an existing entry")),
        asks_question=(bool, Field(default=False, description="The input asks about existing entries")),
    )
    system = prompts.load("parse_items") + UNIFIED_RULE
    router_system = prompts.load("router", with_language_rule=False)

    sentences = [(t, k) for t, k in CORPUS + HELD_OUT if k != "mixed"]
    mixed = [t for t, k in CORPUS if k == "mixed"]
    score = {"router": {}, "unified": {}}
    wrong_entries = 0
    seconds = {"router": [], "unified": []}
    client.structured("router", router_system, _user_message("Paket abholen", datetime.now()), RouterResult, _model())
    for text, kind in sentences:
        now = datetime.now()
        start = time.monotonic()
        route = client.structured("router", router_system, _user_message(text, now), RouterResult, _model())
        seconds["router"].append(time.monotonic() - start)
        start = time.monotonic()
        result = client.structured("parse_items", system, _category_line() + _user_message(text, now), unified,
                                   _model())
        seconds["unified"].append(time.monotonic() - start)
        new, change, question = expected(kind)
        r_ok = (route.new_items, route.commands, route.question) == (new, change, question) or (
            kind == "new" and route.new_items and not route.commands and not route.question)
        u_ok = (bool(result.items) == new and result.changes_existing == change and result.asks_question == question)
        if kind != "new" and result.items:
            wrong_entries += 1
        for name, ok in (("router", r_ok), ("unified", u_ok)):
            hits, total = score[name].get(kind, (0, 0))
            score[name][kind] = (hits + ok, total + 1)
        print(f"{kind:<8} router {'ok ' if r_ok else 'NO '} unified {'ok ' if u_ok else 'NO '}"
              f"items {len(result.items)} change {result.changes_existing!s:<5} question {result.asks_question!s:<5}"
              f" | {text[:60]}", flush=True)
    for text in mixed:
        result = client.structured("parse_items", system, _category_line() + _user_message(text, datetime.now()),
                                   unified, _model())
        print(f"mixed    items {len(result.items)} change {result.changes_existing} question {result.asks_question}"
              f" | {text[:60]}")
    print(f"\nmodel {model}")
    for name in score:
        parts = "  ".join(f"{k} {h}/{n}" for k, (h, n) in score[name].items())
        total = sum(h for h, _ in score[name].values())
        print(f"{name:<8} {total}/{len(sentences)}  {parts}  median {sorted(seconds[name])[len(sentences) // 2]:.1f}s")
    print(f"commands/questions that became entries in the unified call: {wrong_entries}")


def app() -> None:
    """--app: the app's own parse call (prompt, schema, repairs) as built in E55 — no router, no tool prompt."""
    from guppi.bootstrap import init_app

    init_app()
    from guppi.services import settings

    model = next((a for a in sys.argv[1:] if not a.startswith("--")), "gemma4:e4b")
    settings.set("model_standard", model)
    from guppi.llm.client import default_client
    from guppi.pipeline import Pipeline

    pipeline = Pipeline(default_client())
    pipeline._parse_items("Paket abholen", datetime.now())
    sentences = [(t, k) for t, k in CORPUS + HELD_OUT if k != "mixed"]
    score, wrong_entries, seconds = {}, 0, []
    for text, kind in sentences:
        start = time.monotonic()
        result = pipeline._parse_items(text, datetime.now())
        seconds.append(time.monotonic() - start)
        new, change, question = expected(kind)
        ok = bool(result.items) == new and result.changes_existing == change and result.asks_question == question
        wrong_entries += kind != "new" and bool(result.items)
        hits, total = score.get(kind, (0, 0))
        score[kind] = (hits + ok, total + 1)
        print(f"{kind:<8} {'ok ' if ok else 'NO '} items {len(result.items)} change {result.changes_existing!s:<5} "
              f"question {result.asks_question!s:<5} | {text[:60]}", flush=True)
    total = sum(h for h, _ in score.values())
    print(f"\napp {model}: {total}/{len(sentences)}  " + "  ".join(f"{k} {h}/{n}" for k, (h, n) in score.items())
          + f"  median {sorted(seconds)[len(seconds) // 2]:.1f}s  commands/questions as entries: {wrong_entries}")


if __name__ == "__main__":
    app() if "--app" in sys.argv else main()

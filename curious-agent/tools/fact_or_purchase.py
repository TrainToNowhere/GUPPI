"""Corpus from E45: is a statement about a product a note, and a purchase still a purchase?

Runs the real capture pipeline with the configured local model on a throwaway data dir:

    .venv/bin/python curious-agent/tools/fact_or_purchase.py /tmp/some-empty-dir [--old-prompt FILE]

Set 1 shaped the rule in parse_items.txt; set 2 was held out. Re-run both after touching that prompt.
Result on 2026-11-23 (qwen3.5:4b): 16/16 on each.
"""
import os
import sys

SET_1 = {
    "fact": ["Meine Jackengröße bei Vaude ist L", "Meine Hosengröße bei Levis ist 32/34",
             "Die Druckerpatrone für den Brother heißt LC-3213", "Meine Ringgröße ist 58",
             "Der Reifendruck vorne beim Auto ist 2,4 bar", "Die Glühbirne im Bad ist E14 mit 40 Watt",
             "Lisas Schuhgröße ist 31", "Das Katzenfutter, das Minka mag, ist Sheba Huhn"],
    "buy": ["Milch und Brot", "Neue Jacke kaufen, Größe L", "Druckerpatrone LC-3213 besorgen",
            "Wir brauchen Glühbirnen E14", "Klopapier ist alle", "Geschenk für Lisa zum Geburtstag",
            "Katzenfutter Sheba Huhn nachkaufen", "Spülmittel"],
}
SET_2 = {
    "fact": ["Mein Lieblingskaffee ist der Espresso von Dallmayr", "Die Batterie im Rauchmelder ist eine 9V-Blockbatterie",
             "Toms Konfektionsgröße ist M", "Das Öl für den Rasenmäher ist SAE 30",
             "Unsere Kaffeemaschine braucht Filter Größe 4", "Der Staubsaugerbeutel für den Miele ist Typ GN",
             "Meine Kontaktlinsen sind -2,25 links und -2,0 rechts", "Das Shampoo, das Anna verträgt, ist von Sebamed"],
    "buy": ["Kaffee Dallmayr", "9V-Batterie für den Rauchmelder holen", "Pulli für Tom in M",
            "Rasenmäheröl SAE 30 besorgen", "Kaffeefilter sind fast leer", "Staubsaugerbeutel Typ GN nachbestellen",
            "Kontaktlinsen bestellen", "Sebamed Shampoo für Anna"],
}


def main() -> None:
    os.environ["GUPPI_DATA_DIR"] = sys.argv[1]
    from guppi.bootstrap import init_app

    init_app()
    from guppi.llm import prompts
    from guppi.llm.client import default_client
    from guppi.pipeline import Pipeline
    from guppi.services import items as items_service

    if "--old-prompt" in sys.argv:
        old = open(sys.argv[sys.argv.index("--old-prompt") + 1], encoding="utf-8").read()
        original = prompts.load
        prompts.load = lambda name, with_language_rule=True: (
            old + (prompts.language_rule() if with_language_rule else "")
            if name == "parse_items" else original(name, with_language_rule)
        )

    pipeline = Pipeline(default_client())
    for label, corpus in (("set 1", SET_1), ("set 2 (held out)", SET_2)):
        good = 0
        for want, sentences in corpus.items():
            for sentence in sentences:
                found = [items_service.get(c["id"]) for c in pipeline.process(sentence).get("created", [])]
                ok = any(i.type.value == "SHOPPING_ITEM" for i in found) == (want == "buy")
                good += ok
                if not ok:
                    print("MISS", want, "|", sentence, "->", [(i.type.value, i.title) for i in found])
        print(f"{label}: {good}/16")


if __name__ == "__main__":
    main()

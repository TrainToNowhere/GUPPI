# Umsetzungsplan — offene Anforderungen

Stand: **umgesetzt**. Der Plan beschreibt, was wo geändert wurde; der Nachweis steht unten am Ende.

Die App ist ein Raster: Seitenleisten, Hauptbereich, Listen und Kacheln stehen in Spalten und Zeilen. Jede Anforderung
wird dort umgesetzt, wo die Daten liegen — die Python-Dienste sind die Quelle der Wahrheit, das Vue-Frontend folgt.

## 1. Prompt-Generierung (Backend-Anfrage aus einer Frage)

* Neu: `mindunload/services/query.py` — eine kleine Abfragesprache
  (`where title contains X and type = NOTE and status = open`), mit Parser und Ausführung gegen die Datenbank.
* `mindunload/pipeline.py`: `process_ask` erzeugt aus der Frage **und** der aufgelösten `AskQuery` eine Anfrage, führt
  sie aus und nimmt die gefundenen Einträge in den Datenblock für die Antwort auf. Die Anfrage steht in der Chat-Antwort
  (mit Kopierknopf).
* Ohne Modell: der Text allein genügt (Typ, Status, Thema) — die Anfrage ist auch ohne LLM ausführbar.

## 2. Tiles Grid einheitlich

* `webui/src/base.css`: ein Raster für alle Kacheln (`--tile-gap`, `--tile-pad`,
  `--tile-radius`), das `.today-card`, `.today-panel`, `.stat`, `.chart`,
  `.settings-block`, `.inference-card` und die Filterleiste gemeinsam benutzen.

## 3. Listeneinträge

* `.linear-row` / `.shopping-row`: mehr Luft oben und unten (`--row-pad-y`).

## 4. Automatische Recherche

* Neu: `ResearchNeed` (Schema) + `prompts/research_need.txt`.
* `mindunload/pipeline.py`: nach dem Erfassen prüft die App an der Chatnachricht, ob eine Recherche nötig sein könnte.
  Wenn ja, wird sie ausgeführt, das Ergebnis als Notiz an den Eintrag gehängt und im Chat gemeldet.
* `mindunload/services/research.py`: `may_need_research()` (billige Heuristik)
  und `attach()`.

## 5. Kacheln ohne Rahmen

* Einstellungen und Anleitung werden ohne Rahmen und ohne Fläche dargestellt (`.settings-block`, `.guide-page .card`).

## 6. Morning-Briefing: fixen und sortieren

* `mindunload/prompts/briefing.txt`: HEUTE nur, was heute wirklich gehört; FOKUS nur, was der Tag wirklich braucht
  (höchstens zwei Zeilen, kein Füllmaterial).
* `mindunload/services/assist.py`: `_today_data()` bekommt einen Fokus-Modus für das Briefing; der Tagesplan behält die
  volle Sicht.
* **GESTERN bleibt unverändert**: alle Einträge des Vortags kommen in das Briefing.

## 7. Übersicht: Auswahl offener Aufgaben, Ideen, Ziele

* Neu: `mindunload/services/selection.py` — eine Auswahl, die sich in regelmäßigen Abständen (15-Minuten-Fenster)
  weiterdreht, mit den Aktionen *Erledigt*, *Später*, *Archivieren*.
* `GET /api/selection` + `POST /api/selection/{id}/{action}`.

## 8. Transkriptionsmodell

* `docs/transcription-model.md`: Prüfung von Surya und PaddleOCR PP-StructureV3 gegen RapidOCR, mit Messwerten, Kosten
  und der Begründung der Entscheidung.
* `mindunload/services/ocr_layout.py`: Struktur aus dem OCR-Ergebnis (Überschriften, Absätze, Tabellen, Bilder) — der
  Teil, den die Kandidaten liefern müssten, ohne die Installation einer GPU-Bibliothek.
* `scripts/benchmark_ocr.py`: der Messstand, mit dem die Entscheidung nachvollziehbar bleibt.

## 9. Suche

* Suchfeld in den Kopf (`PageHeader`), Filter *offen / erledigt / archiviert*,
* Treffer sehen aus wie Listeneinträge.
* Ein Treffer öffnet den Eintrag — mit Text — im Editorfenster.

## 10. Plus-Knopf

* Nur auf der Übersicht. Die Listenansichten legen nichts mehr über den Plus-Knopf an.

## 11. Editor als eigenes Fenster

* **Der Arbeitsbereich** (`webui/src/App.vue`) ist der ganze Bereich zwischen den Seitenleisten. Er kann enthalten:
  die **Liste**, den **Editor** und **entweder Chat oder Suche**.
  * `webui/src/base.css`: `.app-body` hält die beiden Seitenleisten, `.workspace` das Raster der Spalten.
  * Die Klassen des Arbeitsbereichs: `with-list`, `with-editor`, `with-chat`, `with-search`.
  * Chat und Suche schließen einander (sie stehen nie nebeneinander).
* **Mit der Liste steht der Editor**: in den Listenansichten (Aufgaben, Ideen, Ziele, Wiki, Einkäufe) ist die
  Editor-Spalte immer da — ohne gewählten Eintrag wartet sie mit einem Platzhalter. Ohne Liste (Übersicht,
  Einstellungen) öffnet der Editor nur, wenn ein Eintrag offen ist.
* Liste und Editor sind getrennt: der Editor ist eine eigene Spalte (wie Chat und Suche) — **ohne** X-Knopf.
  Escape oder ein zweiter Klick auf den Eintrag schließt ihn.
* Der Editor-Kopf ist ein gleichmäßiges Raster: TYP, PRIORITÄT, FÄLLIG usw. über die ganze Breite, gleiche Breite,
  gleiche Höhe.

## 12. Autostart

* `POST /api/autostart` schreibt (oder entfernt) den Login-Eintrag und meldet den Pfad; in den Einstellungen gibt es
  einen Knopf mit Statuszeile.

## 13. Anleitung

* Neue Abschnitte (Abfrage, Recherche, Auswahl, Suche, Editor, Autostart) und ein Stil, der zur App passt: Überschrift,
  Fließtext, Listen — ohne Rahmen um jeden Absatz.

## Tests

Neu: `tests/test_query.py`, `tests/test_selection.py`, `tests/test_research_auto.py`,
`tests/test_briefing_focus.py`, `tests/test_ocr_layout.py`, `tests/test_autostart_api.py`,
`tests/test_search_api.py`.

## Nachweis

* `python -m pytest` → **668 bestanden, 1 übersprungen** (der übersprungene Test braucht `paddlepaddle` und läuft nur in
  der eigenen Python-3.12-Umgebung).
* `npm run build` in `webui/` → grün; die gebauten Dateien liegen in
  `mindunload/web/vue_dist/`.
* Beispiel-Anfrage (ohne Modell ausführbar):

  ```
  erstelle aus allen offenen aufgaben zu MindUnloadDesktop einen prompt
  ```

  → `where title contains MindUnloadDesktop and type = TASK and status = open`
* Modellentscheidung mit Messwerten: `docs/transcription-model.md`.
* Die Anleitung in der App (Ansicht *Anleitung*) beschreibt die neuen Wege:
  Anfrage hinter der Frage, Recherche von selbst, Auswahl auf der Übersicht, Suche mit Filtern, Editorfenster,
  Autostart.

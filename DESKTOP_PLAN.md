# Work Planner — Desktop-Portierung von AIPlanner (Plan)

Dieses Dokument ist der Arbeitsauftrag für eine KI in einem frischen Repo. Es beschreibt eine Desktop-App (Python), die
die bewährten Konzepte der bestehenden Android-App „AI Planner" übernimmt, zugeschnitten auf den **Arbeitskontext**. Die
Android-App existiert bereits und ist produktiv im Einsatz; alle „Lessons learned" unten stammen aus ihr und sollen
NICHT neu erarbeitet, sondern direkt übernommen werden.

**Zentrale Abweichung von der Android-App: Die KI läuft KOMPLETT LOKAL über Ollama.**
Keine Cloud-API, keine Daten verlassen den Rechner — Voraussetzung für die Nutzung mit Arbeitsinhalten. Alle KI-Features
sind darauf ausgelegt, mit kleinen Modellen (4-14B, quantisiert) zuverlässig zu funktionieren (siehe §4).

## 1. Produktidee

Ein persönlicher KI-Organizer für den Arbeitsalltag: Der Nutzer spricht oder tippt formlos, was ihm durch den Kopf geht
(„Nach dem Standup Jira-Ticket zu X anlegen, Meeting mit Frau Y Donnerstag 14 Uhr, Idee: Deployment-Skript
vereinfachen") — die App strukturiert das per lokalem LLM in Aufgaben, Termine, Ideen, Ziele und Wissensnotizen, legt
Erinnerungen an und verknüpft Zusammengehöriges. Erfassen muss nebenher passieren können; die App übernimmt Organisation
und proaktive Erinnerung.

**Bewusst NICHT enthalten** (im Gegensatz zur Android-App):

- Einkaufslisten und Rezeptideen (im Arbeitskontext irrelevant) — kein ItemType
  `SHOPPING_ITEM`, kein Chat-Modus „Rezepte".
- Web-Recherche als Kernfeature: Die Android-App nutzt dafür Server-Tools der Claude-API, die es lokal nicht gibt.
  Recherche ist nur optionaler Ausbau (§2 Phase 3)
  mit eigener Such-/Fetch-Pipeline — zunächst weglassen.

## 2. Funktionsumfang

### Kern (Phase 1)

- **Erfassen per Text**: Eingabefeld im Chat-Screen; Chat-Verlauf zeigt Eingabe + KI-Bestätigung (welche Einträge
  angelegt/geändert wurden) mit Rückgängig-Aktion.
- **KI-Parsing** (lokal, JSON-Schema erzwungen): freie Eingabe → mehrere Einträge (task/idea/goal/appointment/note) mit
  Titel, Notizen, Kategorie (im Arbeitskontext:
  Projekt/Themenfeld), Tags, Fälligkeit, Priorität, Serienregel.
- **NL-Änderungsbefehle** in derselben Eingabe: umbenennen, erledigen, löschen (= archivieren), Priorität/Fälligkeit
  ändern, Serienregel setzen, verknüpfen.
- **Outbox-Muster**: Eingaben landen sofort in einer Capture-Queue (SQLite) und werden von einem Hintergrund-Worker
  verarbeitet. Erfassen darf NIE an der Inferenz scheitern; Fehlschläge bleiben sichtbar in der Queue und sind manuell
  retry-bar. Das Muster ist bei lokalen Modellen doppelt wichtig: Inferenz kann 30-90 s dauern und darf die UI nie
  blockieren.
- **Listen-Ansichten**: Heute (Dashboard), Aufgaben, Termine (gruppiert in Kacheln pro Woche unter Monatsüberschriften,
  freie Tage sichtbar), Ideen, Ziele, Wiki, Kategorien.
- **Detailansicht** mit manueller Bearbeitung (Fälligkeit per Picker), Verknüpfungsliste.
- **Erinnerungen**: Desktop-Notifications für Termine und fällige Aufgaben.

### Ausbau (Phase 2)

- **Spracheingabe**: Push-to-talk (globaler Hotkey) → lokale Transkription (faster-whisper) → Capture-Queue.
- **Chat-Modi** als Dropdown im Chat-Header, Standard immer „Erfassen":
    - **Fragen**: Abfragen über die eigenen Daten (Tool-Zugriff, s. §5), Tagesplanung.
    - **Rückblick**: Wochen-/Monats-Rückblick als Markdown-Report — im Arbeitskontext ideal für Statusberichte/Standups.
- **Morgen-Briefing** zum Arbeitsbeginn (konfigurierbare Uhrzeit) als Notification:
  heutige Termine, fällige/überfällige Aufgaben, 1-3 Backlog-Empfehlungen.
- **Tagesplan-Generator** auf dem Heute-Dashboard.

### Pflege / Optional (Phase 3)

- **Wochen-Aufräumen**: KI schlägt konservativ Duplikate/Erledigtes/Veraltetes zum Aufräumen vor; Nutzer bestätigt pro
  Vorschlag.
- **Resurfacing**: alte, datumlose, unerledigte Einträge (>21 Tage) gelegentlich hochspülen („noch relevant?" —
  Erledigt/Später/Verwerfen), reine DB-Query ohne KI.
- **JSON-Export/-Import** (vollständig, inkl. Archiv) — auch als Migrationspfad von der Android-App (Shopping-Items beim
  Import überspringen; Entscheidung dokumentieren).
- **Recherche (optional)**: eigene Pipeline aus lokaler Websuche (z.B. `duckduckgo-search`)
    + Seitenextraktion (`trafilatura`) + lokaler Zusammenfassung. Nur angehen, wenn der Rest stabil läuft —
      Qualitätserwartung deutlich unter der Cloud-Variante.
- **Inferenz-Log**: Tabelle mit Modell, Dauer, Token/s, Validierungsfehlern pro Aufruf — statt des Kosten-Dashboards der
  Android-App (lokal kostenlos, aber Qualität/Latenz messen lohnt sich, besonders beim Modellvergleich).

## 3. Zielhardware

Dell Precision 3591: Intel Core Ultra 7 155H (16 Kerne / 22 Threads, Meteor Lake, Arc-iGPU, NPU), 32 GB RAM, Windows.
Kein (bzw. allenfalls kleines) dediziertes GPU-VRAM — **es ist von CPU-Inferenz auszugehen.** Realistische Erwartung mit
Ollama (Q4-Quantisierung):

| Modellgröße                         | RAM-Bedarf | Tempo (CPU, grob) | Einsatz                                 |
|-------------------------------------|------------|-------------------|-----------------------------------------|
| 3-4B (z.B. qwen3:4b, gemma3:4b)     | ~3-4 GB    | ~15-25 tok/s      | schnelle Klassifikation, Fallback       |
| 7-9B (z.B. qwen3:8b, ministral-8b)  | ~5-7 GB    | ~6-12 tok/s       | **Standard-Arbeitsmodell**              |
| 12-14B (z.B. qwen3:14b, gemma3:12b) | ~9-11 GB   | ~3-6 tok/s        | Qualitätsaufgaben (Rückblick, Briefing) |

32 GB RAM reichen locker für ein 14B-Q4-Modell neben App + Browser. Durch das Outbox-Muster ist auch 30-90 s
Verarbeitungszeit pro Erfassung akzeptabel (läuft im Hintergrund, UI zeigt „wird verarbeitet…"). Optional prüfen:
Ollama-Beschleunigung über die Arc-iGPU (Vulkan, experimentell) — nice-to-have, nicht einplanen.

## 4. Modellwahl (Ollama)

Empfehlung als Startaufstellung, per Konstante/Setting austauschbar:

- **Standard (Parsen, Befehle, Fragen, Tagesplan): `qwen3:8b`** — gutes Deutsch, starkes Instruction-Following, natives
  Tool-Calling in Ollama, Apache-2.0-Lizenz (unkritisch für dienstliche Nutzung).
- **Qualität (Rückblick, Briefing, Aufräumen): `qwen3:14b`** — gleiche Familie, spürbar bessere Texte; Tempo ist bei
  diesen seltenen, nicht-interaktiven Aufgaben egal.
- **Kandidaten zum Benchmarken**: `gemma3:12b` (sehr gutes Deutsch, aber kein natives Tool-Calling in Ollama — nur für
  Freitext-Aufgaben), `ministral-8b` (Achtung:
  Research-Lizenz, für dienstliche Nutzung Lizenz prüfen!), `llama3.1:8b`
  (Llama-Community-Lizenz).
- **Wichtig**: Milestone M2 enthält einen kleinen **Benchmark-Schritt** — dieselben 10-15 realistischen Testeingaben
  (Deutsch, gemischt: Einträge + Befehle) gegen 2-3 Modelle laufen lassen und die Parse-Qualität vergleichen, bevor man
  sich festlegt. Die Modellfrage ist empirisch, nicht dogmatisch.

Antwort auf die Grundfrage „reichen kleine Modelle?": **Ja für die Kernaufgaben** — strukturiertes Extrahieren mit
erzwungenem JSON-Schema (Ollama `format`-Parameter mit JSON-Schema, constrained decoding) funktioniert mit 8B-Modellen
zuverlässig, gerade WEIL das Schema die Ausgabe erzwingt. **Einschränkungen einplanen bei**: mehrstufigen Tool-Ketten
(kleine Modelle brechen früher ab oder rufen Tools falsch auf), langen Kontexten und Recherchesynthese. Die Architektur
in §5 ist genau darauf zugeschnitten.

## 5. Architektur (auf kleine Modelle zugeschnitten)

```
capture (UI/Hotkey/Voice) → captures-Tabelle (Outbox, Status PENDING)
        → Worker (asyncio): Ollama-Aufruf je nach ChatMode
            CAPTURE → format=JSON-Schema (items/links/commands) → validieren → DB anwenden
            ASK/REVIEW → Freitext-Antwort → chat_messages
        → chat_messages (Bestätigung/Antwort) → UI-Refresh
```

Grundprinzipien gegenüber der Android-App VERSCHÄRFT, weil kleine Modelle weniger verzeihen:

- **Ein Aufruf, eine Aufgabe.** Der Parse-Aufruf wird zweistufig: (1) billiger Router-Aufruf klassifiziert die Eingabe
  (nur neue Einträge / enthält Befehle / Frage), (2) der eigentliche Aufruf macht nur noch seine eine Sache mit einem
  möglichst KLEINEN Schema. Keine Mammut-Prompts wie in der Android-App — kürzere Prompts sind bei 8B-Modellen messbar
  zuverlässiger.
- **Constrained Decoding immer**: Ollama `format` mit JSON-Schema (aus pydantic-Modellen generiert) für alles
  Strukturierte. Danach pydantic-Validierung + EIN Reparatur-Retry (Fehlermeldung zurück ans Modell), dann FAILED mit
  sichtbarem Fehler.
- **Tool-Zugriff vereinfacht**: Statt freier Tool-Schleife (klappt mit 8B unzuverlässig)
  ein **hybrider Ansatz**: Die App löst Befehls-Ziele bevorzugt selbst auf — Stufe 1:
  deterministische Suche (Volltext über Titel/Notizen/Tags mit den vom Modell extrahierten Suchbegriffen), Stufe 2: bei
  mehreren Kandidaten entscheidet ein kleiner Auswahl-Aufruf (Schema: `{"selected_id": ...}` mit Kandidatenliste im
  Prompt). Für den Fragen-Modus dasselbe Muster: Das Modell liefert `{"period": {...}, "keywords": [...]}`, die App holt
  die Daten (`list_agenda`-Logik, Suche) und ein zweiter Aufruf formuliert die Antwort aus den beigelegten Daten. Native
  Ollama-Tool-Calls (qwen3 kann das) nur als Experiment hinter einem Feature-Flag.
- **Temperatur 0** für alles Strukturierte; `num_ctx` bewusst setzen (8k reicht meist, spart RAM/Zeit).
- **Provider-Abstraktion**: dünne `LlmClient`-Schnittstelle (generate/structured), Implementierung `OllamaClient` (via
  `ollama`-Python-Paket). Damit bleibt ein späterer Cloud-Provider möglich, ohne dass die App davon weiß.
- **Prompts als Dateien**: alle System-/Instruktionsprompts als einzelne englische Textdateien unter `prompts/`. Zur
  Laufzeit wird eine Sprachregel angehängt, die aus der System-Locale generiert wird („All user-facing text MUST be
  written in German …"). Datenlabels in User-Messages englisch. Bei kleinen Modellen zusätzlich: 2-3 Few-Shot-Beispiele
  direkt im Parse-Prompt (Eingabe → JSON) wirken stark.
- **Archivieren statt Löschen**: `archived_at`-Spalte; alle aktiven Queries filtern darauf. Echtes Löschen nur beim
  Rückgängig einer Erfassung.
- **Auto-Speichern mit Rückgängig** statt Bestätigungsdialogen.
- **Ausblendregel**: erledigte Einträge und vergangene Termine verschwinden 24 h nach doneAt/dueAt aus den aktiven
  Listen (Rückblick/Export sehen weiterhin alles).
- **Datumsauflösung deterministisch unterstützen**: Der Prompt bekommt aktuelles Datum + Wochentag; zusätzlich validiert
  die App aufgelöste Daten (z.B. „Termin liegt 3 Jahre in der Vergangenheit" → Reparatur-Retry). Wochentage in allen
  Daten, die dem Modell gegeben werden, immer mitliefern (`2026-08-10 (Mon)`), nie vom Modell errechnen lassen.

## 6. Technik-Stack

| Baustein      | Empfehlung                                 | Begründung / Alternative                                                                                                                                               |
|---------------|--------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Sprache       | Python 3.12+                               | Vorgabe                                                                                                                                                                |
| UI            | **Flet**                                   | Schnelle Entwicklung, moderne Optik. Alternative: PySide6 (nativer, mehr Boilerplate)                                                                                  |
| DB            | SQLite via **SQLAlchemy** + Alembic        | Ein-Datei-DB; Migrationen von Anfang an                                                                                                                                |
| LLM           | **Ollama** + `ollama`-Python-Paket         | Lokal, JSON-Schema-Ausgabe (`format`), einfaches Modellmanagement. App prüft beim Start, ob Ollama läuft und die Modelle gepullt sind (sonst klare Anleitung anzeigen) |
| Schemas       | **pydantic**                               | JSON-Schemas daraus generieren; Validierung inklusive                                                                                                                  |
| Spracheingabe | **faster-whisper** (lokal) + sounddevice   | Offline, kein Cloud-Audio; Modell `small` reicht für Diktat; Hotkey via `pynput`                                                                                       |
| Notifications | **desktop-notifier** (oder plyer/winotify) | Windows-tauglich                                                                                                                                                       |
| Scheduling    | **APScheduler**                            | Briefing, Erinnerungen, wöchentliches Aufräumen                                                                                                                        |
| Hintergrund   | asyncio-Task-Queue im Prozess              | Outbox in SQLite macht Neustarts unkritisch                                                                                                                            |

## 7. Datenmodell (SQLite)

- `items`: id, type (TASK/IDEA/GOAL/APPOINTMENT/NOTE), title, notes, category, tags (Liste), due_at, priority,
  recurrence (z.B. `weekly:2`, `monthly_weekday`), done, done_at, archived_at, snoozed_until, source_capture_id,
  created_at
- `item_links`: a_id, b_id, relation (RELATED/SAME_TOPIC/DEPENDS_ON/PART_OF)
- `captures` (Outbox): id, raw_text, mode (CAPTURE/ASK/REVIEW), status (PENDING/PROCESSING/DONE/FAILED), error_message,
  created_at
- `chat_messages`: capture_id, summary_json (items/links/commands/answer), created_at
- `inference_log`: feature, model, duration_ms, prompt_tokens, output_tokens, validation_retries, created_at
- `settings`: Key-Value (Briefing-Zeit, Modellnamen, Fenstergrößen …)

Serientermine: Regel liegt auf dem EINEN Eintrag, `due_at` ist immer das nächste Vorkommen. Ein „Roller" (bei
App-Start + täglich) schließt vergangene Vorkommen ab (done + done_at, Regel entfernen) und klont genau einen
Folgeeintrag mit Erinnerung.

## 8. Lessons learned aus der Android-App (unbedingt übernehmen)

1. **Outbox-Retries**: Ein permanent fehlschlagender Auftrag darf die Queue nicht blockieren; Worker-Abbrüche müssen
   Captures auf PENDING zurücksetzen; nicht behebbare Fehler (Schema kaputt, Modell fehlt) nicht endlos retrien.
2. **Zeitraumsfragen**: Fragen wie „was steht im August an?" brauchen echten Datenzugriff über den Zeitraum
   (list_agenda-Logik) — ein Modell mit nur „nächste 14 Tage" im Kontext behauptet sonst überzeugt „nichts geplant".
3. **Wochentage immer mitliefern** (`2026-08-10 (Mon)`) — selbst Cloud-Modelle errechnen Wochentage aus ISO-Daten
   falsch; kleine Modelle erst recht.
4. **Serien-Erfassung**: dueAt = nächstes ZUKÜNFTIGES Vorkommen, im Prompt klarstellen; ein Eintrag pro Serie, nicht pro
   Vorkommen.
5. **Befehle nur bei sicherem Treffer**: lieber „n Befehle nicht zuordenbar" melden als raten; jede Änderung braucht
   einen Bestätigungssatz (reason) für den Chat; No-Op ehrlich anzeigen („nichts angewandt") und Rückgängig dann
   ausblenden.
6. **Aufräumen konservativ prompten** — „leere Liste ist eine gute Antwort"; bei Duplikaten nur die redundanten IDs, nie
   den zu behaltenden Eintrag.
7. **Freitext-Ausgaben für Notifications**: explizit „reiner Fließtext, kein Markdown, keine Überschrift" verlangen —
   sonst landet rohes `#` in der Notification.
8. **Prompts englisch + Laufzeit-Sprachregel** hat sich bewährt (Android-App macht es inzwischen genauso); deutsche
   Antworten klappen damit zuverlässig — mit kleinen Modellen die Deutsch-Qualität aber ausdrücklich mittesten
   (Benchmark in M2).
9. **Qualität/Latenz von Anfang an loggen** (inference_log) — Modellentscheidungen messbar machen statt raten.
10. **UI-Kleinigkeiten, die sich bewährt haben**: Auto-Scroll des Chats auch bei eintreffender Antwort; Zeitstempel
    einheitlich unten rechts in Kacheln/Bubbles; Modus-Dropdown springt nach jedem Senden auf „Erfassen" zurück.

## 9. Meilensteine

1. **M1 — Gerüst**: Projektstruktur, DB + Migrationen, Settings, Fenster mit Navigation, items-CRUD von Hand (ohne KI).
   Ollama-Startup-Check.
2. **M2 — KI-Erfassen + Modell-Benchmark**: Outbox + Worker, `LlmClient`/`OllamaClient`, zweistufige Parse-Pipeline mit
   pydantic-Schemas + Reparatur-Retry, Chat-Screen mit Verlauf/Bestätigungen/Rückgängig, NL-Befehle mit hybrider
   Zielauflösung. **Benchmark**: 10-15 realistische deutsche Testeingaben gegen 2-3 Modelle (qwen3:8b, qwen3:14b,
   gemma3:12b), Ergebnis dokumentieren, Standardmodell festlegen.
3. **M3 — Ansichten**: Heute-Dashboard, Termine-Wochenkacheln, Listen, Detail + Links, Erinnerungen.
4. **M4 — Chat-Modi + Briefing**: Fragen (Zeitraum-/Stichwort-Auflösung wie §5), Rückblick, Briefing, Tagesplan,
   Spracheingabe.
5. **M5 — Pflege**: Aufräumen, Resurfacing, Export/Import (inkl. Android-JSON), Inferenz-Dashboard. Optional: lokale
   Recherche-Pipeline.

Jeder Meilenstein endet mit einem manuell testbaren Zustand; ab M2 mit echten, kleinen Testeingaben gegen das laufende
Ollama verifizieren (nicht nur Unit-Tests).

## 10. Konventionen

- Code, Kommentare, Commit-Messages: **Englisch**. UI-Texte über eine simple i18n-Schicht (Deutsch + Englisch), keine
  Literale im Code.
- Prompts: **Englisch**, als Dateien, mit Laufzeit-Sprachregel (§5).
- Keine Secrets im Repo (hier ohnehin kaum welche — alles lokal); `.gitignore` von Anfang an, DB-Datei nie committen.
- Kleine, thematische Commits; nach jedem Meilenstein ein Tag.

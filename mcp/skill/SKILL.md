---
name: guppi
description: GUPPI (lokaler Arbeitsorganisator) abfragen und beschreiben – Aufgaben, Ideen, Ziele, Termine, Einkäufe und Wiki-Notizen suchen, auflisten, anlegen, ändern, erledigen, archivieren. Nutzen bei Erwähnung von GUPPI, „meine Aufgaben“, „Termine“, „was steht heute an“, „notier/merk dir“, „Einkaufsliste“ oder Wiki-Notizen.
---

# GUPPI

Läuft über den MCP-Server `guppi`, der die lokale GUPPI-App (http://127.0.0.1:8765) anspricht. Die App muss laufen;
meldet ein Tool „nicht erreichbar“, den Nutzer bitten, GUPPI zu starten (`make run` im GUPPI-Ordner). **Löschen ist
nicht möglich** – nur archivieren (`guppi_archive`, rückgängig mit `guppi_restore`).

## Tools

| Zweck                     | Tool                                                  |
|---------------------------|-------------------------------------------------------|
| Volltextsuche über alles  | `guppi_search(query, status=open/done/archived)`      |
| Liste eines Typs          | `guppi_list(type, filter=open/today/done/all, query)` |
| Eintrag vollständig lesen | `guppi_get(item_id)`                                  |
| Heute                     | `guppi_today`                                         |
| Woran arbeite ich gerade? | `guppi_focus`                                         |
| Alles einer Kategorie     | `guppi_category(category, filter)`                    |
| Was wartet auf X?         | `guppi_recall(text)` – Erinnerungen mit Anlass        |
| Termine im Zeitraum       | `guppi_appointments(start, end)`                      |
| Kategorien                | `guppi_categories`, `guppi_add_category`              |
| Anlegen / ändern          | `guppi_create`, `guppi_update`                        |
| Erledigen / archivieren   | `guppi_set_done`, `guppi_archive`, `guppi_restore`    |
| Freitext an GUPPI         | `guppi_capture(text, wait=false)`                     |

## Regeln

1. **Schreibaktionen** („[SCHREIBT]“): kurz sagen, was angelegt/geändert wird – außer der Nutzer hat es ausdrücklich
   verlangt.
2. **Typen:** TASK (Aufgabe), IDEA, GOAL, APPOINTMENT (Termin), SHOPPING_ITEM (Einkauf), NOTE (Wiki).
3. **Kategorien:** Für Aufgaben, Ideen, Ziele und Wiki nur Namen aus `guppi_categories`. Passt keine, ohne Kategorie
   anlegen oder nachfragen – neue Kategorien nur auf Wunsch (`guppi_add_category`). Bei Einkäufen ist die Kategorie der
   Listenname (frei).
4. **Daten:** ISO in lokaler Zeit, `2026-11-20` (ganztägig/ohne Uhrzeit) oder `2026-11-20T14:30`. Relative Angaben
   („Freitag“) selbst ausrechnen. Termine brauchen `due_at`, optional `end_at` (nach `due_at`) und `recurrence` als
   RRULE.
5. **Ändern:** `guppi_update` ändert nur übergebene Felder; `""` entfernt einen Wert. `notes` und `tags` ersetzen den
   alten Inhalt – vorher `guppi_get` lesen und zusammenführen.
6. **IDs:** Einträge werden als `#123` angezeigt; Tools erwarten nur die Zahl.
7. `guppi_create` für klar umrissene Einträge; `guppi_capture` nur, wenn der Nutzer Freitext „an GUPPI geben“ will – das
   Ergebnis erscheint dann asynchron im Chat der App; mit `wait=true` nennt das Tool es selbst (bis 3 Minuten).

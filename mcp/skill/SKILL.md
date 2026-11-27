---
name: guppi
description: Query and write GUPPI (local work organizer) – search, list, create, change, complete and archive tasks, ideas, goals, appointments, shopping items and wiki notes. Use when GUPPI is mentioned, or "meine Aufgaben", "Termine", "was steht heute an", "notier/merk dir", "Einkaufsliste" or wiki notes.
---

# GUPPI

Runs through the MCP server `guppi`, which talks to the local GUPPI app (http://127.0.0.1:8765). The app must be
running; if a tool reports "not reachable", ask the user to start GUPPI (`make run` in the GUPPI folder). **Deleting
is not possible** – only archiving (`guppi_archive`, undone with `guppi_restore`).

## Tools

| Purpose                       | Tool                                                  |
|-------------------------------|-------------------------------------------------------|
| Full-text search over all     | `guppi_search(query, status=open/done/archived)`      |
| List of one type              | `guppi_list(type, filter=open/today/done/all, query)` |
| Read one entry in full        | `guppi_get(item_id)`                                  |
| Today                         | `guppi_today`                                         |
| What am I working on?         | `guppi_focus`                                         |
| Everything of one category    | `guppi_category(category, filter)`                    |
| What is waiting for X?        | `guppi_recall(text)` – reminders tied to a cue        |
| Appointments in a time span   | `guppi_appointments(start, end)`                      |
| Categories                    | `guppi_categories`, `guppi_add_category`              |
| Create / change               | `guppi_create`, `guppi_update`                        |
| Complete / archive            | `guppi_set_done`, `guppi_archive`, `guppi_restore`    |
| Free text to GUPPI            | `guppi_capture(text, wait=false)`                     |

## Rules

1. **Write actions** ("[WRITE]"): say briefly what will be created/changed – unless the user asked for it explicitly.
2. **Types:** TASK, IDEA, GOAL, APPOINTMENT, SHOPPING_ITEM, NOTE (wiki).
3. **Categories:** for tasks, ideas, goals and wiki only names from `guppi_categories`. If none fits, create without a
   category or ask – new categories only on request (`guppi_add_category`). For shopping items the category is the
   list name (free).
4. **Dates:** ISO in local time, `2026-11-20` (all day / no time) or `2026-11-20T14:30`. Resolve relative wordings
   ("Freitag") yourself. Appointments need `due_at`, optionally `end_at` (after `due_at`) and `recurrence`:
   `daily:N`, `weekly:N`, `monthly_date`, `monthly_weekday`, `yearly` (N = interval; the due date sets the weekday or
   day). A plain RRULE (`FREQ=…;INTERVAL=…`, monthly `BYDAY=2TU`) is translated; several weekdays, COUNT or UNTIL
   are refused with the reason — make one entry per weekday instead.
5. **Changing:** `guppi_update` changes only the fields passed; `""` removes a value. `notes` and `tags` replace the
   old content – read `guppi_get` first and merge.
6. **IDs:** entries are shown as `#123`; tools expect the number only.
7. `guppi_create` for clearly defined entries; `guppi_capture` only when the user wants to hand free text "to GUPPI" –
   the result then appears asynchronously in the app's chat; with `wait=true` the tool names it itself (up to 3
   minutes), or why not: the failure reason, a model server it waits for, or the captures ahead of it. A capture that
   waits for its model server is not lost – do not send it again.

# State — fixed categories (2026-11-10)

Plan: `.claude/plans/2026-11-10-fixed-categories.md` (Hybrid). Spec:
`.claude/specs/2026-11-10-fixed-categories-design.md`.

Done (make test: 718 passed, make build-webui ok): Tasks 0–9.

- Backend: taxonomy.categories/resolve_category/add_category/CATEGORISED_TYPES; schemas.parsed_items_schema /
  meeting_meta_schema; summary["uncategorised"]; meeting: appointment name → first tag (`_appointment_name`); GET/POST
  /api/categories, `_category()` validation in app.py (items + meeting draft); alembic 0012.
- Frontend: store.collapsed + isCollapsed/toggleCollapsed/expandGroups, loadCategories/addCategory; ItemsView groups;
  neutral CSS classes category-groups/group-list/group-head/group-items; ItemDetail dropdown + "Neue Kategorie …";
  ChatTurn last sentence (also for meeting pages without category).
- Docs: guide texts en/de, README.

Deviations: conftest FakeLlmClient accepts subclass schema; meeting-draft category UI no longer exists (skipped); chat
sentence also covers meeting pages.

Running: Task 10 benchmark (Sonnet subagent, only scripts/benchmark_parse.py).

Open for the user: migration leaves sync_hash untouched → next mail sync sends update mails for all migrated items to
Android; migration runs automatically at app start. Duplicated jump code in SearchView/OverviewView (refactoring ticket
suggestion).

Next after Task 10: whole-branch review (requesting-code-review), then finishing-a-development-branch.

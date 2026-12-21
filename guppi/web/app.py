"""FastAPI application behind the Vue desktop frontend.

The API is a thin transport in front of the services: it reads and writes the
same SQLite file and never duplicates business rules that belong there.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import subprocess
import sys
import uuid
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from guppi import i18n, paths
from guppi.db.models import CaptureMode, ItemType, PlanKind, Priority
from guppi.i18n import get_language, t
from guppi.llm import colibri, openrouter
from guppi.llm.client import LlmClient, default_client
from guppi.services import agenda, atlassian_sync, autostart,capture as capture_service, focus as focus_service, ics_sync
from guppi.services import holidays as holidays_service, school_holidays
from guppi.services import items as items_service
from guppi.services import mail_sync, meeting as meeting_service, plan_draft, planner, recurrence, shopping
from guppi.services import selection, settings as settings_service, stats as stats_service, stats_period
from guppi.services import cues as cues_service
from guppi.services import stream, tag_variants, tasklist, taxonomy, topics as topics_service, transfer, voice
from guppi.web import serializers, settings_schema
from guppi.web.faq import build_faq
from guppi.web.guard import LocalOnlyMiddleware
from guppi.web.runtime import Runtime

# The shell destinations, with an icon name the browser maps to an inline SVG
# and whether the left rail shows a button for it. The five lists carry no
# rail button: "nav.entries" opens the one used last and the page header
# switches between them. The groups are translated server-side.
NAV = (
    ("nav.today", "nav.group.plan", "overview", True),
    ("nav.calendar", "nav.group.plan", "calendar", True),
    ("nav.entries", "nav.group.plan", "entries", True),
    ("nav.planner", "nav.group.plan", "planner", True),
    ("nav.statistics", "nav.group.system", "stats", True),
    ("nav.settings", "nav.group.system", "settings", True),
    ("nav.tasks", "nav.group.plan", "tasks", False),
    ("nav.shopping", "nav.group.plan", "shopping", False),
    ("nav.ideas", "nav.group.think", "ideas", False),
    ("nav.goals", "nav.group.think", "goals", False),
    ("nav.wiki", "nav.group.think", "wiki", False),
)
COUNTED = {
    "nav.tasks": ItemType.TASK,
    "nav.shopping": ItemType.SHOPPING_ITEM,
    "nav.ideas": ItemType.IDEA,
    "nav.goals": ItemType.GOAL,
    "nav.wiki": ItemType.NOTE,
}


class MeetingStopIn(BaseModel):
    # An hour of screen notes is a few hundred kB at most; a ceiling keeps a
    # stray local caller from appending megabytes to a transcript.
    screen_text: str = Field("", max_length=200_000)


# Who may use this machine's microphone through the app. Defence in depth only:
# the real boundary is the 127.0.0.1 bind plus LocalOnlyMiddleware (Host and
# Origin) — an ssh tunnel or a local proxy also arrives from 127.0.0.1.
LOCAL_CLIENTS = frozenset({"127.0.0.1", "::1"})

# The longest range GET /api/holidays answers (journal E119): a year and a bit.
MAX_HOLIDAY_RANGE_DAYS = 400


def _meeting_recorder() -> voice.VoiceCapture:
    """The native meeting recorder: microphone and system sound as two tracks,
    which is what lets the transcript tell "Ich" from "Andere". The browser
    takes the meeting's pictures, so this one only listens."""
    return voice.VoiceCapture(
        mode=CaptureMode.MEETING,
        keep_audio=True,
        system_audio=True,
        screen_watch=False,
        on_error=lambda message: logging.getLogger(__name__).info("meeting recorder: %s", message),
    )


def _local(request: Request) -> bool:
    return request.client is not None and request.client.host in LOCAL_CLIENTS


class ChatIn(BaseModel):
    text: str
    mode: str = CaptureMode.CAPTURE.value
    context: list[int] = []


class ItemIn(BaseModel):
    type: str
    title: str
    notes: str | None = None
    category: str | None = None
    tags: list[str] = []
    due_at: str | None = None
    end_at: str | None = None
    priority: str | None = None
    recurrence: str | None = None


class TopicIn(BaseModel):
    tag: str


class IdsIn(BaseModel):
    ids: list[int]


class TagsIn(BaseModel):
    tags: list[str]


class TopicAnswerIn(BaseModel):
    tag: str
    action: str


class AnswerStateIn(BaseModel):
    """What one of the reminders' answers changed — its undo writes this back."""

    model_config = {"extra": "forbid"}

    done: bool
    done_at: datetime | None = None
    archived_at: datetime | None = None
    snoozed_until: datetime | None = None
    updated_at: datetime


class AliasIn(BaseModel):
    variant: str
    target: str


class TagMerge(BaseModel):
    target: str
    variants: list[str]


class ItemPatch(BaseModel):
    type: str | None = None
    title: str | None = None
    notes: str | None = None
    category: str | None = None
    tags: list[str] | None = None
    due_at: str | None = None
    end_at: str | None = None
    priority: str | None = None
    recurrence: str | None = None
    done: bool | None = None
    all_day: bool | None = None
    start_at: str | None = None
    parent_id: int | None = None
    is_milestone: bool | None = None
    plan_kind: str | None = None


class PlanIn(BaseModel):
    title: str = Field(max_length=500)
    # Left out by the page (task 1840): the period decides.
    plan_kind: str | None = None
    start_at: str
    due_at: str
    category: str | None = None


class FrequentHiddenIn(BaseModel):
    core: str = Field(min_length=1, max_length=500)
    hidden: bool = True


class PlanAttachIn(BaseModel):
    item_id: int


class PlanAttachListIn(BaseModel):
    title: str = Field(max_length=500)


class PlanDraftIn(BaseModel):
    """#1639: what the user wants from the draft, a change to the last one, and the cloud as an exception."""

    wish: str = Field(default="", max_length=2000)
    revise: str = Field(default="", max_length=2000)
    cloud: bool = False


class OccurrencePatch(ItemPatch):
    occurrence_at: str


class OccurrenceIn(BaseModel):
    occurrence_at: str


class DoneIn(BaseModel):
    done: bool


class SettingIn(BaseModel):
    key: str
    value: str = ""
    # Only a stored secret can be removed this way; an empty value keeps it.
    clear: bool = False


class CategoryIn(BaseModel):
    name: str
    # Which list: "entry" (tasks, ideas, goals, notes) or "appointment".
    kind: str = "entry"


class DraftIn(BaseModel):
    title: str | None = None
    text: str | None = None
    category: str | None = None
    tags: list[str] | str | None = None


class CloudTestIn(BaseModel):
    key: str | None = None
    model: str | None = None


class ClipboardTextIn(BaseModel):
    text: str = ""


class OpenFolderIn(BaseModel):
    path: str = ""


class PickFolderIn(BaseModel):
    title: str = ""


class AutostartIn(BaseModel):
    enabled: bool = True


def _open_folder(path: str) -> bool:
    """Show a folder in the file manager of the system.

    The backup folder of the settings is a path on this machine — a click on
    it should open the file manager there. Only existing folders are opened,
    and the path is handed to the system as an argument, never as a command.
    """
    target = Path(str(path or "").strip()).expanduser()
    if not target.is_dir():
        raise HTTPException(400, "folder does not exist")
    if sys.platform == "win32":
        os.startfile(str(target))  # type: ignore[attr-defined]  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(target)])
    else:
        subprocess.Popen(["xdg-open", str(target)])
    return True


def _pick_folder(title: str) -> str:
    """Let the user pick a folder with the dialog of the system.

    The dialog of the desktop is the file manager the user already knows.
    The chosen folder comes back as a path; an empty answer means the user
    cancelled.
    """
    heading = str(title or "")[:120].replace('"', "'")
    if sys.platform == "win32":
        script = (
            "Add-Type -AssemblyName System.Windows.Forms;"
            "$d = New-Object System.Windows.Forms.FolderBrowserDialog;"
            f"$d.Description = '{heading}';"
            "if ($d.ShowDialog() -eq 'OK') { $d.SelectedPath }"
        )
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", script],
            capture_output=True, text=True, timeout=600,
        )
        return result.stdout.strip()
    if sys.platform == "darwin":
        script = f'POSIX path of (choose folder with prompt "{heading}")'
        result = subprocess.run(
            ["osascript", "-e", script], capture_output=True, text=True, timeout=600,
        )
        return result.stdout.strip()
    for command in (
        ["zenity", "--file-selection", "--directory", f"--title={heading}"],
        ["kdialog", "--getexistingdirectory", ".", heading],
    ):
        if shutil.which(command[0]) is None:
            continue
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=600)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode == 0:
            return result.stdout.strip()
    raise HTTPException(501, "this system has no folder dialog")


def _item_type(value: str) -> ItemType:
    try:
        return ItemType(str(value).upper())
    except ValueError as error:
        raise HTTPException(400, f"unknown item type: {value}") from error


def _category(item_type: ItemType, value: str | None, current: str | None = None) -> str | None:
    """The category a saved entry gets, or 422.

    Tasks, ideas, goals and notes are filed under the category list or under
    none, appointments under their own list — a new category is added through
    /api/categories first, so a typo cannot start a group of its own. A
    category the entry already had stays when the field was not changed (an
    Android import may bring one that is not on the list; "Kalender" marks
    its calendar mirrors). A shopping list name is free text — but no type
    stores control characters (the editor's marker for "new category" is one).
    """
    if taxonomy.has_control_characters(value):
        raise HTTPException(422, "a category name has no control characters")
    kind = taxonomy.kind_of(item_type.value)
    if kind is None:
        return value
    if value is None or not value.strip():
        return None
    if current is not None and value == current:
        return value
    resolved = taxonomy.resolve_category(value, kind)
    if resolved is None:
        raise HTTPException(422, f"not on the category list: {value}")
    return resolved


def _list_kind(kind: str) -> str:
    """Which category list a request means; the general one by default."""
    if kind not in (taxonomy.ENTRY, taxonomy.APPOINTMENT):
        raise HTTPException(422, f"no category list of kind {kind}")
    return kind


def _priority(value: str | None) -> Priority | None:
    if value in (None, "", "NONE"):
        return None
    try:
        return Priority(str(value).upper())
    except ValueError as error:
        raise HTTPException(400, f"unknown priority: {value}") from error


def _moment(value: str | None) -> datetime | None:
    if value in (None, ""):
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError as error:
        raise HTTPException(400, f"invalid date: {value}") from error


def _plan_kind(value: str) -> PlanKind:
    try:
        return PlanKind(value)
    except ValueError as error:
        raise HTTPException(400, f"unknown plan kind: {value}") from error


def _validate_interval(due_at: datetime | None, end_at: datetime | None) -> None:
    if due_at is not None and end_at is not None and end_at <= due_at:
        raise HTTPException(400, "end must be after start")


def _mode(value: str) -> CaptureMode:
    try:
        return CaptureMode(str(value).upper())
    except ValueError as error:
        raise HTTPException(400, f"unknown mode: {value}") from error


def _filter(items: list, key: str) -> list:
    if key == "open":
        return [item for item in items if not item.done]
    if key == "done":
        return [item for item in items if item.done]
    if key == "today":
        today = date.today()
        return [item for item in items if not item.done and item.due_at and item.due_at.date() <= today]
    return items


def _sorted(items: list) -> list:
    done = [item for item in items if item.done]
    done.sort(key=lambda item: item.done_at or item.updated_at, reverse=True)
    return [item for item in items if not item.done] + done


def _counts() -> dict[str, int]:
    """The sidebar is a to-do count, not an archive count.

    list_active keeps a ticked-off entry for 24 h on purpose (the list views
    show it under Erledigt). A badge that does not go down when a task is
    ticked off reads as a wrong number, so only open entries are counted here.
    """
    return {
        key: sum(1 for item in items_service.list_active(kind) if not item.done)
        for key, kind in COUNTED.items()
    }


def _model_label() -> str:
    # No model is chosen in the settings any more (a colibri server holds one):
    # the label names the one the server has loaded.
    model = settings_service.get("model_standard") or colibri.served_model()
    return t("shell.model.local", model=model) if model else t("shell.model.none")


def _today_entries(query: str = "") -> tuple[list, list]:
    """What came in today and what was finished today, for the overview."""
    day = agenda.today_entries()
    created, done = day["created"], day["done"]
    if query:
        created = [item for item in created if items_service.matches(item, query)]
        done = [item for item in done if items_service.matches(item, query)]
    return created, done


def _chat_turn(capture, message) -> dict:
    return {"capture": serializers.capture(capture), "message": serializers.message(message)}


def _with_current_titles(turns: list[dict]) -> None:
    """Give each created-entry bubble the name its entry has now.

    The stored answer keeps the title the model gave (`title`) — it is what was
    understood, and the user's renames are measured against it. A bubble stands
    for the entry itself, so it shows `title_now` when the user renamed it since.
    """
    def created(turn: dict) -> list:
        summary = (turn.get("message") or {}).get("summary") or {}
        return [entry for entry in summary.get("created") or [] if isinstance(entry, dict)]

    now = items_service.titles({entry["id"] for turn in turns for entry in created(turn) if "id" in entry})
    for turn in turns:
        entries = created(turn)
        if not any(now.get(entry.get("id"), entry.get("title")) != entry.get("title") for entry in entries):
            continue
        # Copies: the summary is the stored row's JSON, and a display field must never end up in it.
        message = turn["message"]
        message["summary"] = {
            **message["summary"],
            "created": [
                {**entry, "title_now": now[entry["id"]]}
                if now.get(entry.get("id"), entry.get("title")) != entry.get("title") else entry
                for entry in entries
            ],
        }


def create_app(
    client: LlmClient | None = None,
    start_runtime: bool = False,
    allowed_hosts: frozenset[str] | None = None,
) -> FastAPI:
    client = client or default_client()
    runtime_holder: dict[str, Runtime | None] = {"runtime": None}
    # One meeting at a time, recorded here and not in the browser. Held by the
    # app, so a reloaded page finds the recording that runs and can stop it.
    # The lock spans check, start and store: the device opens in a thread, and
    # a second start must not slip into that gap (review finding 1).
    meeting: dict[str, voice.VoiceCapture | None] = {"recorder": None}
    meeting_lock = asyncio.Lock()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if start_runtime:
            runtime = Runtime(client)
            runtime.start()
            runtime_holder["runtime"] = runtime
            app.state.runtime = runtime
        yield
        # A meeting still running when the app closes is finished, so its audio
        # is written and its bubble exists; the transcription, cut short, is
        # marked interrupted at the next start (worker.reset_stale).
        recorder = meeting["recorder"]
        if recorder is not None and recorder.recording:
            meeting["recorder"] = None
            await asyncio.to_thread(recorder.finish_recording, "")
            await asyncio.to_thread(recorder.saved.wait, 30)
        runtime = runtime_holder.get("runtime")
        if runtime is not None:
            await runtime.stop()

    app = FastAPI(title="GUPPI Web", lifespan=lifespan)
    app.state.client = client
    app.state.runtime = None
    app.add_middleware(LocalOnlyMiddleware, allowed_hosts=allowed_hosts)

    vue_dist = Path(__file__).resolve().parent / "vue_dist"
    if (vue_dist / "index.html").is_file():
        app.mount("/vue-assets", StaticFiles(directory=str(vue_dist)), name="vue-assets")
    fonts = paths.assets_dir() / "fonts"
    if fonts.is_dir():
        app.mount("/fonts", StaticFiles(directory=str(fonts)), name="fonts")

    # --- shell ------------------------------------------------------------

    def _vue_index():
        target = Path(__file__).resolve().parent / "vue_dist" / "index.html"
        if not target.is_file():
            raise HTTPException(503, "Vue frontend has not been built yet — run `cd webui && npm run build`.")
        # Asked again on every load: it names the hashed bundle, and an old copy kept the old UI after an update.
        return FileResponse(target, headers={"Cache-Control": "no-cache"})

    @app.get("/")
    def index():
        return _vue_index()

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/bootstrap")
    def bootstrap():
        lang = get_language()
        return {
            "language": lang,
            "strings": i18n.strings_for(lang),
            "title": t("app.title"),
            "model": _model_label(),
            "nav": [
                {"key": key, "group": group, "group_label": t(group) if group else "", "label": t(key), "icon": icon, "rail": rail}
                for key, group, icon, rail in NAV
            ],
            "counts": _counts(),
            "screen_auto": settings_service.get("screen_auto") or "60",
        }

    @app.get("/api/counts")
    def counts():
        return _counts()

    @app.post("/api/open-folder")
    def open_folder(payload: OpenFolderIn):
        return {"opened": _open_folder(payload.path)}

    @app.post("/api/pick-folder")
    def pick_folder(payload: PickFolderIn):
        return {"path": _pick_folder(payload.title)}

    @app.get("/api/events")
    def events(since: int = 0):
        runtime = runtime_holder.get("runtime")
        return {"events": runtime.events.since(since) if runtime is not None else []}

    # --- items ------------------------------------------------------------

    @app.get("/api/categories")
    def list_categories():
        return {
            "categories": taxonomy.categories(),
            "appointment_categories": taxonomy.categories(taxonomy.APPOINTMENT),
            "appointment_colors": taxonomy.appointment_colors(),
        }

    @app.post("/api/categories")
    def add_category(payload: CategoryIn):
        kind = _list_kind(payload.kind)
        try:
            return {"category": taxonomy.add_category(payload.name, kind)}
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.delete("/api/categories/{name}")
    def delete_category(name: str, kind: str = taxonomy.ENTRY):
        kind = _list_kind(kind)
        try:
            return {"categories": taxonomy.delete_category(name, kind)}
        except KeyError as error:
            raise HTTPException(404, f"not on the category list: {name}") from error

    def _rule(value: str | None) -> str | None:
        """A repeat rule in the app's words; one it cannot repeat is a 422 with the reason (E115)."""
        try:
            return recurrence.normalize_rule(value)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error

    @app.get("/api/items")
    def list_items(type: str, filter: str = "open", query: str = ""):
        kind = _item_type(type)
        rows = _sorted(items_service.list_active(kind, keep_done=True))
        archived = items_service.list_archived(kind)
        # The chips describe the whole list, not the current query: searching
        # must not rewrite "Offen (5)" to "Offen (1)".
        counts = {
            key: len(_filter(rows, key))
            for key in ("open", "today", "done", "all")
        }
        counts["archived"] = len(archived)
        rows = archived if filter == "archived" else _filter(rows, filter)
        if query:
            rows = [item for item in rows if items_service.matches(item, query)]
        return {
            "items": [serializers.item(item) for item in rows],
            "counts": counts,
            "subtitle": t(
                {
                    ItemType.TASK: "tasks.subtitle",
                    ItemType.IDEA: "ideas.subtitle",
                    ItemType.GOAL: "goals.subtitle",
                    ItemType.NOTE: "wiki.subtitle",
                    ItemType.SHOPPING_ITEM: "shopping.subtitle",
                }.get(kind, "tasks.subtitle"),
                lists=0,
                open=0,
            )
            if kind is ItemType.SHOPPING_ITEM
            else t(
                {
                    ItemType.TASK: "tasks.subtitle",
                    ItemType.IDEA: "ideas.subtitle",
                    ItemType.GOAL: "goals.subtitle",
                    ItemType.NOTE: "wiki.subtitle",
                }.get(kind, "tasks.subtitle")
            ),
        }

    @app.get("/api/shopping/insights")
    def shopping_insights():
        """What is bought often, and open items that are the same thing (task 1742). Read only."""
        return {"frequent": shopping.frequent(), "duplicates": shopping.duplicates()}

    @app.post("/api/shopping/frequent/hidden")
    def hide_frequent_article(payload: FrequentHiddenIn):
        """Take an article out of "often bought", or put it back (task 1848)."""
        shopping.set_hidden(payload.core, payload.hidden)
        return {"ok": True}

    @app.get("/api/items/{item_id}")
    def get_item(item_id: int):
        item = items_service.get(item_id)
        if item is None:
            raise HTTPException(404, "item not found")
        return serializers.item(item)

    @app.post("/api/items")
    def create_item(payload: ItemIn):
        due_at, end_at = _moment(payload.due_at), _moment(payload.end_at)
        _validate_interval(due_at, end_at)
        item_type = _item_type(payload.type)
        item = items_service.create(
            type=item_type,
            title=payload.title,
            notes=payload.notes,
            category=_category(item_type, payload.category),
            tags=payload.tags,
            due_at=due_at,
            end_at=end_at,
            priority=_priority(payload.priority),
            recurrence=_rule(payload.recurrence),
        )
        return serializers.item(item)

    @app.patch("/api/items/{item_id}")
    def update_item(item_id: int, payload: ItemPatch):
        fields = payload.model_dump(exclude_unset=True)
        if "due_at" in fields:
            fields["due_at"] = _moment(fields["due_at"])
        if "end_at" in fields:
            fields["end_at"] = _moment(fields["end_at"])
        if "priority" in fields:
            fields["priority"] = _priority(fields["priority"])
        if "recurrence" in fields:
            fields["recurrence"] = _rule(fields["recurrence"])
        if "done" in fields:
            fields["done_at"] = datetime.now() if fields["done"] else None
        if "type" in fields and fields["type"]:
            # A new type may need a different set of fields: an end time and a
            # recurrence only belong to an appointment.
            fields["type"] = _item_type(fields["type"])
            if fields["type"] is not ItemType.APPOINTMENT:
                fields.setdefault("end_at", None)
                fields.setdefault("recurrence", None)
                fields.setdefault("all_day", False)
        existing = items_service.get(item_id)
        if existing is None:
            raise HTTPException(404, "item not found")
        if "category" in fields:
            fields["category"] = _category(
                fields.get("type") or existing.type, fields["category"], existing.category
            )
        _validate_interval(
            fields.get("due_at", existing.due_at),
            fields.get("end_at", existing.end_at),
        )
        if "start_at" in fields:
            fields["start_at"] = _moment(fields["start_at"])
        if fields.get("is_milestone", False) is None:
            del fields["is_milestone"]  # null means "not changed" for a flag
        if "plan_kind" in fields:
            if fields["plan_kind"] is None:
                del fields["plan_kind"]  # null means "not changed"
            elif existing.plan_kind is None:
                raise HTTPException(400, "only a plan has a kind")
            else:
                fields["plan_kind"] = _plan_kind(fields["plan_kind"])
        # Through the planner: one transaction that keeps a plan's period, the
        # tree free of loops and a step's bar whole.
        try:
            item = planner.update_item(item_id, **fields)
        except planner.PlannerError as error:
            raise HTTPException(400, str(error)) from error
        if item is None:
            raise HTTPException(404, "item not found")
        return serializers.item(item)

    @app.post("/api/items/{item_id}/occurrence")
    def edit_occurrence(item_id: int, payload: OccurrencePatch):
        occurrence_at = _moment(payload.occurrence_at)
        if occurrence_at is None:
            raise HTTPException(400, "occurrence_at is required")
        fields = payload.model_dump(exclude_unset=True, exclude={"occurrence_at", "plan_kind"})
        # One date of a series carries the appointment's own fields only; the
        # planner's (start, parent, milestone) and the done flag are not its.
        for key in ("start_at", "parent_id", "done", "is_milestone"):
            if fields.pop(key, None) is not None:
                raise HTTPException(422, f"an occurrence has no {key}")
        if "due_at" in fields:
            fields["due_at"] = _moment(fields["due_at"])
        if "end_at" in fields:
            fields["end_at"] = _moment(fields["end_at"])
        if "priority" in fields:
            fields["priority"] = _priority(fields["priority"])
        series = items_service.get(item_id)
        if series is None:
            raise HTTPException(404, "item not found")
        if fields.get("type"):
            fields["type"] = _item_type(fields["type"])
        if "category" in fields:
            fields["category"] = _category(fields.get("type") or series.type, fields["category"], series.category)
        duration = (series.end_at - series.due_at) if series.end_at and series.due_at else None
        _validate_interval(
            fields.get("due_at", occurrence_at),
            fields.get("end_at", (occurrence_at + duration) if duration else None),
        )
        try:
            item = recurrence.split_occurrence(item_id, occurrence_at, **fields)
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
        if item is None:
            raise HTTPException(404, "item not found")
        return serializers.item(item)

    @app.post("/api/items/{item_id}/occurrence/archive")
    def archive_occurrence(item_id: int, payload: OccurrenceIn):
        occurrence_at = _moment(payload.occurrence_at)
        if occurrence_at is None:
            raise HTTPException(400, "occurrence_at is required")
        try:
            item = recurrence.skip_occurrence(item_id, occurrence_at)
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
        if item is None:
            raise HTTPException(404, "item not found")
        return {"ok": True}

    @app.post("/api/items/{item_id}/occurrence/restore")
    def restore_occurrence(item_id: int, payload: OccurrenceIn):
        occurrence_at = _moment(payload.occurrence_at)
        if occurrence_at is None:
            raise HTTPException(400, "occurrence_at is required")
        item = recurrence.restore_occurrence(item_id, occurrence_at)
        if item is None:
            raise HTTPException(404, "item not found")
        return {"ok": True}

    @app.post("/api/items/{item_id}/done")
    def set_done(item_id: int, payload: DoneIn):
        item = items_service.set_done(item_id, payload.done)
        if item is None:
            raise HTTPException(404, "item not found")
        return serializers.item(item)

    @app.post("/api/items/{item_id}/archive")
    def archive_item(item_id: int):
        item = items_service.archive(item_id)
        if item is None:
            raise HTTPException(404, "item not found")
        return {"ok": True}

    @app.post("/api/items/{item_id}/detach")
    def detach_item(item_id: int):
        if items_service.get(item_id) is None:
            raise HTTPException(404, "item not found")
        try:
            return serializers.item(planner.detach(item_id))
        except planner.PlannerError as error:
            raise HTTPException(400, str(error)) from error

    # The planner (services/planner.py): a plan is a GOAL with a plan kind, its
    # steps are entries below it, the model's proposals wait as suggestions.
    def _plan_or_404(plan_id: int) -> dict:
        tree = planner.plan_tree(plan_id)
        if tree is None:
            raise HTTPException(404, "plan not found")
        return tree

    def _cloud_available() -> bool:
        """A cloud model a draft may ask (#1639): a key and a model are stored. The switch for long inputs does not
        apply — the user asks per draft."""
        key = (settings_service.get("openrouter_api_key") or "").strip()
        return bool(key and (settings_service.get("openrouter_model") or "").strip())

    def _holiday(day: holidays_service.Holiday) -> dict:
        return {"start": day.start.isoformat(), "end": day.end.isoformat(), "name": day.name, "kind": day.kind}

    def _plan_holidays(plan) -> list[dict]:
        """The public holidays in a plan's period; computed here, so no plan is too long to ask for."""
        state = settings_service.get("holiday_state") or ""
        if state not in holidays_service.STATES or plan.start_at is None or plan.due_at is None:
            return []
        end = plan.due_at.date() + timedelta(days=1)
        return [_holiday(day) for day in holidays_service.public_days(state, plan.start_at.date(), end)]

    def _plan_payload(tree: dict) -> dict:
        """A plan with everything the page draws: steps, proposals, draft, appointments, holidays."""
        plan = tree["plan"]
        return {
            "plan": serializers.item(plan),
            "entries": [{**serializers.item(item), "depth": depth} for item, depth in tree["entries"]],
            "suggestions": [serializers.plan_suggestion(row) for row in tree["suggestions"]],
            "draft": serializers.plan_draft(plan_draft.latest(plan.id)),
            "cloud_available": _cloud_available(),
            "appointments": [
                serializers.appointment(row) for row in planner.appointments_between(plan.start_at, plan.due_at)
            ],
            "holidays": _plan_holidays(plan),
        }

    @app.get("/api/plans")
    def list_plans():
        return {"plans": [serializers.item(plan) for plan in planner.list_plans()]}

    # Every plan with its tree, so the page can draw one chart per plan. Declared
    # before the {plan_id} routes, so "trees" is not read as an id.
    @app.get("/api/plans/trees")
    def list_plan_trees():
        # A plan archived between the list and its tree is left out, not a 500.
        trees = [planner.plan_tree(plan.id) for plan in planner.list_plans()]
        # `cloud_available` once more for the new-plan dialog, which has no plan yet.
        return {
            "plans": [_plan_payload(tree) for tree in trees if tree is not None],
            "cloud_available": _cloud_available(),
        }

    @app.post("/api/plans")
    def create_plan(payload: PlanIn):
        start_at, due_at = _moment(payload.start_at), _moment(payload.due_at)
        if start_at is None or due_at is None:
            raise HTTPException(400, "start and end are required")
        try:
            plan = planner.create_plan(
                payload.title,
                _plan_kind(payload.plan_kind) if payload.plan_kind else planner.kind_for(start_at, due_at),
                start_at,
                due_at,
                category=_category(ItemType.GOAL, payload.category),
            )
        except planner.PlannerError as error:
            raise HTTPException(400, str(error)) from error
        return serializers.item(plan)

    @app.get("/api/plans/{plan_id}")
    def get_plan(plan_id: int):
        return _plan_payload(_plan_or_404(plan_id))

    @app.post("/api/plans/{plan_id}/attach")
    def attach_to_plan(plan_id: int, payload: PlanAttachIn):
        _plan_or_404(plan_id)
        try:
            return serializers.item(planner.attach(plan_id, payload.item_id))
        except planner.PlannerError as error:
            raise HTTPException(400, str(error)) from error

    @app.post("/api/plans/{plan_id}/attach-list")
    def attach_shopping_list(plan_id: int, payload: PlanAttachListIn):
        _plan_or_404(plan_id)
        try:
            return serializers.item(planner.attach_shopping_list(plan_id, payload.title))
        except planner.PlannerError as error:
            raise HTTPException(400, str(error)) from error

    @app.post("/api/plans/{plan_id}/draft", status_code=202)
    def draft_plan(plan_id: int, payload: PlanDraftIn | None = None):
        _plan_or_404(plan_id)
        payload = payload or PlanDraftIn()
        try:
            return serializers.plan_draft(
                plan_draft.queue(plan_id, wish=payload.wish, revise=payload.revise, cloud=payload.cloud)
            )
        except plan_draft.DraftBusy as error:
            raise HTTPException(409, str(error)) from error
        except planner.PlannerError as error:
            raise HTTPException(400, str(error)) from error

    @app.post("/api/plans/{plan_id}/archive")
    def archive_plan(plan_id: int):
        # An archived plan is gone for the planner, like a non-plan.
        if _plan_or_404(plan_id)["plan"].archived_at is not None:
            raise HTTPException(404, "plan not found")
        try:
            return serializers.item(planner.archive_plan(plan_id))
        except planner.PlannerError as error:
            raise HTTPException(404, str(error)) from error

    @app.post("/api/plans/{plan_id}/suggestions/accept-all")
    def accept_all_plan_suggestions(plan_id: int):
        _plan_or_404(plan_id)
        return planner.accept_all(plan_id)

    @app.post("/api/plan-suggestions/{suggestion_id}/accept")
    def accept_plan_suggestion(suggestion_id: int):
        try:
            return serializers.item(planner.accept_suggestion(suggestion_id))
        except planner.StaleSuggestion as error:
            raise HTTPException(409, str(error)) from error
        except planner.PlannerError as error:
            raise HTTPException(404, str(error)) from error

    @app.delete("/api/plan-suggestions/{suggestion_id}")
    def reject_plan_suggestion(suggestion_id: int):
        try:
            planner.reject_suggestion(suggestion_id)
        except planner.PlannerError as error:
            raise HTTPException(404, str(error)) from error
        return {"ok": True}

    @app.post("/api/items/restore")
    def restore_items(payload: IdsIn):
        """Restore several archived entries at once (the undo of a bulk
        archive); unknown ids are skipped and `updated_at` stays."""
        # An undo is no edit: the entries keep the moment they last changed.
        return {"restored": [i for i in payload.ids if items_service.set_archived_quietly(i, False)]}

    @app.post("/api/items/{item_id}/restore")
    def restore_item(item_id: int):
        item = items_service.update(item_id, archived_at=None)
        if item is None:
            raise HTTPException(404, "item not found")
        planner.sync_done(item_id)  # a step that returns reopens a finished plan
        return serializers.item(item)

    @app.post("/api/items/{item_id}/convert")
    def convert_item(item_id: int):
        try:
            item = planner.update_item(item_id, type=ItemType.TASK)
        except planner.PlannerError as error:
            raise HTTPException(400, str(error)) from error
        if item is None:
            raise HTTPException(404, "item not found")
        return serializers.item(item)

    # --- today ------------------------------------------------------------

    @app.get("/api/today")
    def today(query: str = ""):
        data = items_service.list_today()
        if query:
            data = {
                key: [item for item in rows if items_service.matches(item, query)]
                for key, rows in data.items()
            }
        created, done = _today_entries(query)
        open_closable = [
            item for item in items_service.list_open_closable()
            if not query or items_service.matches(item, query)
        ]
        return {
            "appointments": [serializers.item(item) for item in data["appointments"]],
            "tasks": [serializers.item(item) for item in data["tasks"]],
            "counts": {"appointments": len(data["appointments"]), "tasks": len(data["tasks"])},
            "created_today": [serializers.item(item) for item in created],
            "done_today": [serializers.item(item) for item in done],
            "open_closable": [serializers.item(item) for item in open_closable],
            # Whether anything exists at all, archive included: the overview's
            # first-start hint must not read empty tiles as an empty app.
            "has_entries": items_service.any_entry(),
            # Entries waiting for a cue that one of today's appointments names
            # ("Wenn ich Herrn Kaya sehe, …" — services/cues.py).
            "cues": cues_service.due_today(),
        }

    @app.get("/api/selection")
    def current_selection():
        """The reminders on the overview: old undated entries first, then the
        day's pick of open tasks, ideas and goals, which turns once a day —
        and at most one topic that fell asleep (`topic`, or null)."""
        rows = selection.current_with_age(limit=None, min_age_days=selection.OVERVIEW_MIN_AGE_DAYS)
        return {
            "items": [{**serializers.item(item), "open_weeks": weeks} for item, weeks in rows],
            "rotates_in": selection.ROTATION_MINUTES,
            # One topic that fell asleep, turning daily (services/topics.py).
            "topic": topics_service.dormant_of_the_day(),
        }

    @app.post("/api/selection/{item_id}/undo")
    def selection_undo(item_id: int, payload: AnswerStateIn):
        """Take one of the three answers back — to the exact state before it.

        Declared before the route below: "undo" would otherwise be read as an action.
        """
        if not items_service.restore_answer_state(item_id, payload.model_dump()):
            raise HTTPException(404, "item not found")
        return {"ok": True}

    @app.post("/api/selection/{item_id}/{action}")
    def selection_action(item_id: int, action: str):
        """The three answers of the selection: done, later, archived."""
        handlers = {
            "done": selection.done,
            "later": selection.later,
            "archive": selection.archive,
        }
        handler = handlers.get(action)
        if handler is None:
            raise HTTPException(400, "unknown action")
        item = items_service.get(item_id)
        if item is None:
            raise HTTPException(404, "item not found")
        # What the answer changes, so the notice can offer to take it back: the
        # three buttons stand close together (lived in, E64).
        before = {
            key: (value.isoformat() if isinstance(value, datetime) else value)
            for key, value in items_service.answer_state(item).items()
        }
        handler(item_id)
        return {"ok": True, "before": before, "title": item.title}


    # --- appointments -----------------------------------------------------

    @app.get("/api/search")
    def search_all_items(query: str = "", filter: str = "open", category: str = ""):
        """The search over every entry, in one of the three states.

        The filter is the three chips of the search panel: open, closed and
        archived. The archive is hidden everywhere else, so it has to be
        reachable here.
        """
        rows = items_service.search_filtered(query, filter, category or None)
        return {"items": [serializers.item(item) for item in rows]}

    @app.get("/api/holidays")
    def holiday_layer(start: str, end: str):
        """Public and school holidays of the chosen state, for the calendar.

        A display layer, not entries (journal E119). A one-day school holiday
        named like a public holiday on the same day (Buß- und Bettag in
        Saxony) is that public holiday; public days come first on a day.
        """
        start_at, end_at = _moment(start), _moment(end)
        if start_at is None or end_at is None:
            raise HTTPException(400, "start and end are required")
        state = settings_service.get("holiday_state") or ""
        if state not in holidays_service.STATES:
            return {"days": [], "school_unavailable": False}
        first, last = start_at.date(), end_at.date()
        if end_at.time() != datetime.min.time():
            last += timedelta(days=1)
        # A month or the 14-day agenda is all the calendar asks for; a range of
        # centuries would be one OpenHolidays call per year, five seconds each.
        if last <= first or (last - first).days > MAX_HOLIDAY_RANGE_DAYS:
            raise HTTPException(400, f"the range must be 1 to {MAX_HOLIDAY_RANGE_DAYS} days")
        public = holidays_service.public_days(state, first, last)
        school, unavailable = school_holidays.school_days(state, first, last)
        named = {(day.start, day.name) for day in public}
        school = [day for day in school if not (day.start == day.end and (day.start, day.name) in named)]
        days = sorted(public + school, key=lambda day: (day.start, day.kind != "public", day.name))
        return {
            "days": [_holiday(day) for day in days],
            "school_unavailable": unavailable,
        }

    @app.get("/api/appointments")
    def appointments(start: str, end: str):
        start_at, end_at = _moment(start), _moment(end)
        if start_at is None or end_at is None:
            raise HTTPException(400, "start and end are required")
        projected: list[dict] = []
        for item, due_at, end, is_occurrence in agenda.appointment_spans(start_at, end_at):
            payload = serializers.item(item)
            if is_occurrence:
                payload["due_at"] = serializers._iso(due_at)
                payload["end_at"] = serializers._iso(end)
                payload["occurrence_id"] = f"{item.id}:{due_at.isoformat()}"
                payload["occurrence_at"] = serializers._iso(due_at)
            projected.append(payload)
        projected.sort(key=lambda item: item.get("due_at") or "")
        return {"items": projected}

    # --- chat -------------------------------------------------------------

    @app.get("/api/chat")
    def chat(mode: str = CaptureMode.CAPTURE.value, mark_seen: bool = True):
        try:
            parsed = _mode(mode)
        except HTTPException:
            raise
        if mark_seen:
            capture_service.mark_seen(parsed)
        rows = [
            _chat_turn(capture, message)
            for capture, message in capture_service.history(mode=parsed)
        ]
        _with_current_titles(rows)
        # Only the first chat response after a meeting was saved carries the
        # target. The flag is persisted by claim_editor_jump(), so a refresh or
        # a later visit cannot jump a second time.
        for turn in rows:
            message = turn.get("message")
            if not message or not message.get("summary", {}).get("meeting"):
                continue
            summary = message["summary"]
            # Pages stored before the automatic save existed, or a worker save
            # that failed, are filed here on first view instead of staying an
            # editor-less draft forever.
            if not summary.get("accepted_item_id") and not summary.get("undone"):
                item = meeting_service.accept(message["id"], automatic=True)
                if item is not None:
                    summary["accepted_item_id"] = item.id
                    summary["meeting_auto_saved"] = True
            item_id = meeting_service.claim_editor_jump(message["id"])
            if item_id:
                summary["meeting_open_item_id"] = item_id
        return {
            "turns": rows,
            "mode": parsed.value,
            "screen_auto": settings_service.get("screen_auto") or "0",
            "counts": {key.value: value for key, value in capture_service.unseen_counts().items()},
        }

    @app.post("/api/chat")
    def send_chat(payload: ChatIn):
        if not payload.text.strip():
            raise HTTPException(400, "empty input")
        mode = _mode(payload.mode)
        try:
            context = capture_service.context_snapshot(payload.context, mode)
        except ValueError as error:
            raise HTTPException(422, str(error)) from error
        capture = capture_service.enqueue(payload.text, mode, context_items=context)
        return {"capture": serializers.capture(capture)}

    @app.get("/api/chat/live")
    def live():
        active = stream.active()
        if active is None:
            return {"active": None}
        capture_id, text = active
        capture = capture_service.get(capture_id)
        return {
            "active": {
                "capture_id": capture_id,
                "text": text,
                "status": capture.status.value if capture is not None else None,
                "found": stream.found(capture_id),
            }
        }

    @app.delete("/api/chat/{capture_id}")
    def delete_turn(capture_id: int):
        if not capture_service.delete(capture_id):
            raise HTTPException(409, "capture is busy or missing")
        return {"ok": True}

    @app.delete("/api/chat/clear/{mode}")
    def clear_mode(mode: str):
        return {"removed": capture_service.clear_history(_mode(mode))}

    @app.post("/api/chat/{capture_id}/retry")
    def retry_capture(capture_id: int):
        capture_service.retry(capture_id)
        return {"ok": True}

    @app.post("/api/chat/message/{message_id}/undo")
    def undo_message(message_id: int):
        capture_service.undo(message_id)
        return {"ok": True}

    @app.delete("/api/chat/message/{message_id}/entry/{item_id}")
    def remove_created_entry(message_id: int, item_id: int):
        if not capture_service.undo_entry(message_id, item_id):
            raise HTTPException(404, "entry is not part of this message")
        return {"ok": True}

    @app.get("/api/chat/audio/{capture_id}")
    def chat_audio(capture_id: int):
        capture = capture_service.get(capture_id)
        if capture is None or not capture.audio_path:
            raise HTTPException(404, "no audio")
        path = Path(capture.audio_path)
        if not path.is_file():
            raise HTTPException(404, "audio is gone")
        return FileResponse(path)

    def _draft_category(value: str | None) -> str | None:
        """A meeting page is a note: its category comes from the list too.
        None leaves the draft's category as it is, a blank clears it."""
        if value is None or not value.strip():
            return value
        return _category(ItemType.NOTE, value)

    @app.post("/api/chat/message/{message_id}/draft")
    def save_draft(message_id: int, payload: DraftIn):
        tags = payload.tags
        if isinstance(tags, str):
            tags = [part.strip() for part in tags.split(",") if part.strip()]
        meeting_service.save_draft(
            message_id, payload.title, payload.text, _draft_category(payload.category), tags
        )
        return {"ok": True}

    @app.post("/api/chat/message/{message_id}/accept")
    def accept_draft(message_id: int, payload: DraftIn):
        tags = payload.tags
        if isinstance(tags, str):
            tags = [part.strip() for part in tags.split(",") if part.strip()]
        item = meeting_service.accept(
            message_id, payload.title, payload.text, _draft_category(payload.category), tags
        )
        if item is None:
            raise HTTPException(422, "the draft has no text")
        return {"item": serializers.item(item)}

    @app.get("/api/voice/meeting")
    def meeting_status(request: Request):
        recorder = meeting["recorder"]
        running = recorder is not None and recorder.recording
        return {
            "native": _local(request) and voice.audio_available(),
            "recording": running,
            "seconds": float(recorder.elapsed_seconds) if running else 0.0,
            "system_audio": bool(running and recorder.system_audio_open),
        }

    @app.post("/api/voice/meeting/start")
    async def meeting_start(request: Request):
        if not _local(request):
            raise HTTPException(403, "native recording only for a page opened on this machine")
        async with meeting_lock:
            current = meeting["recorder"]
            if current is not None and current.recording:
                raise HTTPException(409, "a meeting is already being recorded")
            recorder = _meeting_recorder()
            try:
                await asyncio.to_thread(recorder.begin_recording)
            except voice.VoiceUnavailable as error:
                raise HTTPException(503, str(error)) from error
            meeting["recorder"] = recorder
        # Whether the other side is heard: without the loopback the page must
        # not promise two speakers (review finding 7).
        return {"recording": True, "system_audio": bool(recorder.system_audio_open)}

    @app.post("/api/voice/meeting/stop")
    async def meeting_stop(payload: MeetingStopIn | None = None):
        async with meeting_lock:
            recorder = meeting["recorder"]
            if recorder is None or not recorder.recording:
                raise HTTPException(409, "no meeting is being recorded")
            meeting["recorder"] = None
        # Shorter than a recording counts: no bubble will come, and the page
        # must not announce a transcription (review finding 7).
        too_short = recorder.elapsed_seconds < voice.MIN_RECORDING_SECONDS
        # The transcription runs on the recorder's own thread; the bubble
        # appears as soon as the audio is on disk.
        await asyncio.to_thread(recorder.finish_recording, payload.screen_text if payload else "")
        return {"recording": False, "too_short": too_short}

    @app.post("/api/chat/record")
    async def record_audio(request: Request, mode: str = CaptureMode.CAPTURE.value):
        """A browser-recorded dictation/meeting, transcribed by the same Whisper.

        The browser sends multipart when it also captured meeting screen text
        (automatic OCR snippets); a plain audio body is still accepted.
        """
        content_type = request.headers.get("content-type", "")
        screen_text = ""
        audio_type = content_type
        if content_type.startswith("multipart/form-data"):
            form = await request.form()
            upload = form.get("audio")
            if upload is None:
                raise HTTPException(400, "empty recording")
            body = await upload.read()
            audio_type = getattr(upload, "content_type", "") or content_type
            screen_text = str(form.get("screen_text") or "").strip()
        else:
            body = await request.body()
        if not body:
            raise HTTPException(400, "empty recording")
        suffix = ".ogg" if "ogg" in audio_type else ".webm" if "webm" in audio_type else ".wav"
        target = paths.recordings_dir() / f"web-{uuid.uuid4().hex}{suffix}"
        target.write_bytes(body)
        # The bubble exists before the first word is decoded. A meeting takes
        # minutes to transcribe, and until now the chat showed nothing for that
        # whole time: the recording only appeared once the text was ready.
        capture = capture_service.start_recording(
            _mode(mode), audio_path=str(target)
        )
        try:
            text, seconds = await asyncio.to_thread(voice.transcribe_file, str(target))
        except Exception as error:  # noqa: BLE001 — the UI gets the reason
            # And the log keeps it: the UI's message vanishes, and "teilweise
            # Fehlermeldungen" left nothing to follow (E58).
            logging.getLogger(__name__).warning("browser recording failed (%s)", type(error).__name__, exc_info=True)
            capture_service.fail_recording(capture.id, f"{type(error).__name__}: {error}")
            raise HTTPException(503, f"{type(error).__name__}: {error}") from error
        if not text.strip():
            logging.getLogger(__name__).info("browser recording had no speech (%d bytes %s)", len(body), suffix)
            capture_service.discard_recording(capture.id)
            raise HTTPException(422, t("voice.no_speech"))
        if screen_text:
            text = f"{text}\n\n{screen_text}"
        capture_service.finish_transcript(capture.id, text, audio_seconds=seconds)
        return {"capture": serializers.capture(capture_service.get(capture.id))}

    @app.post("/api/chat/image")
    async def clipboard_image(request: Request):
        """A picture pasted into the browser, read by the same OCR as a screen."""
        from guppi.services import screens

        body = await request.body()
        if not body:
            raise HTTPException(400, "empty image")
        try:
            shot = await asyncio.to_thread(screens.snapshot_of, body)
        except Exception as error:  # noqa: BLE001
            raise HTTPException(503, f"{type(error).__name__}: {error}") from error
        return {"text": shot.text, "degraded": shot.degraded}

    @app.post("/api/chat/image-path")
    async def clipboard_path(payload: ClipboardTextIn):
        """A copied file path to an image, read by the same OCR as a picture."""
        from guppi.services import clipboard, screens

        paths = clipboard.image_paths(payload.text or "")
        if not paths:
            return {"text": None, "degraded": False}
        try:
            data = await asyncio.to_thread(lambda: paths[0].read_bytes())
            shot = await asyncio.to_thread(screens.snapshot_of, data)
        except Exception as error:  # noqa: BLE001
            raise HTTPException(503, f"{type(error).__name__}: {error}") from error
        return {"text": shot.text, "degraded": shot.degraded}

    @app.post("/api/chat/file")
    async def chat_file(request: Request):
        """A file picked in the chat: its text goes into the input.

        The body is the raw file; the name travels in X-Filename (URL-encoded),
        because the suffix decides how the file is read.
        """
        from urllib.parse import unquote

        from guppi.services import documents

        filename = unquote(request.headers.get("x-filename", ""))
        body = await request.body()
        if not body:
            raise HTTPException(400, "empty file")
        try:
            result = await asyncio.to_thread(documents.text_of, body, filename)
        except documents.UnsupportedFile as error:
            raise HTTPException(415, t("chat.file.unsupported", suffix=str(error))) from error
        except documents.FileTooLarge as error:
            raise HTTPException(413, t("chat.file.too_large", mb=documents.MAX_BYTES // (1024 * 1024))) from error
        except Exception as error:  # noqa: BLE001
            raise HTTPException(503, f"{type(error).__name__}: {error}") from error
        return {"text": result.text, "degraded": result.degraded}

    @app.post("/api/chat/screen")
    def screen_text():
        from guppi.services import screens

        try:
            shot = screens.take_with_fallback()
        except Exception as error:  # noqa: BLE001
            raise HTTPException(503, str(error) or type(error).__name__) from error
        return {"text": shot.text}

    # --- settings ---------------------------------------------------------

    @app.get("/api/settings")
    def get_settings():
        return settings_schema.build()

    @app.post("/api/autostart")
    def set_autostart(payload: AutostartIn):
        """Write (or remove) the login entry of the desktop session.

        The switch in the settings and this button are the same setting — the
        button just says what it did and where the file is, so nobody has to
        guess whether the app will start tomorrow morning.
        """
        if not autostart.is_supported():
            raise HTTPException(501, "automatic start is available on Linux desktops only")
        if not autostart.owns_login_entry():
            raise HTTPException(409, "this instance runs on another data folder (GUPPI_DATA_DIR) — "
                                     "the login entry belongs to the app on the default one")
        settings_service.set(autostart.SETTING_KEY, "1" if payload.enabled else "0")
        if payload.enabled:
            path = autostart.enable()
            if path is None:
                raise HTTPException(500, "the login entry could not be written")
            return {"ok": True, "enabled": True, "path": str(path)}
        autostart.disable()
        return {"ok": True, "enabled": False, "path": str(autostart.desktop_path())}

    @app.get("/api/autostart")
    def get_autostart():
        """What the login entry looks like right now."""
        return {
            "supported": autostart.is_supported(),
            "enabled": autostart.is_enabled(),
            "path": str(autostart.desktop_path()),
        }

    @app.patch("/api/settings")
    def save_setting(payload: SettingIn):
        try:
            if payload.clear:
                settings_schema.clear(payload.key)
            else:
                settings_schema.save(payload.key, payload.value)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        return settings_schema.build()

    @app.get("/api/openrouter/models")
    def openrouter_models(refresh: bool = False):
        entries = openrouter.refresh_models(force=refresh)
        current = settings_service.get("openrouter_model") or ""
        return {
            "options": settings_schema.cloud_model_options(current),
            "state": openrouter.state(),
            "count": len(entries),
        }

    @app.post("/api/openrouter/test")
    def test_openrouter(payload: CloudTestIn | None = Body(default=None)):
        # An empty key means "the stored one": the form never gets the secret back.
        key = ((payload.key if payload else None) or settings_service.get("openrouter_api_key") or "").strip()
        model = (
            payload.model
            if payload and payload.model is not None
            else settings_service.get("openrouter_model") or ""
        ).strip()
        if not key or not model:
            return {"ok": False, "message": t("settings.cloud.test.missing")}

        def ask(which: str) -> tuple[bool, str]:
            try:
                answer = openrouter.OpenRouterClient(key, which).generate(
                    "cloud-test", t("settings.cloud.test.system"), "OK", ""
                )
            except Exception as error:  # noqa: BLE001
                return False, str(error) or type(error).__name__
            return bool(answer), t("settings.cloud.test.ok", model=which)

        ok, message = ask(model)
        if ok:
            return {"ok": True, "message": message}
        suggestion = openrouter.suggest_model(model)
        if suggestion is not None:
            settings_service.set("openrouter_model", suggestion)
            ok, message = ask(suggestion)
            if ok:
                return {"ok": True, "message": t("settings.cloud.test.fixed", model=suggestion)}
        return {"ok": False, "message": t("settings.cloud.test.failed", reason=message)}

    @app.get("/api/export/json")
    def export_json():
        payload = json.dumps(transfer.export_data(), ensure_ascii=False, indent=2)
        return Response(
            payload,
            media_type="application/json",
            headers={"Content-Disposition": 'attachment; filename="guppi-export.json"'},
        )

    @app.post("/api/import")
    async def import_json(request: Request):
        # A cross-site form post can only send text/plain; JSON needs a
        # preflight the guard refuses.
        if not request.headers.get("content-type", "").lower().startswith("application/json"):
            raise HTTPException(415, "expected application/json")
        raw = await request.body()
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as error:
            raise HTTPException(400, f"invalid JSON: {error}") from error
        if not isinstance(payload, dict):
            raise HTTPException(400, "expected a JSON object with an 'items' list")
        report = transfer.import_data(payload)
        return {
            "items": report.items,
            "skipped_invalid": report.skipped_invalid,
            "skipped_shopping": report.skipped_shopping,
            "skipped_existing": report.skipped_existing,
        }

    @app.post("/api/export")
    def export_now():
        target = transfer.auto_export()
        if target is None:
            raise HTTPException(500, settings_service.get("export_last_error") or "export failed")
        return {"path": str(target)}

    @app.post("/api/colibri/wake", status_code=204)
    def wake_colibri() -> None:
        """The chat input got the focus: wake a sleeping colibri before the capture arrives (#1739)."""
        from guppi.llm import colibri_sleep

        colibri_sleep.prepare()

    @app.post("/api/ics/sync")
    def sync_ics():
        report = ics_sync.sync_configured()
        return {
            "ok": report.ok,
            "created": report.created,
            "updated": report.updated,
            "archived": report.archived,
            "error": report.error,
        }

    @app.post("/api/atlassian/sync")
    def sync_atlassian():
        report = atlassian_sync.sync_configured()
        return {
            "ok": report.ok,
            "created": report.created,
            "updated": report.updated,
            "archived": report.archived,
            "done": report.done,
            "error": report.error,
        }

    @app.post("/api/mail/sync")
    def sync_mail():
        report = mail_sync.run()
        return {
            "ok": report.error is None,
            "sent": report.sent,
            "received": report.received,
            "error": report.error,
        }

    # --- inference and FAQ ---------------------------------------------

    @app.get("/api/stats")
    def stats(period: str = stats_period.DEFAULT_PERIOD):
        """Statistics of one period, in the two tabs of the page.

        * `entries` - what the user did with their entries: key figures,
          created/closed and overdue per bucket, types with lead times, the
          activity heat map and the latest events.
        * `ai` - what the models did and cost: key figures, requests and cost
          per model and bucket, purposes, the model table, the latest requests,
          every request with a known cost (`costs`) and the OpenRouter balance
          (`null` without a key).
        * `topics` - the tags seen as topics: active ones with their trend
          against the previous period and their neighbour tags, and dormant
          ones (open entries, no activity for weeks) - services/topics.py.
        * `credits` - the OpenRouter balance as a state, never an error: a
          missing key returns `state: "no_key"`.

        `period` (`7d`, `30d`, `90d`, `year`; default `30d`) selects the window
        of both tabs; anything else is a 400. Costs are the recorded
        `cost_usd` only, never an estimate.
        """
        try:
            win = stats_period.window(period)
        except stats_period.InvalidPeriod:
            raise HTTPException(400, f"period must be one of {', '.join(stats_period.PERIODS)}") from None

        credits = stats_service.credits_snapshot()
        credits_payload = {
            "state": credits.state,
            "remaining": credits.remaining,
            "total": credits.total,
            "used": credits.used,
            "currency": credits.currency,
            "error": credits.error,
        }

        return {
            "period": win.key,
            "entries": stats_period.entries(win),
            "ai": stats_period.ai(win, None if credits.state == "no_key" else credits_payload),
            "topics": topics_service.topics(win),
            "credits": credits_payload,
        }

    @app.get("/api/focus")
    def focus_answer():
        """"What am I busy with?" as the chat answers it (services/focus.py),
        for the MCP server: markdown, counted from the tags, no model."""
        return {"answer": focus_service.summary()["answer"]}

    @app.get("/api/cues")
    def waiting_cues(text: str = ""):
        """Open entries that wait for a cue (services/cues.py): the ones a
        text names, or all of them without a text. For the MCP server — a
        reminder must also speak up to someone who works outside the chat."""
        if text:
            return {"cues": cues_service.triggered_by(text)}
        return {
            "cues": [
                {"id": item.id, "title": item.title, "cue": " ".join(tokens)}
                for item, tokens in cues_service.open_cues()
            ]
        }

    @app.post("/api/topics/answer")
    def answer_topic(payload: TopicAnswerIn):
        """Done or later for every sleeping entry of a topic; each with the
        state its undo (`/api/selection/{id}/undo`) writes back."""
        try:
            return {"answered": topics_service.answer(payload.tag, payload.action)}
        except ValueError as error:
            raise HTTPException(400, str(error)) from error

    @app.post("/api/topics/let-go")
    def let_go_of_topic(payload: TopicIn):
        """Archive the open entries of a topic (services/topics.py); the ids
        come back so the undo can restore exactly these."""
        return {"archived": topics_service.let_go(payload.tag)}

    @app.post("/api/tags/aliases")
    def remember_alias(payload: AliasIn):
        """Put one remembered spelling back (the undo of forgetting it); no
        entry is touched."""
        try:
            tag_variants.remember(payload.variant, payload.target)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        return {"ok": True}

    @app.delete("/api/tags/aliases/{variant}")
    def forget_alias(variant: str):
        """Stop folding one remembered spelling; the entries stay as they are."""
        if not tag_variants.forget(variant):
            raise HTTPException(404, "no such alias")
        return {"forgotten": True}

    @app.post("/api/tags/variants/decline")
    def decline_variants(payload: TagsIn):
        """A suggested group of spellings is no group: not offered again."""
        try:
            tag_variants.decline(payload.tags)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        return {"ok": True}

    @app.post("/api/tags/variants/undecline")
    def undecline_variants(payload: TagsIn):
        """The undo of declining a suggestion."""
        try:
            return {"ok": tag_variants.undecline(payload.tags)}
        except ValueError as error:
            raise HTTPException(400, str(error)) from error

    @app.post("/api/tags/merge")
    def merge_tags(payload: TagMerge):
        """Write `target` wherever one of `variants` stands, on every entry
        (archive included), and fold the variants onto it from now on."""
        try:
            changed = tag_variants.merge(payload.target, payload.variants)
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        return {"changed": changed}

    @app.post("/api/stats/credits")
    def refresh_credits():
        """Re-read the OpenRouter balance.

        The dashboard caches the snapshot for two minutes; this button asks
        for a fresh one. The answer is never an error status — the panel has
        to show "no key" or "not reachable" as a state, not as a broken page.
        """
        snapshot = stats_service.credits_snapshot(force=True)
        return {
            "state": snapshot.state,
            "remaining": snapshot.remaining,
            "total": snapshot.total,
            "used": snapshot.used,
            "currency": snapshot.currency,
            "error": snapshot.error,
        }

    @app.get("/api/faq")
    def faq():
        return build_faq()

    return app

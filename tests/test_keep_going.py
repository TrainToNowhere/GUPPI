"""Lot's Stop hook sends it back to work, and lets it stop only on its marker, the brake or the off switch.

The tool lives outside the package (standard library only), so it is loaded by path.
"""

import importlib.util
import json
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "keep_going", Path(__file__).resolve().parents[1] / "curious-agent" / "tools" / "keep_going.py"
)
keep_going = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(keep_going)


def _transcript(tmp_path: Path, last: str, prompt_id: str = "u1") -> dict:
    path = tmp_path / "t.jsonl"
    lines = [
        {"type": "user", "uuid": prompt_id, "message": {"role": "user", "content": "mach weiter"}},
        {"type": "user", "uuid": "r1", "message": {"role": "user", "content": [{"type": "tool_result"}]}},
        {"type": "assistant", "message": {"content": [{"type": "text", "text": last}]}},
    ]
    path.write_text("\n".join(json.dumps(line) for line in lines))
    return {"session_id": "s", "transcript_path": str(path)}


def _project(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setattr(keep_going, "STATE_DIR", tmp_path / "state")
    project = tmp_path / "project"
    (project / ".claude").mkdir(parents=True)
    return project


def test_a_turn_without_the_marker_is_sent_back_to_work(tmp_path, monkeypatch):
    answer = keep_going.decide(_transcript(tmp_path, "Fertig mit X."), _project(tmp_path, monkeypatch))

    assert answer["decision"] == "block" and "Runde 1 von" in answer["reason"]


def test_the_marker_lets_the_turn_end(tmp_path, monkeypatch):
    data = _transcript(tmp_path, "Brauche deine Entscheidung.\n[lot:pause] #1508 Design")

    assert keep_going.decide(data, _project(tmp_path, monkeypatch)) is None


def test_the_off_switch_lets_the_turn_end(tmp_path, monkeypatch):
    project = _project(tmp_path, monkeypatch)
    (project / ".claude" / "lot-autonomous.off").touch()

    assert keep_going.decide(_transcript(tmp_path, "Fertig."), project) is None


def test_the_brake_stops_after_max_rounds_and_a_new_prompt_releases_it(tmp_path, monkeypatch):
    project = _project(tmp_path, monkeypatch)
    data = _transcript(tmp_path, "Fertig.")
    answers = [keep_going.decide(data, project) for _ in range(keep_going.MAX_ROUNDS + 1)]

    assert all(a["decision"] == "block" for a in answers[:-1])
    assert "decision" not in answers[-1] and "systemMessage" in answers[-1]

    fresh = _transcript(tmp_path, "Fertig.", prompt_id="u2")
    assert keep_going.decide(fresh, project)["decision"] == "block"


def test_the_hooks_own_order_is_no_user_prompt(tmp_path, monkeypatch):
    path = tmp_path / "t.jsonl"
    lines = [
        {"type": "user", "uuid": "u1", "message": {"role": "user", "content": "mach weiter"}},
        {"type": "user", "uuid": "h1", "message": {"role": "user", "content": f"{keep_going.HEADER}: weiter"}},
    ]
    path.write_text("\n".join(json.dumps(line) for line in lines))

    assert keep_going.last_user_prompt({"transcript_path": str(path)}) == "u1"

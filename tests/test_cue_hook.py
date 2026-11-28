"""The cue hook speaks up when a shell command writes a guarded file — not when it only names it (E66).

The hook lives in curious-agent/tools (standard library only, no package), so it is loaded by path.
"""

import importlib.util
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "cue_hook", Path(__file__).resolve().parents[1] / "curious-agent" / "tools" / "cue_hook.py"
)
cue_hook = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(cue_hook)


def names(command: str) -> list[str]:
    return cue_hook.files_of({"tool_name": "Bash", "tool_input": {"command": command}})


def test_reading_a_file_is_no_cue():
    assert names("sed -n 1,60p guppi/prompts/parse_items.txt; grep -n x guppi/pipeline.py 2>&1 | head") == []
    assert names("wc -l guppi/prompts/parse_items.txt > /dev/null") == []


def test_a_heredoc_that_writes_the_journal_about_a_file_does_not_name_that_file():
    command = """python3 - <<'EOF'
p='curious-agent/journal/experiments.md'
s=open(p).read()
s=s.replace('x', 'a change to parse_items.txt and guppi/pipeline.py')
open(p,'w').write(s)
EOF"""
    assert names(command) == ["experiments.md"]


def test_a_heredoc_that_writes_through_a_reused_variable_names_each_file():
    command = """python3 - <<'E'
p='guppi/pipeline.py'
s=open(p).read()
open(p,'w').write(s)
p='tests/test_capture_polish.py'
s=open(p).read()
open(p,'w').write(s)
E"""
    assert names(command) == ["pipeline.py", "test_capture_polish.py"]


def test_write_text_and_a_literal_open_are_writes():
    assert names("python3 - <<'E'\nPath('guppi/prompts/parse_items.txt').write_text(t)\nE") == ["parse_items.txt"]
    assert names("python3 - <<'E'\nopen('guppi/prompts/meeting_part.txt', 'a').write(t)\nE") == ["meeting_part.txt"]


def test_a_writing_helper_with_a_parameter_counts_every_path_it_is_given():
    command = """python3 - <<'E'
def prepend(path, text):
    s=open(path).read(); open(path,'w').write(text+s)
prepend('journal/ideas.md', 'about parse_items.txt')
E"""
    # The text mentions parse_items.txt only inside a longer string: a path literal must be the whole string.
    assert names(command) == ["ideas.md"]


def test_shell_writes_name_their_target():
    assert names("sed -i 's/a/b/' guppi/prompts/parse_items.txt") == ["parse_items.txt"]
    assert names("cp /tmp/x.txt guppi/prompts/meeting_notes.txt") == ["meeting_notes.txt"]
    assert names("echo x >> guppi/services/voice.py") == ["voice.py"]
    assert names("cat >> tests/test_pipeline.py <<'E'\n# guppi/pipeline.py\nE") == ["test_pipeline.py"]
    assert names("git checkout -- guppi/pipeline.py") == ["pipeline.py"]


def test_an_edit_names_its_file():
    assert cue_hook.files_of({"tool_name": "Edit", "tool_input": {"file_path": "/x/guppi/pipeline.py"}}) == [
        "/x/guppi/pipeline.py"
    ]


# --- review 2026-11-25: heredoc forms and directories the first version missed ----------


def test_a_redirect_after_the_heredoc_marker_is_a_write():
    assert names("cat <<'EOF' > guppi/prompts/parse_items.txt\nneuer Text\nEOF") == ["parse_items.txt"]


def test_a_shell_command_after_the_heredoc_terminator_is_read_as_shell():
    command = "python3 - <<'EOF'\nprint(1)\nEOF\ncp x.txt guppi/prompts/parse_items.txt"
    assert names(command) == ["parse_items.txt"]


def test_a_copy_into_a_directory_writes_the_source_s_name_there():
    assert names("cp new/parse_items.txt guppi/prompts/") == ["parse_items.txt"]


def test_shift_operators_and_here_strings_are_no_heredoc():
    assert names("echo $((1 << 3)) > /dev/null") == []
    assert names("grep -c x <<< 'parse_items.txt'") == []


def test_the_body_of_a_heredoc_into_a_file_is_text_not_code():
    """`cat >> test.py <<'E'` writes the test file only, even when the text it
    appends contains Python that opens guppi/pipeline.py for writing."""
    command = "cat >> tests/test_x.py <<'E'\np='guppi/pipeline.py'\nopen(p,'w').write(s)\nE"
    assert names(command) == ["test_x.py"]

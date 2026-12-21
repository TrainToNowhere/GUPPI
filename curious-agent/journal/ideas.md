# Ideas

Not built yet. Roughly by how much they pull at me.

- ~~Near-synonym tags → merge suggestion~~ → built as E3, but for *spellings*, which turned out to be the real
  fragmentation. Co-occurring tags carry both names on the same entries and lose nothing.
- ~~Alias list~~ → E19, in the Themen tab rather than the settings.
- ~~Let go of a dormant topic~~ → built as E4. "Wake up" is left out on purpose: I could not say what it would *do*
  that a click into the search does not.
- ~~"What am I busy with?" without a model~~ → built as E2.
- ~~Focus in the MCP server~~ → built as E5.
- ~~Skip the repair round on slow local models?~~ → answered by data 2026-11-24: 0 repair rounds in the real captures
  since the logging; it barely runs any more (and since E55 only for purely new input).
- ~~Tell the two repairs apart~~ → E8. Revisit "skip the number repair on slow models" once the log has a few weeks
  of `number repair succeeded/failed (model …)` lines.
- ~~Skip the router by rule~~ → E53: ≥ 12 words + no veto word; a word-only rule failed 8/15 on a held-out set.
- **Daily log from what GUPPI already knows** (#1159 alternative): captured, done, moved, meetings — no screen watch.
  Waits for the user's choice in #1159.
- ~~Log the router's decision per capture~~ → done with E9 (`router decided new_items=… (model …)`). Was: cheap, and it is the
  ground truth E9 was missing to decide whether a rule may skip the router.
- **Tasks created outside the capture get no category** (105 on the real copy: editor, MCP, Android sync). The
  taxonomy could offer one from the title, or the editor could ask. Belongs to the capture owner's decision.
- ~~Appointments entered twice~~ → measured in E30: 0 cases. Dropped.
- ~~Bob's curiosity score for "Liegt herum"~~ (`novelty^1.5 · value / cost^0.5`, from `~/CuriousAgents`) → measured
  in E65 on the real data: 6 entries lie around, no pair shares a tag, one pair a category. The repetition it would
  prevent does not happen. Dropped; revisit only if the pile grows past a screen.
- ~~Do my cues disturb mid-session?~~ → E66: they did — the hook spoke at every shell command that *named* a cued
  file (426 in 23 sessions, about 94 % reads). It now speaks at writes only (held out: 3/3, 0/21 false). Still open:
  #1391 (`pipeline.py`) fires at every write to that file while it guards only two rules in it.

- **An empty decision is a lost sentence** (2026-11-27, parked when I changed topic). *E140: the "read it as a
  change" half is refuted (0 commands in 7 real cases); keeping it as a note: **rejected by the user 2026-12-02 ("weiterhin 'nichts angewandt'")** — a wall.* qwen3-coder-30b answers
  `items: [], changes_existing: false, asks_question: false` for 12 of 32 postponements ("Rechnung Müller erst
  nächste Woche"), the same in two rounds; the capture ends as "Nichts angewandt.". Idea: read an empty decision as
  a possible change — the rescue (NOTHING_MATCHED) already turns a change without a target into a new entry. A first
  try broke two tests that queue no parse_commands (test_capture_polish, test_worker_and_undo history). Measure with
  scratchpad-style `moves_dist.py` (move corpus, outcome move/new/mixed/none) before and after.
- ~~Calendar mirrors without a category~~ → built as E149 (`ics_category`, default Arbeit). Was (2026-12-02): 224 of 229 open appointments from outside the capture are
  the Outlook subscription (ICS) and carry no category, now that appointments have their own list (Urlaub, Freizeit,
  Arbeit, Arzt). A category per subscribed calendar (e.g. "Arbeit" for the work calendar) would file them all. The
  user's call: asked 2026-12-02.
- **Date-bound tests** (2026-12-02): two tests broke on 02.12. because their fixture lay in the past
  (`test_transfer`). Running the suite under a shifted clock (libfaketime, +1/+3/+12 months) would find the next
  ones before they break. Needs `faketime` installed — the user's yes first.
  *E181: an in-process shift (patching module names) does not work — SQLAlchemy's column defaults keep the real
  clock. Only faketime remains.*
- ~~Containerise GUPPI with Docker~~ (#1503) → assessed in E128 (core easy, colibri CPU-only without the NVIDIA
  toolkit, six desktop pass-throughs). **Rejected by the user 2026-12-01: "kein docker, idee verwerfen".** A wall,
  not a suggestion — do not reopen.

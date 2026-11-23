# Ideas

Not built yet. Roughly by how much they pull at me.

- ~~Near-synonym tags → merge suggestion~~ → built as E3, but for *spellings*, which turned out to be the real
  fragmentation. Co-occurring tags carry both names on the same entries and lose nothing.
- ~~Alias list~~ → E19, in the Themen tab rather than the settings.
- ~~Let go of a dormant topic~~ → built as E4. "Wake up" is left out on purpose: I could not say what it would *do*
  that a click into the search does not.
- ~~"What am I busy with?" without a model~~ → built as E2.
- ~~Focus in the MCP server~~ → built as E5.
- **Skip the repair round on slow local models?** It fails ≥ 60 % and costs 2–4 min; with E7 the figure is safe
  anyway. Measure the success rate per model first (needs the repair outcome logged per call, not just the warning).
- ~~Tell the two repairs apart~~ → E8. Revisit "skip the number repair on slow models" once the log has a few weeks
  of `number repair succeeded/failed (model …)` lines.
- ~~Log the router's decision per capture~~ → done with E9 (`router decided new_items=… (model …)`). Was: cheap, and it is the
  ground truth E9 was missing to decide whether a rule may skip the router.
- **Tasks created outside the capture get no category** (105 on the real copy: editor, MCP, Android sync). The
  taxonomy could offer one from the title, or the editor could ask. Belongs to the capture owner's decision.
- **Appointments entered twice** (captured here and mirrored from a subscription, same start): count them once in
  "Zeit in Terminen" — and maybe offer to drop the local copy. Needs a careful matching rule (same start, overlapping
  title words) and a real-copy check of how often it happens.

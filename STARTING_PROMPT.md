# Starting Prompt For A New AI Agent

You are continuing work on an open-source KiCad-to-ExpressPCB compatibility tool.

Project path:

```text
C:\Users\jackm\Documents\Kicad_to_ExpressPCB
```

Please read these files first:

```text
AGENTS.md
README.md
research/expresspcb_format_findings.md
research/progress_log.md
src/kicad_expresspcb/expresspcb/plus_format.py
src/kicad_expresspcb/expresspcb/plus_writer.py
tests/unit/test_plus_format.py
tests/unit/test_plus_writer.py
tests/integration/test_parser_and_convert.py
```

Context:

The project parses KiCad `.kicad_pcb` files into a neutral IR and supports fallback exports. Native ExpressPCB Plus `.rrb` output exists but is experimental and must stay behind `--experimental-native-output`. Classic `.pcb` output is not a writer target yet.

Current verified `.rrb` facts:

* `.rrb` is a 24-byte wrapper plus gzip-compressed UTF-8 text.
* The text contains settings and a tab-separated `[Data]` table.
* `Line` rows use `X`/`Y` for start and `Right`/`Bottom` for end.
* `Trace` rows reference `Point` rows through `StartId` and `EndId`.
* Board outline is `Polygon` with `Style=Outline` and `Layer=BoardEdge`.
* Native samples use `Group` rows heavily, and `RFprotoboard_Rev2_17nov22.rrb` includes nested groups.

Recent work:

* Added semantic `.rrb` parsing/model inspection.
* Added `inspect-rrb-links` plus richer `dump-rrb-model` output for trace-link summaries, per-type roles, nested groups, and missing `GroupId` targets.
* Built an experimental Plus writer for outline, pads/vias, traces, text, and simple graphics.
* Fixed `Line` serialization to use native `Right`/`Bottom` endpoint columns.
* Converted silkscreen polygons/rectangles to stroked `Line` outlines instead of filled `Polygon` rows.
* Omitted mirrored KiCad text with `KXP722_TEXT_OMITTED_MIRRORED` because ExpressPCB Plus mirrored text encoding is not verified.
* Rejected a false lead: bottom-side footprint coordinate mirroring made pad-to-track connectivity worse and was reverted.

Current active problem:

The dense board fixture renders openably in ExpressPCB Plus, but the native `.rrb` output is still not visually correct enough. The latest relevant generated files are:

```text
C:\Users\jackm\Documents\Codex\2026-07-23\this\tmp_rerender_stickhub_fix5\02_stickhub_smd_dense.rrb
C:\Users\jackm\Documents\Codex\2026-07-23\this\tmp_rerender_stickhub_fix5\silkscreen_only_fix5.rrb
```

ExpressPCB Plus is installed at:

```text
C:\Program Files (x86)\ExpressPCBPlus\ExpressPCBPlus.exe
```

Your immediate task:

1. Inspect the latest writer state and generated `fix5` files.
2. Use the corpus samples in `expresspcb_plus/` to compare native row semantics against generated row semantics.
3. Focus next on whether the remaining visual mismatch is footprint silkscreen detail, text semantics, grouping semantics, or trace/pad semantics.
4. Make small, evidence-backed writer changes only.
5. Add tests for any verified format finding.
6. Regenerate outputs and open them in ExpressPCB Plus for visual validation.

Important constraints:

* Do not claim native `.rrb` writing is production-ready.
* Do not invent `.rrb` field meanings without evidence.
* Keep fallback exports as the supported deliverable.
* Preserve diagnostics for omitted or approximated features.
* Do not reintroduce bottom-side footprint coordinate mirroring unless new evidence proves it is correct.

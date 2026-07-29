# Agent Handoff Notes

This project is an evidence-driven KiCad `.kicad_pcb` to ExpressPCB compatibility tool. The active native target is ExpressPCB Plus `.rrb`; ExpressPCB Classic `.pcb` remains research-only.

## Project Path

Use this as the project root:

```text
C:\Users\jackm\Documents\Kicad_to_ExpressPCB
```

The current Codex workspace may be elsewhere. Read and write the real project path above.

## Mission

The long-term goal is to convert KiCad PCB layouts into ExpressPCB-compatible outputs. The supported deliverable is still the fallback export set. Native `.rrb` writing is experimental and must stay behind `--experimental-native-output` until opened files are visually validated in ExpressPCB Plus.

Do not claim native output is production-ready. The writer can generate openable `.rrb` files, but some object semantics are still being discovered.

## Current Architecture

Important code:

* `src/kicad_expresspcb/kicad/parser.py`: KiCad S-expression parser.
* `src/kicad_expresspcb/ir/`: neutral board model.
* `src/kicad_expresspcb/expresspcb/plus_format.py`: ExpressPCB Plus `.rrb` reader/writer primitives.
* `src/kicad_expresspcb/expresspcb/plus_writer.py`: experimental KiCad IR to Plus `.rrb` writer.
* `src/kicad_expresspcb/expresspcb/netlist_writer.py`: supported fallback exports.
* `src/kicad_expresspcb/cli.py`: command entry point.
* `tools/format_probe/`: binary/text format research utilities.
* `research/`: evidence notes and corpus manifest.

Core CLI commands:

```powershell
$env:PYTHONPATH='src'
& 'C:\Users\jackm\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m kicad_expresspcb.cli inspect input.kicad_pcb
& 'C:\Users\jackm\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m kicad_expresspcb.cli validate input.kicad_pcb
& 'C:\Users\jackm\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m kicad_expresspcb.cli dump-ir input.kicad_pcb --output output\board.json
& 'C:\Users\jackm\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m kicad_expresspcb.cli convert input.kicad_pcb --output-dir output
& 'C:\Users\jackm\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m kicad_expresspcb.cli convert input.kicad_pcb --target expresspcb-plus --output-dir output --experimental-native-output
& 'C:\Users\jackm\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m kicad_expresspcb.cli inspect-rrb expresspcb_plus\jagcart.rrb
& 'C:\Users\jackm\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m kicad_expresspcb.cli inspect-rrb-links expresspcb_plus\jagcart.rrb
& 'C:\Users\jackm\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m kicad_expresspcb.cli dump-rrb-model expresspcb_plus\jagcart.rrb
```

`pytest` has not been installed in the available Python runtime. Use direct smoke scripts when needed, or install `pytest` if the environment allows it.

## Evidence Corpus

Use these folders as the canonical local corpus:

* `kicad/`: original real KiCad boards.
* `tests/fixtures/simple_board.kicad_pcb`: tiny synthetic parser/converter fixture.
* `tests/fixtures/kicad_corpus/01_ecc83_mixed_tht.kicad_pcb`: mixed through-hole board.
* `tests/fixtures/kicad_corpus/02_stickhub_smd_dense.kicad_pcb`: dense two-layer SMD board and current stress case.
* `tests/fixtures/kicad_corpus/03_microwave_complex_geometry.kicad_pcb`: sparse complex geometry case.
* `expresspcb_plus/jagcart.rrb`: native Plus sample with traces, points, pads, groups, lines, text, outline.
* `expresspcb_plus/RFprotoboard_Rev2_17nov22.rrb`: native Plus sample with many rectangles, pads/vias, groups, outline.
* `expresspcb_classic/*.pcb`: Classic binary research only.

Do not assume KiCad boards match ExpressPCB boards. The only same-name cross-format pair is `expresspcb_classic/jagcart.pcb` and `expresspcb_plus/jagcart.rrb`.

## Verified `.rrb` Facts

Current evidence supports these facts:

* `.rrb` is a 24-byte wrapper followed by gzip-compressed UTF-8 text.
* The gzip stream starts at offset `24`.
* The payload begins with `; ExpressPCB Plus printed circuit board`.
* The payload contains key/value settings followed by a tab-separated `[Data]` table.
* `Line` rows use `X`/`Y` for start and `Right`/`Bottom` for end. Do not serialize line endpoints through `Width`/`Height`.
* `Trace` rows link to `Point` rows through `StartId` and `EndId`.
* `Polygon` with `Style=Outline` and `Layer=BoardEdge` is used for board outline.
* Native samples use `Group` rows heavily for component-like pad groups.
* `RFprotoboard_Rev2_17nov22.rrb` also contains nested groups.
* The reader now reports group signatures, nested groups, trace-link summaries, and missing `GroupId` targets through `inspect-rrb-links` and `dump-rrb-model`.

## Current Experimental Writer Behavior

The Plus writer currently emits:

* Board outline as `Polygon/Outline/BoardEdge`.
* Vias and supported pads as `Pad`.
* Segment tracks as `Point` + `Trace`.
* Arc tracks as approximated `Point` + `Trace` chains.
* Circles/arcs as approximated `Line` chains where supported.
* Silkscreen polygons and rectangles as stroked `Line` outlines, not filled `Polygon` rows.
* Board/footprint text only when non-mirrored and mapped to verified layers.

Important conservative omissions:

* Paste-only pads are omitted with `KXP718_PAD_OMITTED_NON_COPPER`.
* Custom copper pads are approximated with `KXP719_PAD_SHAPE_APPROXIMATED`.
* Fab/comment/drawing/mask text is omitted with `KXP720_TEXT_OMITTED_DOCUMENTATION_LAYER`.
* Non-fabrication graphics are omitted with `KXP721_GRAPHIC_OMITTED_NONFAB_LAYER`.
* Mirrored text is omitted with `KXP722_TEXT_OMITTED_MIRRORED` because mirrored Plus text encoding is not verified.

## Recent Debugging Context

The dense fixture `02_stickhub_smd_dense.kicad_pcb` has been used as the active native writer stress case. Several visual renders were opened in ExpressPCB Plus.

Findings so far:

* The copper-only render is dense but broadly coherent.
* The silkscreen-only render exposed backwards bottom text.
* Mirrored KiCad text on `B.SilkS` was therefore omitted until Plus mirror encoding is known.
* A false lead was tested and reverted: mirroring bottom-side footprint-local coordinates made same-net pad-to-track matching worse. Do not reintroduce bottom footprint coordinate mirroring without stronger evidence.
* A real row-format bug was fixed: `Line` output now writes `Right`/`Bottom`, matching `jagcart.rrb`.

Recent generated files for visual inspection:

* `C:\Users\jackm\Documents\Codex\2026-07-23\this\tmp_rerender_stickhub_fix5\02_stickhub_smd_dense.rrb`
* `C:\Users\jackm\Documents\Codex\2026-07-23\this\tmp_rerender_stickhub_fix5\silkscreen_only_fix5.rrb`

ExpressPCB Plus is installed at:

```text
C:\Program Files (x86)\ExpressPCBPlus\ExpressPCBPlus.exe
```

The Start Menu shortcut used during debugging:

```text
C:\ProgramData\Microsoft\Windows\Start Menu\Programs\ExpressPCBPlus\ExpressPCBPlus Layout.lnk
```

## How To Continue

Recommended next route:

1. Open the latest `fix5` full and silkscreen-only outputs in ExpressPCB Plus.
2. Compare against the user screenshots and the KiCad original.
3. If silkscreen is still too busy, classify footprint graphics more carefully. Many KiCad footprint silkscreen `fp_poly` objects may be decorative/generated package detail and may not belong in Plus output.
4. If copper is wrong, inspect `Pad`, `Trace`, and `Point` semantics against `jagcart.rrb`.
5. Investigate `Group` rows for component-like pad groups. The native sample corpus uses groups; generated output currently does not.
6. Add tests for every format finding before relying on it in the writer.
7. Keep native `.rrb` output experimental until files are visually validated in ExpressPCB Plus.

## Important Rules For Future Agents

* Work from empirical evidence in the sample corpus.
* Do not invent `.rrb` fields.
* Keep native writer changes conservative and diagnostic-heavy.
* Prefer omitting unsupported features with explicit diagnostics over generating plausible but unverified geometry.
* Keep fallback exports working; they are the supported output.
* Do not undo user changes or unrelated generated files.
* Use `apply_patch` for manual edits.
* Use `rg` for search.
* If running GUI apps or touching paths outside the active workspace, request escalation when required by the environment.

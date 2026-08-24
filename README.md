# KiCad To ExpressPCB

Open-source compatibility tooling for converting KiCad `.kicad_pcb` layouts into ExpressPCB-compatible artifacts.

The project is deliberately evidence-driven. Fallback exports are the supported path today. Native ExpressPCB Plus `.rrb` writing is present but experimental and still being validated against real ExpressPCB Plus files and visual renders in the installed application.

## Current Status

Working today:

* KiCad `.kicad_pcb` parsing into a neutral intermediate representation.
* Board inspection and validation commands.
* JSON IR export.
* Fallback ExpressPCB-style netlist export.
* Placement, track, via, and board-outline fallback exports.
* Markdown and JSON conversion reports.
* Format-probe utilities for Classic `.pcb` and Plus `.rrb` research.
* ExpressPCB Plus `.rrb` reading and model inspection.
* Experimental ExpressPCB Plus `.rrb` writing behind an explicit flag.

Not supported as production output yet:

* Verified native ExpressPCB Plus `.rrb` generation.
* ExpressPCB Classic `.pcb` writing.
* Manufacturing without manual inspection in KiCad and ExpressPCB Plus.

## Repository Layout

```text
src/kicad_expresspcb/
  cli.py                         Command-line interface
  kicad/                         KiCad parser
  ir/                            Neutral board model and validation
  expresspcb/netlist_writer.py   Supported fallback output writer
  expresspcb/plus_format.py      ExpressPCB Plus .rrb reader/writer primitives
  expresspcb/plus_writer.py      Experimental native Plus .rrb writer
  reports/                       Conversion report generation
tools/format_probe/              Research utilities
research/                        Corpus notes and format findings
tests/                           Unit, integration, and fixture corpus tests
```

## Installation

From the project root:

```powershell
python -m pip install -e .
```

If the local `python` launcher is not available, the bundled Codex runtime used during development was:

```powershell
& 'C:\Users\jackm\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m pip install -e .
```

## Commands

Simplest native `.rrb` conversion flow:

```powershell
kicad-expresspcb convert-pcb path\to\board.kicad_pcb
kicad-expresspcb convert-pcb path\to\kicad-project-folder
```

You can also omit the subcommand entirely and pass the KiCad board or project folder directly:

```powershell
kicad-expresspcb path\to\board.kicad_pcb
kicad-expresspcb path\to\kicad-project-folder --output converted_board.rrb
```

That user-facing path always targets experimental ExpressPCB Plus output.

Default project-out behavior:

* auto-resolve the KiCad board from a project folder or `.kicad_pro`
* create a clean output bundle folder named like `my_board_expresspcb`
* write the native `.rrb` file inside that folder
* keep the reports and manifest alongside the board output

The output bundle contains:

* the `.rrb` file
* `conversion_report.json`
* `conversion_report.md`
* `project_manifest.json`
* `conversion.log`

Examples:

```powershell
kicad-expresspcb convert-pcb C:\boards\my_amp
kicad-expresspcb convert-pcb C:\boards\my_amp --output-dir C:\exports
```

The second example creates a bundle like:

```text
C:\exports\my_amp_expresspcb\
  my_amp.rrb
  conversion_report.json
  conversion_report.md
  project_manifest.json
  conversion.log
```

## GUI

There is now a small Windows GUI for the same workflow.

Installed entry point:

```powershell
kicad-expresspcb-gui
```

Source-tree launcher:

```text
launch_kicad_expresspcb_gui.pyw
```

The GUI supports:

* input project folder or `.kicad_pcb`
* output root folder selection
* one-click conversion
* live log output
* diagnostics summary
* opening the generated output bundle folder
* optional inclusion of KiCad Fab-layer labels

On Windows, you can also drag a KiCad project folder or `.kicad_pcb` onto `launch_kicad_expresspcb_gui.pyw` to pre-load it into the app window.

## Portable Desktop Application

### Windows

The Windows release target is a portable ZIP. Extract it and run
`KiCad-to-ExpressPCB.exe`; Python and KiCad are not required for conversion.
ExpressPCB Plus is not included. If it is installed normally, the GUI enables
an **Open in ExpressPCB Plus** button after conversion; otherwise open the
generated `.rrb` file manually.

To build the portable ZIP from a source checkout, run:

```powershell
./tools/build_portable.ps1
```

The script installs a pinned PyInstaller version only for the build, creates the portable
folder under `dist/`, and writes `dist/KiCad-to-ExpressPCB-portable.zip`.
`requirements.txt` intentionally has no packages because runtime code uses
only the Python standard library.

### Debian/Linux

The portable Linux build targets Debian 12 (Bookworm) x86_64 and should also
work on compatible newer Debian-based systems. It does not require KiCad or
Python on the destination system. Build it on Debian 12 or from the provided
CI workflow. The script creates an isolated build virtual environment; install
`python3-venv` first only if your Debian Python does not provide `venv`:

```bash
bash ./tools/build_portable_linux.sh
```

Extract `dist/KiCad-to-ExpressPCB-linux-x86_64.tar.gz` and run
`KiCad-to-ExpressPCB-linux-x86_64/KiCad-to-ExpressPCB-linux-x86_64`.
The GUI opens output folders with `xdg-open`. ExpressPCB Plus is Windows-only,
so Linux users copy the generated `.rrb` to a Windows machine for inspection.

Installed entry point:

```powershell
kicad-expresspcb inspect input.kicad_pcb
kicad-expresspcb validate input.kicad_pcb
kicad-expresspcb dump-ir input.kicad_pcb --output output\board.json
kicad-expresspcb convert input.kicad_pcb --output-dir output
kicad-expresspcb convert-pcb input.kicad_pcb --output output\board.rrb
kicad-expresspcb convert-pcb input.kicad_pcb --include-fab-text
kicad-expresspcb probe-format --inventory expresspcb_plus\jagcart.rrb
kicad-expresspcb inspect-rrb expresspcb_plus\jagcart.rrb
kicad-expresspcb inspect-rrb-links expresspcb_plus\jagcart.rrb
kicad-expresspcb dump-rrb-model expresspcb_plus\jagcart.rrb
```

Direct source-tree invocation:

```powershell
$env:PYTHONPATH='src'
& 'C:\Users\jackm\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -m kicad_expresspcb.cli inspect input.kicad_pcb
```

Experimental native Plus output:

```powershell
kicad-expresspcb convert input.kicad_pcb --target expresspcb-plus --output-dir output --experimental-native-output
kicad-expresspcb convert-pcb input.kicad_pcb --output output\board.rrb
```

The low-level `convert` command keeps the explicit `--experimental-native-output` flag on purpose. The higher-level `convert-pcb` command is the user-friendly shortcut that opts into the same experimental writer for you.

## Supported Fallback Output

Default conversion writes the safer fallback artifact set:

* ExpressPCB-style netlist.
* Placement CSV.
* Tracks CSV.
* Vias CSV.
* Board outline export.
* JSON IR.
* Markdown and JSON reports.

Fallback output is deterministic and report-driven. Unsupported or lossy features should appear in diagnostics.

## Regression Coverage

The native-writer regression suite uses the real ECC83 and StickHub boards to verify deterministic `.rrb` bytes and the supported object families: board outline, pads, vias, tracks, copper fills, silkscreen/text, and custom-pad anchors plus polygons. It complements, but does not replace, opening generated files in ExpressPCB Plus for visual inspection.

## Experimental `.rrb` Writer

The ExpressPCB Plus writer currently handles a verified subset:

* Board outline as `Polygon` / `Outline` / `BoardEdge`.
* Vias and supported pads as `Pad`.
* Segment tracks as `Point` + `Trace`.
* Arc tracks as approximated `Point` + `Trace` chains.
* Circles and arcs as approximated line chains where supported.
* Silkscreen polygons and rectangles, including filled artwork, as native solid shapes or stroked `Line` outlines.
* Non-mirrored text on verified layers.

Conservative current behavior:

* Paste-only pads are omitted.
* Custom copper pads composed solely of filled KiCad polygon, circle, and rectangle primitives, plus positive-width line and arc primitives, are preserved using native copper polygons and lines. Other custom-pad primitive families are approximated by bounding size and reported.
* KiCad plated slots have no verified ExpressPCB Plus native equivalent. The converter retains the copper pad but reduces the drill to its slot width as a round hole, reports `KXP737_SLOT_DRILL_APPROXIMATED`, and rejects the conversion in strict mode. Review or redesign slot-dependent footprints before manufacturing.
* Non-plated mounting holes and slots are omitted rather than being incorrectly emitted as plated copper pads.
* Plated slots are emitted as round drills of the slot's minor dimension and flagged as lossy; strict mode rejects them.
* ExpressPCB's published manufacturing matrix lists internal slots and cutouts as unsupported, so slot geometry is not a viable native target for manufacturing output.
* Fab-layer labels are omitted by default to avoid clutter; pass `--include-fab-text` or enable the GUI option to include them.
* Documentation, drawing, comment, and mask-layer text/graphics are omitted.
* Mirrored text is omitted because its ExpressPCB Plus encoding is not verified.
* KiCad copper zones use the default safe fill mode: preserve KiCad's already-filled copper geometry as explicit ExpressPCB copper shapes instead of re-creating them as live ExpressPCB auto-pours.

Why this is the default right now:

* it preserves KiCad thermal relief geometry more faithfully on import
* it avoids ExpressPCB re-solving the pour and breaking visually-correct same-net thermal connections
* it is the safer mode for project-in / project-out conversion, even though the result is less editable as a native ExpressPCB live pour

## Verified `.rrb` Findings

Current local evidence shows:

* ExpressPCB Plus `.rrb` files have a 24-byte wrapper.
* A gzip payload starts at offset `24`.
* The decompressed text begins with `; ExpressPCB Plus printed circuit board`.
* The text contains key/value settings and a tab-separated `[Data]` table.
* Native `Line` rows use `X`/`Y` for start and `Right`/`Bottom` for end.
* Native `Trace` rows reference `Point` rows with `StartId` and `EndId`.
* Board outlines are represented as `Polygon` rows with `Style=Outline`.
* Native samples use `Group` rows heavily, including nested groups in `RFprotoboard_Rev2_17nov22.rrb`.
* The reader can now summarize trace links, grouped row families, nested groups, and missing `GroupId` targets through `inspect-rrb-links`.

See [research/expresspcb_format_findings.md](research/expresspcb_format_findings.md) for the running evidence log.

## Corpus

Current research corpus:

```text
kicad/
expresspcb_classic/
expresspcb_plus/
tests/fixtures/simple_board.kicad_pcb
tests/fixtures/kicad_corpus/
```

Important fixture boards:

* `tests/fixtures/kicad_corpus/01_ecc83_mixed_tht.kicad_pcb`
* `tests/fixtures/kicad_corpus/02_stickhub_smd_dense.kicad_pcb`
* `tests/fixtures/kicad_corpus/03_microwave_complex_geometry.kicad_pcb`

Important ExpressPCB Plus samples:

* `expresspcb_plus/jagcart.rrb`
* `expresspcb_plus/RFprotoboard_Rev2_17nov22.rrb`

Do not assume any KiCad board matches an ExpressPCB board. The only known same-name cross-format pair is `jagcart.pcb` and `jagcart.rrb`.

## Tests

Preferred:

```powershell
pytest
```

During development, `pytest` was not installed in the available Python runtime, so focused smoke scripts were used with:

```powershell
$env:PYTHONPATH='src'
& 'C:\Users\jackm\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' -c "..."
```

If you install `pytest`, run at least:

```powershell
pytest tests\unit tests\integration
```

## Handoff

Future agents should start with [AGENTS.md](AGENTS.md). A ready-to-use continuation prompt is in [STARTING_PROMPT.md](STARTING_PROMPT.md).

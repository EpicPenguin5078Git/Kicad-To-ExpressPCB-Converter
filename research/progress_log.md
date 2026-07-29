# Progress Log

## 2026-07-23

* Inspected the attached project brief.
* Verified that `C:\Users\jackm\Documents\Kicad_to_ExpressPCB` started empty.
* Confirmed `ExpressPCBPlus 3.2.1.0` is installed in `C:\Program Files (x86)\ExpressPCBPlus\`.
* Created the initial project layout, research docs, and implementation scaffolding.
* Implemented the parser, neutral IR, fallback exporters, CLI, reports, and format-probe utilities.
* `pytest` could not be executed because it is not installed in either available local Python runtime.
* Ran a bundled-Python smoke test against the included fixture and verified successful fallback conversion output to `C:\tmp\kxp-smoke`.
* Discovered and indexed the real sample corpus in `kicad/`, `expresspcb_classic/`, and `expresspcb_plus/`.
* Extended the probe utilities with inventory, richer diff reporting, integer-width scanning, and corpus reporting.
* Reduced false unsupported-node noise for older KiCad boards by recognizing `host`, `page`, `net_class`, `generator_version`, and `embedded_fonts`.
* Added sample-driven integration coverage targets for the real KiCad boards and refreshed the research findings to reflect the actual corpus.
* Verified that both local `.rrb` samples use a 24-byte wrapper followed by a gzip payload at offset `24`.
* Verified that the decompressed `.rrb` payload is structured text with settings and a tab-separated `[Data]` table.
* Added an executable `.rrb` parser and `inspect-rrb` command so Plus-format reverse engineering is now code-backed, not just documented.

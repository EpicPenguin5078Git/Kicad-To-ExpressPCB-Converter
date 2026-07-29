# Architecture

The converter is split into:

* `kicad.sexpr`: S-expression tokenization and parsing.
* `kicad.parser`: KiCad board parser producing a neutral IR.
* `ir.*`: target-independent board and geometry models.
* `transforms.*`: coordinate and layer mapping logic.
* `expresspcb.*`: fallback writers and experimental native backends.
* `reports.*`: Markdown and JSON conversion reporting.
* `tools/format_probe`: reusable file-analysis utilities for `.pcb` and `.rrb` research.

The first implementation pass prefers honest fallback exports over speculative native file generation.

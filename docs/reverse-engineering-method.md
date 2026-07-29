# Reverse Engineering Method

The project uses interoperability-oriented analysis of user-created board files only.

Method:

1. Inventory all available sample `.pcb` and `.rrb` files.
2. Capture file hashes, headers, strings, numeric candidates, and structured diff ranges.
3. Produce minimal one-change-at-a-time boards.
4. Compare changed files with the reusable probes in `tools/format_probe`.
5. Record confidence levels and unanswered questions before implementing any writer logic.

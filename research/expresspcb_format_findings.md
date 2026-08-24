# ExpressPCB Format Findings

Date: 2026-07-28

## Target product

* Product observed on this machine: `ExpressPCBPlus`
* Version observed: `3.2.1.0`
* Preferred target extension: `.rrb`

## Current evidence

Confidence levels use `high`, `medium`, `low`, or `unknown`.

* Product installation exists: high.
* Product CLI entry point on `PATH`: low confidence for absence; direct `where.exe` lookup did not find one.
* Classic `.pcb` files in the sample corpus share a common 16-byte prefix starting with `c7 b9 30 01`: high.
* Plus `.rrb` files are available for direct comparison: high.
* Both sample `.rrb` files contain a 24-byte wrapper header followed by a gzip stream starting at offset `24` (`0x18`): high.
* Both sample `.rrb` files decompress into UTF-8 text beginning with `; ExpressPCB Plus printed circuit board`: high.
* The decompressed `.rrb` payload contains key/value settings followed by a tab-separated `[Data]` table: high.
* Controlled local fill probe `fill_test_01_top_pour.rrb` differs from `fill_test_00_empty.rrb` by exactly one additional `Rectangle` row on `TopCopper`: high.
* Controlled local fill probe `fill_test_04_top_polygon_pour.rrb` differs from `fill_test_00_empty.rrb` by exactly one additional `Polygon` row with `Style=FillClearance` on `TopCopper`: high.
* Controlled local fill probe `fill_test_05_top_polygon_pour_with_void.rrb` adds a `Polygon` row with `Style=FillKeepOut` on `TopCopper`: high.
* Controlled local probe `fill_pad_probe_08_bottom_polygon_square_all_layers_top_square.rrb` re-parses cleanly through the local `.rrb` reader but fails to open in ExpressPCB Plus 3.2.1.0, while nearby probes `07`, `09`, and `10` open: medium.
* The only semantic delta between probes `07` and `08` is `Pad.Style`: round through-hole (`""`) versus `SquareWithHole`: medium.
* Fresh local native output for `ecc83-pp_v2` contains a bottom `Polygon` `FillClearance` zone and `SquareWithHole` pads, but does not contain overlapping `TopCopper` rectangles on those pads; the current writer does not appear to emit the exact failing probe-08 combination: medium.
* The current local corpus contains no verified dedicated `Pour` row type: medium.
* `RFprotoboard_Rev2_17nov22.rrb` contains `Rectangle` rows with `Style=FillClearance` on `BottomCopper`: medium.
* Classic `.pcb` sample files do not match ZIP, gzip, SQLite, XML, or JSON signatures: high.
* Classic `.pcb` sample files appear to be opaque structured binary rather than plain text: high.
* `jagcart.pcb` and `jagcart.rrb` provide a same-name cross-format comparison pair: medium.
* Classic `.pcb` file container type, byte order, checksums, coordinate units, and object encoding remain unverified: unknown.

## Current conclusion

Initial empirical observations from the sample corpus:

* ExpressPCB Classic `.pcb` files appear to be opaque binary files with a stable leading signature across the corpus.
* ExpressPCB Plus `.rrb` files are not opaque binary throughout; they are a small binary wrapper around a gzip-compressed text representation.
* The verified `.rrb` wrapper header in the current samples is 24 bytes long and begins with `c0 da 00 00 04 00 00 00`.
* The verified `.rrb` text payload includes application settings such as `ApplicationVersion`, `FileVersion`, solder-mask flags, clearances, and a `[Data]` table describing board objects.
* A simple native copper pour in ExpressPCB Plus can be represented as a `Rectangle` on `TopCopper`; no extra dedicated pour row was present in the first controlled fill probe.
* A simple native polygon copper pour in ExpressPCB Plus can be represented as a `Polygon` on `TopCopper` with `Style=FillClearance`.
* A polygonal exclusion inside that pour can be represented as a `Polygon` on `TopCopper` with `Style=FillKeepOut`.
* Local ExpressPCB Plus validation on 2026-08-23 confirmed that plain `Rectangle` and `Polygon` rows on `TopSilkscreen` render as solid silkscreen artwork: high.
* The current `.rrb` corpus contains no verified pad style or field capable of encoding an oblong/slotted hole: medium. The observed pad styles are generic round holes, `SquareWithHole`, SMD `Rectangular`/`Elliptical`, and `Via`.
* ExpressPCB's published manufacturing service matrix lists `Internal Slots and Cutouts` as unsupported: high. This explains the lack of slot evidence and means slot reproduction is not an appropriate native-writer goal for manufacturing output. Source: https://expresspcb.com/wp-content/uploads/2020/12/ExpressPCB-Service-Matrix-12-7-2016.pdf
* Local and visual ExpressPCB Plus validation of `02_stickhub_smd_dense.kicad_pcb` confirmed that raw `Polygon` rows on `BottomCopper`, combined with the custom pad's rectangular anchor, reproduce KiCad custom-pad geometry. Its two custom pads produced two anchors and five native copper polygons: high. Filled KiCad `gr_circle` and `gr_rect` custom-pad primitives are approximated to closed native copper polygons using the same proven representation; the downloaded `USBload3.kicad_pcb` fixture provides the regression corpus for circles.
* Visual validation of `validation_custom_pads/arc_line_custom_pad_probe.rrb` confirmed that positive-width custom-pad `gr_line` primitives render as copper `Line` objects and that `gr_arc` primitives tessellated into 24 copper lines render as a continuous curved copper path. The isolated probe used a circular anchor, a filled rectangle, a line, and a semicircular arc: high. Unknown or malformed custom-pad primitive sets remain all-or-nothing bounding-box fallbacks.
* Plated slot research found no `.rrb` slot field in the local corpus: Pad rows contain only `HoleDiameter`. ExpressPCB's published service matrix lists no internal slot support, so KiCad slots remain an explicit round-hole approximation rather than a speculative native encoding: high. Strict conversion rejects this loss through `KXP737_SLOT_DRILL_APPROXIMATED`.
* The native sample corpus suggests that fill exclusions may be represented using ordinary geometry with clearance-oriented styles such as `FillClearance`, rather than a standalone semantic pour object.
* ExpressPCB Plus appears to reject at least one syntactically valid object combination involving a bottom `Polygon` pour, an all-layer `SquareWithHole` pad, and an overlapping `TopCopper` square, so app-open validation remains necessary in addition to local round-trip parsing.
* Until a controlled ExpressPCB Plus slot-hole sample establishes an encoding, the converter must not claim slot fidelity. It omits non-plated holes to prevent accidental copper pads and marks plated slots as round-drill approximations.
* The three Classic samples vary substantially in size and content, but share a common header family.
* The `jagcart` Classic/Plus pair differs throughout most of the file, which suggests either a significantly different container structure or a broad re-encoding rather than a small wrapper change.
* A Plus `.rrb` reader is now justified; a native `.rrb` writer is still not justified until row-level object semantics are validated against controlled examples.

## Sample corpus

Classic `.pcb`:

* `9-MHz_IF_Filter_Board_Final.pcb`
* `camera-remote-shutter.pcb`
* `jagcart.pcb`

Plus `.rrb`:

* `jagcart.rrb`
* `RFprotoboard_Rev2_17nov22.rrb`
* `tests/fixtures/expresspcb_plus_fill_probe/fill_test_00_empty.rrb`
* `tests/fixtures/expresspcb_plus_fill_probe/fill_test_01_top_pour.rrb`
* `tests/fixtures/expresspcb_plus_fill_probe/fill_test_04_top_polygon_pour.rrb`
* `tests/fixtures/expresspcb_plus_fill_probe/fill_test_05_top_polygon_pour_with_void.rrb`

Cross-format pair:

* `jagcart.pcb`
* `jagcart.rrb`

## Immediate next research actions

* Categorize `[Data]` row types across both `.rrb` samples.
* Map row fields to concrete board objects by comparing `.rrb` text rows with what ExpressPCB Plus displays.
* Determine which settings and row columns are required versus optional for a minimal openable `.rrb`.
* Avoid native serialization beyond read-only `.rrb` parsing until at least one object family has a verified encoding hypothesis.

## Unanswered questions

* Is `.pcb` still supported by the installed product?
* What executable can open sample boards directly?
* Are netlists documented well enough to support import-driven workflows?
* Which `[Data]` `Type` and `Style` combinations correspond to each visible board object in ExpressPCB Plus?
* Are fill voids encoded as `Rectangle` rows with `Style=FillClearance`, polygonal clearance objects, or some higher-level construct?

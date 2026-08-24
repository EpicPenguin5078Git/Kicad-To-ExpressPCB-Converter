# ExpressPCB Plus Fill Probe

This folder contains tiny controlled `.rrb` files used to reverse engineer native ExpressPCB Plus copper fill behavior.

Current files:

* `fill_test_00_empty.rrb`
* `fill_test_01_top_pour.rrb`
* `fill_test_02_top_pour_with_void.rrb`
* `fill_test_04_top_polygon_pour.rrb`
* `fill_test_05_top_polygon_pour_with_void.rrb`
* `fill_pad_probe_01_bottom_polygon_round_all_layers.rrb`
* `fill_pad_probe_02_bottom_polygon_square_all_layers.rrb`
* `fill_pad_probe_03_bottom_polygon_round_bottom_only.rrb`
* `fill_pad_probe_04_bottom_rectangle_round_all_layers.rrb`
* `fill_pad_probe_05_bottom_rectangle_square_all_layers.rrb`
* `fill_pad_probe_06_bottom_rectangle_round_bottom_only.rrb`
* `fill_pad_probe_07_bottom_polygon_round_all_layers_top_square.rrb`
* `fill_pad_probe_08_bottom_polygon_square_all_layers_top_square.rrb`
* `fill_pad_probe_09_bottom_rectangle_round_all_layers_top_square.rrb`
* `fill_pad_probe_10_bottom_rectangle_square_all_layers_top_square.rrb`
* `fill_pad_probe_11_ecc83_c1_gnd_round_actual_fill.rrb`
* `fill_pad_probe_12_ecc83_p1_gnd_square_actual_fill.rrb`
* `silkscreen_fill_probe_01_rectangle.rrb`
* `silkscreen_fill_probe_02_triangle.rrb`

Current verified observations:

* `fill_test_01_top_pour.rrb` adds one `Rectangle` object on `TopCopper` with `Style=FillClearance`.
* `fill_test_04_top_polygon_pour.rrb` adds one `Polygon` object on `TopCopper` with `Style=FillClearance`.
* `fill_test_05_top_polygon_pour_with_void.rrb` adds a second `Polygon` object on `TopCopper` with `Style=FillKeepOut`.

Current pad-in-pour hypothesis batch:

* probes `01` and `04` use the same round through-hole encoding the native writer currently emits for all-layer circular pads: empty `Style`, empty `Layer`, non-empty `HoleDiameter`
* probes `02` and `05` use the same square through-hole encoding the native writer currently emits for all-layer rectangular pads: `Style=SquareWithHole`, empty `Layer`
* probes `03` and `06` test a bottom-only drilled pad encoding: `Style=Elliptical`, `Layer=BottomCopper`
* probes `01-03` use polygon pours; probes `04-06` use rectangle pours
* probes `07-10` add a deliberate `TopCopper` square over the plated hole to mimic the ECC83 visual symptom where a top-layer square appears inside a bottom-layer ground pour
* local ExpressPCB Plus validation on 2026-07-29 showed that probes `07`, `09`, and `10` open successfully, while probe `08` fails to open even though it re-parses cleanly through the local `.rrb` reader
* the only semantic difference between `07` and `08` is the pad row style: `07` uses an all-layer round plated hole (`Style=""`), while `08` uses `Style=SquareWithHole`
* current fresh converter output for `ecc83-pp_v2` does not emit the exact `08` combination; it contains a bottom `Polygon` `FillClearance` zone and `SquareWithHole` pads, but no overlapping `TopCopper` rectangles on those pads
* probes `11` and `12` are exact `ecc83-pp_v2` source-derived contact probes: they use the real emitted bottom `GND` fill polygon plus one translated real pad case each
* probe `11` targets `C1.2` (`Style=""`, circular all-layer through-hole)
* probe `12` targets `P1.1` (`Style=SquareWithHole`, square all-layer through-hole)

Silkscreen fill probes:

* `silkscreen_fill_probe_01_rectangle.rrb` tests a plain `Rectangle` on `TopSilkscreen`.
* `silkscreen_fill_probe_02_triangle.rrb` tests a plain `Polygon` on `TopSilkscreen`.
* These files must be visually checked before arbitrary filled KiCad silkscreen polygons are emitted by the converter.

Generation command:

```powershell
$env:PYTHONPATH='src'
& 'C:\Users\jackm\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' tools\format_probe\generate_fill_pad_probes.py
& 'C:\Users\jackm\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe' tools\format_probe\generate_ecc83_contact_probes.py
```

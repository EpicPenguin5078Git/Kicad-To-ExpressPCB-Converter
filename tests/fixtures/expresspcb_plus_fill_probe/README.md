# ExpressPCB Plus Fill Probe

This folder contains tiny controlled `.rrb` files used to reverse engineer native ExpressPCB Plus copper fill behavior.

Current files:

* `fill_test_00_empty.rrb`
* `fill_test_01_top_pour.rrb`

Current verified observation:

* The difference between the empty board and the simple top-pour board is one additional `Rectangle` object on `TopCopper`.

Next desired probes:

* `fill_test_02_top_pour_with_void.rrb`
* `fill_test_03_bottom_pour.rrb`

# Input Inventory

Date: 2026-07-23
Project path: `C:\Users\jackm\Documents\Kicad_to_ExpressPCB`

## Repository inventory

The repository now contains three canonical sample folders:

* `kicad/`
* `expresspcb_classic/`
* `expresspcb_plus/`

## Sample-file search results

Items searched for in the repository:

* `.kicad_pcb`
* ExpressPCB Classic `.pcb`
* ExpressPCB Plus `.rrb`
* netlists
* screenshots and exported images
* PDFs
* Markdown and text notes

Result: matching files are present and now serve as the v1 corpus.

### KiCad corpus

* `kicad/ecc83-pp_v2.kicad_pcb`
* `kicad/JLCPCB_kicad5_template.kicad_pcb`
* `tests/fixtures/simple_board.kicad_pcb`

### ExpressPCB Classic corpus

* `expresspcb_classic/9-MHz_IF_Filter_Board_Final.pcb`
* `expresspcb_classic/camera-remote-shutter.pcb`
* `expresspcb_classic/jagcart.pcb`

### ExpressPCB Plus corpus

* `expresspcb_plus/jagcart.rrb`
* `expresspcb_plus/RFprotoboard_Rev2_17nov22.rrb`

### Pairing strategy

Assume separate corpora for now, except:

* `expresspcb_classic/jagcart.pcb`
* `expresspcb_plus/jagcart.rrb`

These are treated as a cross-format same-name comparison pair.

## ExpressPCB environment

Observed installed software:

* `ExpressPCBPlus 3.2.1.0`
* Install location: `C:\Program Files (x86)\ExpressPCBPlus\`

Observed command-line state:

* no `ExpressPCB.exe` binary resolved on `PATH`;
* no `expresspcbplus.exe` binary resolved on `PATH`;
* GUI automation or direct executable discovery remains a follow-up task.

## Remaining gaps

To validate native `.pcb` or `.rrb` writing safely, the project still needs:

* controlled one-change-at-a-time ExpressPCB files;
* evidence about which record regions correspond to specific board objects;
* an executable validation path for opening generated files in ExpressPCB.

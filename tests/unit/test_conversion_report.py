from kicad_expresspcb.reports.conversion_report import render_markdown


def test_render_markdown_surfaces_zone_analysis_as_readable_section():
    payload = {
        "source_filename": "demo.kicad_pcb",
        "source_sha256": "abc123",
        "source_host": "example-host",
        "source_kicad_version": "20241229",
        "source_generator": "pcbnew",
        "source_generator_version": "9.0",
        "source_page": "A4",
        "target_application": "expresspcb-plus",
        "counts": {
            "layers": 2,
            "nets": 1,
            "net_classes": 1,
            "footprints": 1,
            "pads": 2,
            "footprint_texts": 0,
            "footprint_graphics": 0,
            "tracks": 1,
            "vias": 0,
            "graphics": 0,
            "zones": 1,
            "unsupported": 0,
        },
        "diagnostics": [],
        "unsupported_objects": [],
        "writer_manifest": {
            "target": "expresspcb-plus",
            "roundtrip_row_count": 42,
            "zone_fill_mode": "safe_preserve_kicad_filled_geometry",
            "zone_analysis": [
                {
                    "zone_id": "zone-1",
                    "layer": "B.Cu",
                    "net_name": "GND",
                    "filled_polygon_count": 1,
                    "same_net_track_count": 1,
                    "same_net_pad_count": 2,
                    "partial_contact_pad_count": 2,
                    "no_contact_pad_count": 0,
                    "pad_contacts_preview": [
                        {
                            "footprint": "R1",
                            "pad_number": "2",
                            "contact_status": "partial",
                            "sample_hit_count": 4,
                            "sample_count": 8,
                        }
                    ],
                }
            ],
        },
    }

    markdown = render_markdown(payload)

    assert "## Zone Analysis" in markdown
    assert "B.Cu zone `zone-1` on net `GND`" in markdown
    assert "2 partial-contact pad(s), 0 no-contact pad(s)" in markdown
    assert "pad `R1.2` [partial] 4/8 fill-contact samples" in markdown
    assert "* target: `expresspcb-plus`" in markdown
    assert "* zone_fill_mode: `safe_preserve_kicad_filled_geometry`" in markdown
    assert "zone_analysis" not in markdown

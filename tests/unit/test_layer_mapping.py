from kicad_expresspcb.transforms.layer_mapping import classify_layer


def test_known_and_unknown_layers():
    assert classify_layer("F.Cu")[0] == "directly_supported"
    assert classify_layer("In1.Cu")[0] == "omitted_with_warning"

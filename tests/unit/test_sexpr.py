from kicad_expresspcb.kicad.sexpr import Atom, atom_text, parse, tokenize


def test_tokenize_and_parse_string_atoms():
    tokens = tokenize('(root (name "hello world"))')
    assert '"hello world"' in tokens
    root = parse('(root (name "hello world"))')
    assert atom_text(root[0]) == "root"
    assert isinstance(root[1][0], Atom)

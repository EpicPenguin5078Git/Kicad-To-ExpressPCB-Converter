from __future__ import annotations

from dataclasses import dataclass


@dataclass(slots=True)
class Atom:
    value: str


SExpr = list["SExpr | Atom"]


def tokenize(text: str) -> list[str]:
    tokens: list[str] = []
    current: list[str] = []
    in_string = False
    escape = False
    for char in text:
        if in_string:
            current.append(char)
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                tokens.append("".join(current))
                current.clear()
                in_string = False
            continue
        if char == '"':
            if current:
                tokens.append("".join(current))
                current.clear()
            current.append(char)
            in_string = True
            continue
        if char in ("(", ")"):
            if current:
                tokens.append("".join(current))
                current.clear()
            tokens.append(char)
            continue
        if char.isspace():
            if current:
                tokens.append("".join(current))
                current.clear()
            continue
        current.append(char)
    if current:
        tokens.append("".join(current))
    return tokens


def parse(text: str) -> SExpr:
    tokens = tokenize(text)
    root: SExpr = []
    stack: list[SExpr] = [root]
    for token in tokens:
        if token == "(":
            node: SExpr = []
            stack[-1].append(node)
            stack.append(node)
        elif token == ")":
            if len(stack) == 1:
                raise ValueError("unexpected closing parenthesis")
            stack.pop()
        else:
            stack[-1].append(Atom(token))
    if len(stack) != 1:
        raise ValueError("unclosed parenthesis in S-expression")
    if len(root) != 1 or not isinstance(root[0], list):
        raise ValueError("expected one top-level form")
    return root[0]


def atom_text(atom: Atom) -> str:
    if atom.value.startswith('"') and atom.value.endswith('"'):
        return atom.value[1:-1].replace('\\"', '"')
    return atom.value

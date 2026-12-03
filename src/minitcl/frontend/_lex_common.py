"""Constantes y utilidades léxicas compartidas entre ScriptLexer y ExprLexer."""

from __future__ import annotations

import re

from minitcl.errors import ParseError, Span

ID_START_RE = re.compile(r"[A-Za-z_]")
ID_CONT_RE = re.compile(r"[A-Za-z0-9_]")
INDEX_CHAR_RE = re.compile(r"[A-Za-z0-9_.\-:]")

ESCAPE_MAP: dict[str, str] = {
    "n": "\n",
    "t": "\t",
    "r": "\r",
    "\\": "\\",
    " ": " ",
    "$": "$",
    "[": "[",
    "]": "]",
    "{": "{",
    "}": "}",
    '"': '"',
    ";": ";",
    "#": "#",
}


def scan_variable_reference(
    text: str,
    start: int,
    base_offset: int,
    source_name: str,
    *,
    in_expr: bool = False,
) -> tuple[str, str | None, int, Span]:
    """
    Lee una referencia `$x`, `${x}` o `$arr(clave)` a partir del índice de `$`.
    Retorna `(nombre, indice, indice_siguiente, span_desplazado)`.
    """
    suffix = " en expr" if in_expr else ""
    i = start + 1  # Consumir '$'

    if i >= len(text):
        msg = "'$' sin nombre de variable en expr" if in_expr else " '$' sin nombre de variable"
        raise ParseError(msg, Span(base_offset + start, base_offset + i, source_name))

    # Caso 1: ${identificador}
    if text[i] == "{":
        i += 1
        name_start = i
        while i < len(text) and text[i] != "}":
            i += 1
        if i >= len(text):
            raise ParseError(
                f"Variable '${{' sin cerrar{suffix}",
                Span(base_offset + start, base_offset + i, source_name),
            )
        name = text[name_start:i]
        if (
            not name
            or not ID_START_RE.match(name[0])
            or not all(ID_CONT_RE.match(c) for c in name)
        ):
            raise ParseError(
                f"Identificador inválido en ${{{name}}}",
                Span(base_offset + start, base_offset + i + 1, source_name),
            )
        i += 1  # Consumir '}'
        return name, None, i, Span(base_offset + start, base_offset + i, source_name)

    # Caso 2: $identificador o $identificador(indice)
    if not ID_START_RE.match(text[i]):
        raise ParseError(
            f"Nombre de variable inválido después de '$'{suffix}",
            Span(base_offset + start, base_offset + i + 1, source_name),
        )

    name_start = i
    while i < len(text) and ID_CONT_RE.match(text[i]):
        i += 1
    name = text[name_start:i]

    index: str | None = None
    if i < len(text) and text[i] == "(":
        open_paren = i
        i += 1
        idx_start = i
        while i < len(text) and text[i] != ")":
            if not INDEX_CHAR_RE.match(text[i]):
                idx_ctx = (
                    "dentro de expr" if in_expr else "(solo índices literales simples)"
                )
                raise ParseError(
                    f"Carácter inválido '{text[i]}' en índice de arreglo {idx_ctx}",
                    Span(base_offset + i, base_offset + i + 1, source_name),
                )
            i += 1
        if i >= len(text):
            raise ParseError(
                f"Índice de arreglo '(' sin cerrar{suffix}",
                Span(base_offset + open_paren, base_offset + open_paren + 1, source_name),
            )
        index = text[idx_start:i]
        if not index:
            empty_msg = (
                "Índice de arreglo vacío en expr"
                if in_expr
                else "Índice de arreglo vacío no permitido"
            )
            raise ParseError(
                empty_msg,
                Span(base_offset + open_paren, base_offset + i + 1, source_name),
            )
        i += 1  # Consumir ')'

    return name, index, i, Span(base_offset + start, base_offset + i, source_name)

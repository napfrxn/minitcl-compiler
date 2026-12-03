"""Lector y formateador estructural de listas para MiniTcl 1.1."""

from __future__ import annotations

from collections.abc import Sequence

from minitcl.errors import ParseError, Span
from minitcl.frontend._lex_common import ESCAPE_MAP


def parse_list(
    source: str,
    base_offset: int = 0,
    source_name: str = "<list>",
) -> list[str]:
    """
    Analiza una representación de lista de MiniTcl 1.1.
    En una lista, $, [ y ; son texto ordinario; el salto de línea separa elementos.
    """
    text = source.replace("\r\n", "\n").replace("\r", "\n")
    i = 0
    n = len(text)
    elements: list[str] = []

    def span_at(start_idx: int, end_idx: int) -> Span:
        return Span(base_offset + start_idx, base_offset + end_idx, source_name)

    def read_escape(idx: int) -> tuple[str, int]:
        if idx + 1 >= n:
            raise ParseError("Barra de escape al final de lista", span_at(idx, idx + 1))
        nxt = text[idx + 1]
        if nxt not in ESCAPE_MAP:
            raise ParseError(
                f"Escape desconocido '\\{nxt}' en lista",
                span_at(idx, idx + 2),
            )
        return ESCAPE_MAP[nxt], idx + 2

    while i < n:
        while i < n and text[i] in " \t\n\r":
            i += 1
        if i >= n:
            break

        ch = text[i]
        # 1. LIST_BRACED
        if ch == "{":
            start = i
            i += 1
            depth = 1
            chars: list[str] = []
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    chars.append(text[i : i + 2])
                    i += 2
                elif c == "{":
                    depth += 1
                    chars.append(c)
                    i += 1
                elif c == "}":
                    depth -= 1
                    if depth == 0:
                        i += 1
                        break
                    chars.append(c)
                    i += 1
                else:
                    chars.append(c)
                    i += 1
            if depth != 0:
                raise ParseError(
                    "Llave '{' sin cerrar en lista",
                    span_at(start, start + 1),
                )
            if i < n and text[i] not in " \t\n\r":
                raise ParseError(
                    "Se esperaba espacio tras cerrar '}' en lista",
                    span_at(i, i + 1),
                )
            elements.append("".join(chars))

        # 2. LIST_QUOTED
        elif ch == '"':
            start = i
            i += 1
            chars = []
            closed = False
            while i < n:
                c = text[i]
                if c == '"':
                    i += 1
                    closed = True
                    break
                if c == "\\":
                    esc_char, i = read_escape(i)
                    chars.append(esc_char)
                else:
                    chars.append(c)
                    i += 1
            if not closed:
                raise ParseError(
                    "Comilla '\"' sin cerrar en lista",
                    span_at(start, start + 1),
                )
            if i < n and text[i] not in " \t\n\r":
                raise ParseError(
                    "Se esperaba espacio tras cerrar '\"' en lista",
                    span_at(i, i + 1),
                )
            elements.append("".join(chars))

        # 3. LIST_BARE
        else:
            chars = []
            while i < n and text[i] not in " \t\n\r":
                c = text[i]
                if c in '{}"':
                    raise ParseError(
                        f"Carácter '{c}' no escapado en elemento de lista",
                        span_at(i, i + 1),
                    )
                if c == "\\":
                    esc_char, i = read_escape(i)
                    chars.append(esc_char)
                else:
                    chars.append(c)
                    i += 1
            elements.append("".join(chars))

    return elements


def format_list(values: Sequence[str]) -> str:
    """
    Serializa una secuencia de cadenas como lista MiniTcl cumpliendo
    `parse_list(format_list(values)) == list(values)`.
    """
    out: list[str] = []
    for val in values:
        if val == "":
            out.append("{}")
        elif not any(c in val for c in ' \t\n\r{}"\\'):
            out.append(val)
        else:
            escaped: list[str] = []
            for ch in val:
                if ch == "\n":
                    escaped.append("\\n")
                elif ch == "\t":
                    escaped.append("\\t")
                elif ch == "\r":
                    escaped.append("\\r")
                elif ch in ' {}"\\':
                    escaped.append("\\" + ch)
                else:
                    escaped.append(ch)
            out.append("".join(escaped))
    return " ".join(out)


__all__ = ["format_list", "parse_list"]

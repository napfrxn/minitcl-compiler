"""Conversión y normalización de valores en tiempo de ejecución para MiniTcl 1.1."""

from __future__ import annotations

import math
import re

from minitcl.errors import MiniTclRuntimeError, Span
from minitcl.frontend.lists import format_list

class TclDict(dict):
    """Diccionario de valores de MiniTcl distinto de los arreglos asociativos."""


NUMBER_RE = re.compile(
    r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?\Z"
)
INTEGER_RE = re.compile(r"[+-]?[0-9]+\Z")
BOOLEANS: dict[str, bool] = {
    "true": True,
    "yes": True,
    "on": True,
    "false": False,
    "no": False,
    "off": False,
}


def stringify(value: object, span: Span | None = None) -> str:
    """Convierte un valor interno de MiniTcl a su representación textual."""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, list):
        return format_list([stringify(item, span) for item in value])
    if isinstance(value, dict):
        flat = [
            stringify(entry, span)
            for key, item in value.items()
            for entry in (key, item)
        ]
        return format_list(flat)
    try:
        return str(value)
    except ValueError as exc:
        raise MiniTclRuntimeError(
            "Resultado fuera de los límites de conversión del host",
            span,
        ) from exc


def number(
    value: object,
    span: Span | None = None,
    *,
    strict: bool = False,
) -> int | float:
    """Convierte un valor a número finito (`int` o `float`), o lanza `MiniTclRuntimeError`."""
    if strict:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise MiniTclRuntimeError(f"Se esperaba un número: {value!r}", span)
        result: int | float = value
    elif isinstance(value, bool):
        result = int(value)
    elif isinstance(value, (int, float)):
        result = value
    elif isinstance(value, str) and NUMBER_RE.fullmatch(value):
        try:
            result = int(value) if INTEGER_RE.fullmatch(value) else float(value)
        except ValueError as exc:
            raise MiniTclRuntimeError(
                "Número fuera de los límites de conversión del host",
                span,
            ) from exc
    else:
        raise MiniTclRuntimeError(f"Se esperaba un número: {value!r}", span)

    if isinstance(result, float) and not math.isfinite(result):
        raise MiniTclRuntimeError("Resultado numérico no finito", span)
    return result


def integer(
    value: object,
    span: Span | None = None,
    *,
    strict: bool = False,
) -> int:
    """Exige un entero estricto (`int` no booleano o cadena entera), rechazando floats."""
    if isinstance(value, bool) or isinstance(value, float):
        raise MiniTclRuntimeError(f"Se esperaba un entero: {value!r}", span)
    if isinstance(value, int):
        return value
    if not strict and isinstance(value, str):
        if not INTEGER_RE.fullmatch(value):
            raise MiniTclRuntimeError(f"Se esperaba un entero: {value!r}", span)
        try:
            return int(value)
        except ValueError as exc:
            raise MiniTclRuntimeError(
                "Entero fuera de los límites de conversión del host",
                span,
            ) from exc
    raise MiniTclRuntimeError(f"Se esperaba un entero: {value!r}", span)


def boolean(
    value: object,
    span: Span | None = None,
    *,
    strict: bool = False,
) -> bool:
    """Convierte un valor a booleano aceptando literales lógicos y números finitos."""
    if strict:
        return number(value, span, strict=True) != 0
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        low = value.lower()
        if low in BOOLEANS:
            return BOOLEANS[low]
    return number(value, span) != 0


class ValueOps:
    """Adaptador configurable de conversiones de valor para `MathFunctions` e `Interpreter`."""

    def __init__(self, *, strict_numbers: bool = False) -> None:
        self.strict_numbers = strict_numbers

    def stringify(self, value: object, span: Span | None = None) -> str:
        """Serializa un valor interno a texto."""
        return stringify(value, span)

    def number(self, value: object, span: Span | None = None) -> int | float:
        """Convierte a `int | float` finito respetando `strict_numbers`."""
        return number(value, span, strict=self.strict_numbers)

    def integer(self, value: object, span: Span | None = None) -> int:
        """Convierte a `int` estricto respetando `strict_numbers`."""
        return integer(value, span, strict=self.strict_numbers)

    def boolean(self, value: object, span: Span | None = None) -> bool:
        """Convierte a `bool` respetando `strict_numbers`."""
        return boolean(value, span, strict=self.strict_numbers)


__all__ = [
    "BOOLEANS",
    "INTEGER_RE",
    "NUMBER_RE",
    "TclDict",
    "ValueOps",
    "boolean",
    "integer",
    "number",
    "stringify",
]

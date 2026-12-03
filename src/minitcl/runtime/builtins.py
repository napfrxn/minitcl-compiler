"""Biblioteca mínima de datos (listas, diccionarios y cadenas) de MiniTcl 1.1."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from minitcl.errors import MiniTclRuntimeError, ParseError, Span
from minitcl.frontend.lists import parse_list
from minitcl.ir import nodes as ir
from minitcl.runtime.values import TclDict

if TYPE_CHECKING:
    from minitcl.runtime.interpreter import Interpreter

_NOT_FOUND = object()


def _parse_list_runtime(text: str, span: Span | None) -> list[str]:
    try:
        return list(parse_list(text))
    except ParseError as exc:
        raise MiniTclRuntimeError(exc.message, span) from exc


def coerce_list(
    value: object,
    interpreter: Interpreter,
    span: Span | None = None,
) -> list[object]:
    """Convierte un valor interno (lista, diccionario o texto Tcl) a una copia de lista."""
    if isinstance(value, list):
        return list(value)
    if isinstance(value, dict):
        return [entry for k, v in value.items() for entry in (k, v)]
    text = interpreter.values.stringify(value, span)
    return list(_parse_list_runtime(text, span))


def coerce_dict(
    value: object,
    interpreter: Interpreter,
    span: Span | None = None,
) -> dict[str, object]:
    """Convierte un valor interno o lista de pares a un diccionario Python."""
    if isinstance(value, dict):
        return value
    items = (
        list(value)
        if isinstance(value, list)
        else _parse_list_runtime(interpreter.values.stringify(value, span), span)
    )
    if len(items) % 2 != 0:
        raise MiniTclRuntimeError(
            "El valor no contiene un número par de elementos para diccionario",
            span,
        )
    return {
        interpreter.values.stringify(items[i], span): items[i + 1]
        for i in range(0, len(items), 2)
    }


def _resolve_target(
    target_node: object,
    interpreter: Interpreter,
    span: Span | None,
) -> tuple[str, str | None]:
    if isinstance(target_node, ir.Var):
        return target_node.name, None
    if isinstance(target_node, ir.ArrayGet):
        key = interpreter.values.stringify(interpreter.visit(target_node.index), span)
        return target_node.name, key
    raise MiniTclRuntimeError(
        f"Destino de variable inválido en builtin: {type(target_node).__name__}",
        span,
    )


def _builtin_list(
    args: list,
    _sub: str | None,
    interpreter: Interpreter,
    _span: Span | None,
) -> list[object]:
    return [interpreter.visit(arg) for arg in args]


def _builtin_llength(
    args: list,
    _sub: str | None,
    interpreter: Interpreter,
    span: Span | None,
) -> int:
    items = coerce_list(interpreter.visit(args[0]), interpreter, span)
    return len(items)


def _builtin_lindex(
    args: list,
    _sub: str | None,
    interpreter: Interpreter,
    span: Span | None,
) -> object:
    items = coerce_list(interpreter.visit(args[0]), interpreter, span)
    idx = interpreter.values.integer(interpreter.visit(args[1]), span)
    if 0 <= idx < len(items):
        return items[idx]
    return ""


def _builtin_lappend(
    args: list,
    _sub: str | None,
    interpreter: Interpreter,
    span: Span | None,
) -> list[object]:
    name, key = _resolve_target(args[0], interpreter, span)
    existing = interpreter.env.read_slot(name, key, span, default=_NOT_FOUND)
    items = (
        []
        if existing is _NOT_FOUND
        else coerce_list(existing, interpreter, span)
    )
    for arg in args[1:]:
        items.append(interpreter.visit(arg))
    return interpreter.env.write_slot(name, key, items, span)  # type: ignore[return-value]


def _builtin_lset(
    args: list,
    _sub: str | None,
    interpreter: Interpreter,
    span: Span | None,
) -> list[object]:
    name, key = _resolve_target(args[0], interpreter, span)
    existing = interpreter.env.read_slot(name, key, span)
    items = coerce_list(existing, interpreter, span)
    idx = interpreter.values.integer(interpreter.visit(args[1]), span)
    new_val = interpreter.visit(args[2])
    if idx < 0 or idx >= len(items):
        raise MiniTclRuntimeError(f"Índice fuera de rango en lset: {idx}", span)
    items[idx] = new_val
    return interpreter.env.write_slot(name, key, items, span)  # type: ignore[return-value]


def _builtin_dict(
    args: list,
    sub: str | None,
    interpreter: Interpreter,
    span: Span | None,
) -> object:
    if sub == "create":
        evaluated = [interpreter.visit(arg) for arg in args]
        if len(evaluated) % 2 != 0:
            raise MiniTclRuntimeError(
                "'dict create' requiere un número par de argumentos",
                span,
            )
        return TclDict(
            {
                interpreter.values.stringify(evaluated[i], span): evaluated[i + 1]
                for i in range(0, len(evaluated), 2)
            }
        )

    if sub == "get":
        mapping = coerce_dict(interpreter.visit(args[0]), interpreter, span)
        key = interpreter.values.stringify(interpreter.visit(args[1]), span)
        if key not in mapping:
            raise MiniTclRuntimeError(f"Clave ausente en diccionario: {key!r}", span)
        return mapping[key]

    if sub == "exists":
        mapping = coerce_dict(interpreter.visit(args[0]), interpreter, span)
        key = interpreter.values.stringify(interpreter.visit(args[1]), span)
        return int(key in mapping)

    if sub == "set":
        name, arr_key = _resolve_target(args[0], interpreter, span)
        dict_key = interpreter.values.stringify(interpreter.visit(args[1]), span)
        value = interpreter.visit(args[2])
        existing = interpreter.env.read_slot(name, arr_key, span, default=_NOT_FOUND)
        updated = (
            TclDict()
            if existing is _NOT_FOUND
            else TclDict(coerce_dict(existing, interpreter, span))
        )
        updated[dict_key] = value
        return interpreter.env.write_slot(name, arr_key, updated, span)

    raise MiniTclRuntimeError(f"Subcomando desconocido en 'dict': {sub!r}", span)


def _builtin_string(
    args: list,
    sub: str | None,
    interpreter: Interpreter,
    span: Span | None,
) -> object:
    if sub == "length":
        return len(interpreter.values.stringify(interpreter.visit(args[0]), span))
    if sub == "tolower":
        return interpreter.values.stringify(interpreter.visit(args[0]), span).lower()
    if sub == "toupper":
        return interpreter.values.stringify(interpreter.visit(args[0]), span).upper()
    if sub == "compare":
        left = interpreter.values.stringify(interpreter.visit(args[0]), span)
        right = interpreter.values.stringify(interpreter.visit(args[1]), span)
        return -1 if left < right else (1 if left > right else 0)
    raise MiniTclRuntimeError(f"Subcomando desconocido en 'string': {sub!r}", span)


def _builtin_split(
    args: list,
    _sub: str | None,
    interpreter: Interpreter,
    span: Span | None,
) -> list[str]:
    text = interpreter.values.stringify(interpreter.visit(args[0]), span)
    seps = (
        interpreter.values.stringify(interpreter.visit(args[1]), span)
        if len(args) == 2
        else " \t\n\r\v\f"
    )
    if text == "":
        return []
    if seps == "":
        return list(text)

    sep_set = set(seps)
    parts: list[str] = []
    buf: list[str] = []
    for ch in text:
        if ch in sep_set:
            parts.append("".join(buf))
            buf.clear()
        else:
            buf.append(ch)
    parts.append("".join(buf))
    return parts


def _builtin_join(
    args: list,
    _sub: str | None,
    interpreter: Interpreter,
    span: Span | None,
) -> str:
    items = coerce_list(interpreter.visit(args[0]), interpreter, span)
    sep = (
        interpreter.values.stringify(interpreter.visit(args[1]), span)
        if len(args) == 2
        else " "
    )
    return sep.join(interpreter.values.stringify(item, span) for item in items)


_BUILTIN_HANDLERS: dict[
    str, Callable[[list, str | None, Interpreter, Span | None], object]
] = {
    "list": _builtin_list,
    "llength": _builtin_llength,
    "lindex": _builtin_lindex,
    "lappend": _builtin_lappend,
    "lset": _builtin_lset,
    "dict": _builtin_dict,
    "string": _builtin_string,
    "split": _builtin_split,
    "join": _builtin_join,
}


def execute_builtin(node: ir.BuiltinCall, interpreter: Interpreter) -> object:
    """Despacha la ejecución de un comando incorporado de datos."""
    handler = _BUILTIN_HANDLERS.get(node.name)
    if handler is None:
        raise MiniTclRuntimeError(
            f"Comando incorporado desconocido: {node.name}",
            node.span,
        )
    return handler(node.arguments, node.subcommand, interpreter, node.span)


__all__ = ["coerce_dict", "coerce_list", "execute_builtin"]

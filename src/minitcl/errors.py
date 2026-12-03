"""Modelo de posiciones fuente, registro de código y jerarquía de errores de MiniTcl."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Span:
    """Rango de offsets [start, end) en una fuente determinada."""

    start: int
    end: int
    source: str = "<input>"


def cover(first: Span, last: Span) -> Span:
    """Combina dos posiciones de la misma fuente en un rango envolvente."""
    if first.source != last.source:
        raise ValueError("No combinar posiciones de fuentes diferentes")
    return Span(first.start, last.end, first.source)


# Registro en memoria de fuentes normalizadas para enriquecer diagnósticos
_SOURCE_REGISTRY: dict[str, str] = {}


def register_source(source_name: str, normalized_text: str) -> None:
    """Registra la fuente normalizada para calcular línea, columna y fragmento en ParseError."""
    _SOURCE_REGISTRY[source_name] = normalized_text


def offset_to_line_col(text: str, offset: int) -> tuple[int, int, str]:
    """Convierte un offset base-0 en (linea, columna, texto_de_la_linea) con base 1."""
    offset = max(0, min(offset, len(text)))
    lineno = text.count("\n", 0, offset) + 1
    line_start = text.rfind("\n", 0, offset)
    line_start = 0 if line_start == -1 else line_start + 1
    line_end = text.find("\n", offset)
    if line_end == -1:
        line_end = len(text)
    col = (offset - line_start) + 1
    return lineno, col, text[line_start:line_end]


class MiniTclError(Exception):
    """Excepción base para todos los errores de compilación y ejecución de MiniTcl."""

    def __init__(
        self,
        message: str,
        span: Span | None = None,
        open_span: Span | None = None,
    ) -> None:
        self.message = message
        self.span = span
        self.open_span = open_span

        if span is None:
            self.lineno: int | None = None
            self.column: int | None = None
            self.line_text = ""
            super().__init__(message)
            return

        src_text = _SOURCE_REGISTRY.get(span.source)
        if src_text is not None:
            self.lineno, self.column, self.line_text = offset_to_line_col(
                src_text, span.start
            )
            width = max(
                1,
                min(
                    span.end - span.start,
                    max(1, len(self.line_text) - (self.column - 1)),
                ),
            )
            pointer = " " * (self.column - 1) + "^" * width

            open_info = ""
            if open_span is not None:
                o_line, o_col, _ = offset_to_line_col(src_text, open_span.start)
                open_info = f" (abierto en línea {o_line}, columna {o_col})"

            formatted = (
                f"{span.source}:{self.lineno}:{self.column}: {message}{open_info}\n"
                f"  | {self.line_text}\n"
                f"  | {pointer}"
            )
        else:
            self.lineno = 1
            self.column = span.start + 1
            self.line_text = ""
            formatted = f"{span.source}:{span.start}: {message}"

        super().__init__(formatted)


class ParseError(MiniTclError):
    """Error léxico o sintáctico con diagnóstico enriquecido por posición fuente."""

    def __init__(
        self,
        message: str,
        span: Span,
        open_span: Span | None = None,
    ) -> None:
        super().__init__(message, span=span, open_span=open_span)


class SemanticError(MiniTclError):
    """Error semántico estático con diagnóstico enriquecido por posición fuente."""

    def __init__(
        self,
        message: str,
        span: Span | None = None,
    ) -> None:
        super().__init__(message, span=span)


class MiniTclRuntimeError(MiniTclError):
    """Error en tiempo de ejecución con diagnóstico opcional por posición fuente."""

    def __init__(
        self,
        message: str,
        span: Span | None = None,
    ) -> None:
        super().__init__(message, span=span)


__all__ = [
    "MiniTclError",
    "MiniTclRuntimeError",
    "ParseError",
    "SemanticError",
    "Span",
    "_SOURCE_REGISTRY",
    "cover",
    "offset_to_line_col",
    "register_source",
]

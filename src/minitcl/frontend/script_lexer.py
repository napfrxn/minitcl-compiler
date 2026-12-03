"""Analizador léxico manual con pila de modos para scripts de MiniTcl 1.1."""

from __future__ import annotations

from minitcl.errors import ParseError, Span, register_source
from minitcl.frontend._lex_common import (
    ESCAPE_MAP,
    ID_CONT_RE,
    ID_START_RE,
    INDEX_CHAR_RE,
    scan_variable_reference,
)
from minitcl.frontend.ast_nodes import Token


class ScriptLexer:
    """
    Analizador léxico manual para scripts de MiniTcl 1.1.
    Implementa modos con pila para soportar interpolación "[...]" dentro de comillas.
    """

    ID_START_RE = ID_START_RE
    ID_CONT_RE = ID_CONT_RE
    INDEX_CHAR_RE = INDEX_CHAR_RE
    ESCAPE_MAP = ESCAPE_MAP

    def __init__(
        self,
        source: str,
        source_name: str = "<input>",
        base_offset: int = 0,
    ) -> None:
        # Normaliza CRLF/CR a LF antes del análisis léxico
        self.source = source.replace("\r\n", "\n").replace("\r", "\n")
        if base_offset == 0:
            register_source(source_name, self.source)
        self.source_name = source_name
        self.base_offset = base_offset
        self.i = 0
        self.tokens: list[Token] = []
        self.mode_stack: list[str] = ["NORMAL"]
        self.quote_open_span: Span | None = None

    def _span(self, start: int, end: int) -> Span:
        """Construye un Span desplazado por `self.base_offset`."""
        return Span(
            self.base_offset + start,
            self.base_offset + end,
            self.source_name,
        )

    @property
    def current_mode(self) -> str:
        """Retorna el modo léxico activo en el tope de la pila."""
        return self.mode_stack[-1]

    def tokenize(self) -> list[Token]:
        """Convierte el texto fuente en una lista de tokens terminada en EOF."""
        self.i = 0
        self.tokens = []
        self.mode_stack = ["NORMAL"]
        self.quote_open_span = None

        while self.i < len(self.source):
            ch = self.source[self.i]

            if self.current_mode == "QUOTED":
                if ch == '"':
                    self._emit_qclose()
                elif ch == "$":
                    self._read_variable()
                elif ch == "[":
                    self._emit_single("LBRACKET", "[")
                    self.mode_stack.append("SUBST")
                else:
                    self._read_text_in_quotes()
            else:
                # Modos NORMAL o SUBST
                if ch in " \t":
                    self._read_ws()
                elif ch in "\n;":
                    self._read_sep()
                elif ch == "#" and self._is_command_start():
                    self._read_comment()
                elif ch == "{":
                    if not self._is_word_start():
                        raise ParseError(
                            "Llave '{' no escapada en mitad de palabra",
                            self._span(self.i, self.i + 1),
                        )
                    self._read_braced()
                elif ch == '"':
                    if not self._is_word_start():
                        raise ParseError(
                            "Comilla '\"' no escapada en mitad de palabra",
                            self._span(self.i, self.i + 1),
                        )
                    self.quote_open_span = self._span(self.i, self.i + 1)
                    self._emit_single("QOPEN", '"')
                    self.mode_stack.append("QUOTED")
                elif ch == "[":
                    self._emit_single("LBRACKET", "[")
                    self.mode_stack.append("SUBST")
                elif ch == "]":
                    self._emit_single("RBRACKET", "]")
                    if self.current_mode == "SUBST":
                        self.mode_stack.pop()
                elif ch == "$":
                    self._read_variable()
                elif ch == "}":
                    raise ParseError(
                        "Llave '}' inesperada fuera de bloque",
                        self._span(self.i, self.i + 1),
                    )
                else:
                    self._read_bare_text()

        if self.current_mode == "QUOTED":
            open_span = self.quote_open_span or self._span(self.i, self.i)
            raise ParseError("Comillas '\"' sin cerrar", open_span)

        self.tokens.append(Token("EOF", "", self._span(self.i, self.i)))
        return self.tokens

    def _is_command_start(self) -> bool:
        for tok in reversed(self.tokens):
            if tok.kind != "WS":
                return tok.kind in {"SEP", "LBRACKET"}
        return True

    def _is_word_start(self) -> bool:
        if not self.tokens:
            return True
        return self.tokens[-1].kind in {"WS", "SEP", "LBRACKET"}

    def _check_after_grouped_word(self, group_name: str) -> None:
        """Tras cerrar '}' o '\"' solo puede seguir WS, SEP, RBRACKET o EOF."""
        if self.i < len(self.source):
            nxt = self.source[self.i]
            if nxt not in " \t\n;]":
                raise ParseError(
                    f"Texto adyacente inválido después de {group_name}",
                    self._span(self.i, self.i + 1),
                )

    def _emit_single(self, kind: str, value: str) -> None:
        start = self.i
        self.i += 1
        self.tokens.append(Token(kind, value, self._span(start, self.i)))

    def _emit_qclose(self) -> None:
        self._emit_single("QCLOSE", '"')
        self.mode_stack.pop()
        self._check_after_grouped_word("comillas")

    def _read_ws(self) -> None:
        start = self.i
        while self.i < len(self.source) and self.source[self.i] in " \t":
            self.i += 1
        self.tokens.append(
            Token("WS", self.source[start:self.i], self._span(start, self.i))
        )

    def _read_sep(self) -> None:
        start = self.i
        while self.i < len(self.source) and self.source[self.i] in "\n;":
            self.i += 1
        self.tokens.append(
            Token("SEP", self.source[start:self.i], self._span(start, self.i))
        )

    def _read_comment(self) -> None:
        while self.i < len(self.source) and self.source[self.i] != "\n":
            self.i += 1

    def _read_braced(self) -> None:
        start = self.i
        self.i += 1  # Consumir '{'
        depth = 1
        chars: list[str] = []

        while self.i < len(self.source):
            ch = self.source[self.i]
            if ch == "\\" and self.i + 1 < len(self.source):
                # Dentro de llaves, \{ y \} no cambian profundidad y conservan su barra
                chars.append(self.source[self.i : self.i + 2])
                self.i += 2
            elif ch == "{":
                depth += 1
                chars.append(ch)
                self.i += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    self.i += 1
                    self.tokens.append(
                        Token("BRACED", "".join(chars), self._span(start, self.i))
                    )
                    self._check_after_grouped_word("llaves")
                    return
                chars.append(ch)
                self.i += 1
            else:
                chars.append(ch)
                self.i += 1

        raise ParseError("Llave '{' sin cerrar", self._span(start, start + 1))

    def _read_variable(self) -> None:
        name, index, next_i, span = scan_variable_reference(
            self.source,
            self.i,
            self.base_offset,
            self.source_name,
            in_expr=False,
        )
        self.i = next_i
        self.tokens.append(Token("VAR", name, span, index=index))

    def _read_escape(self) -> str:
        esc_start = self.i
        self.i += 1  # Consumir '\'
        if self.i >= len(self.source):
            raise ParseError(
                "Barra de escape al final del archivo",
                self._span(esc_start, self.i),
            )
        nxt = self.source[self.i]
        # Rechaza continuación de línea únicamente fuera de llaves y comentarios
        if nxt == "\n":
            raise ParseError(
                "Continuación de línea con barra invertida no soportada",
                self._span(esc_start, self.i + 1),
            )
        if nxt not in self.ESCAPE_MAP:
            raise ParseError(
                f"Escape desconocido '\\{nxt}'",
                self._span(esc_start, self.i + 1),
            )
        self.i += 1
        return self.ESCAPE_MAP[nxt]

    def _read_bare_text(self) -> None:
        start = self.i
        chars: list[str] = []
        while self.i < len(self.source):
            ch = self.source[self.i]
            if ch in " \t\n;$[]":
                break
            if ch in '{}"':
                raise ParseError(
                    f"Carácter '{ch}' no escapado dentro de palabra simple",
                    self._span(self.i, self.i + 1),
                )
            if ch == "\\":
                chars.append(self._read_escape())
            else:
                chars.append(ch)
                self.i += 1
        self.tokens.append(
            Token("TEXT", "".join(chars), self._span(start, self.i))
        )

    def _read_text_in_quotes(self) -> None:
        start = self.i
        chars: list[str] = []
        while self.i < len(self.source):
            ch = self.source[self.i]
            if ch in '"$[':
                break
            if ch == "\\":
                chars.append(self._read_escape())
            else:
                chars.append(ch)
                self.i += 1
        self.tokens.append(
            Token("TEXT", "".join(chars), self._span(start, self.i))
        )


def tokenize_script(
    source: str, source_name: str = "<input>", base_offset: int = 0
) -> list[Token]:
    """Tokeniza un script MiniTcl 1.1 desplazando posiciones con `base_offset`."""
    return ScriptLexer(
        source, source_name=source_name, base_offset=base_offset
    ).tokenize()


__all__ = ["ScriptLexer", "tokenize_script"]

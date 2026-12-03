"""Analizador léxico basado en SLY para expresiones de MiniTcl 1.1."""

from __future__ import annotations

from collections.abc import Callable

from sly import Lexer

from minitcl.errors import ParseError, Span
from minitcl.frontend import _lex_common
from minitcl.frontend.ast_nodes import Script, Variable

SubstCallback = Callable[[str, int, int, str], tuple[Script, int]]


class ExprLexer(Lexer):
    """
    Analizador léxico basado en SLY para expresiones de MiniTcl 1.1.
    """

    tokens = {
        OR,
        AND,
        EQ,
        NE,
        STREQ,
        STRNE,
        LT,
        LE,
        GT,
        GE,
        PLUS,
        MINUS,
        TIMES,
        DIVIDE,
        MOD,
        POWER,
        NOT,
        LPAREN,
        RPAREN,
        COMMA,
        NUMBER,
        BOOL,
        VAR,
        STRING,
        CMD_SUBST,
        IDENT,
    }

    ignore = " \t\r"

    # Saltos de línea: se ignoran pero actualizan el contador de líneas
    @_(r"\n+")
    def ignore_newline(self, t):
        self.lineno += t.value.count("\n")

    # Operadores de dos caracteres SIEMPRE antes que los de un carácter
    OR = r"\|\|"
    AND = r"&&"
    EQ = r"=="
    NE = r"!="
    LE = r"<="
    GE = r">="
    POWER = r"\*\*"

    # Operadores de un carácter y paréntesis
    LT = r"<"
    GT = r">"
    PLUS = r"\+"
    MINUS = r"-"
    TIMES = r"\*"
    DIVIDE = r"/"
    MOD = r"%"
    NOT = r"!"
    LPAREN = r"\("
    RPAREN = r"\)"
    COMMA = r","

    # Números (enteros, flotantes y notación científica)
    NUMBER = r"(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"

    # Auxiliares de validación para variables y cadenas
    # Acceso vía módulo en minúsculas para evitar que SLY trate nombres en MAYÚSCULAS como tokens
    _ID_START_RE = _lex_common.ID_START_RE
    _ID_CONT_RE = _lex_common.ID_CONT_RE
    _INDEX_CHAR_RE = _lex_common.INDEX_CHAR_RE
    _ESCAPE_MAP = _lex_common.ESCAPE_MAP

    def __init__(
        self,
        base_offset: int = 0,
        source_name: str = "<expr>",
        subst_callback: SubstCallback | None = None,
    ) -> None:
        self.base_offset = base_offset
        self.source_name = source_name
        self.subst_callback = subst_callback

    def _span(self, start: int, end: int) -> Span:
        """Construye un Span desplazado por `self.base_offset`."""
        return Span(
            self.base_offset + start,
            self.base_offset + end,
            self.source_name,
        )

    def _resolve_subst_callback(self) -> SubstCallback:
        """Resuelve el callback de sustitución evitando importaciones circulares."""
        if self.subst_callback is not None:
            return self.subst_callback
        from minitcl.frontend.script_parser import read_substitution

        return read_substitution

    @_(r'"')
    def STRING(self, t):
        """
        En expr, STRING es una cadena literal sin interpolación;
        se rechazan '$' o '[' no escapados dentro de ella.
        """
        start_pos = t.index
        i = start_pos + 1
        text = self.text
        chars: list[str] = []

        while i < len(text):
            ch = text[i]
            if ch == '"':
                i += 1
                raw = text[start_pos:i]
                self.lineno += raw.count("\n")
                self.index = i
                t.value = ("".join(chars), self._span(start_pos, i))
                return t
            if ch in "$[":
                raise ParseError(
                    f"No se permite interpolación '{ch}' dentro de cadenas en expr",
                    self._span(i, i + 1),
                )
            if ch == "\\":
                if i + 1 >= len(text):
                    break
                nxt = text[i + 1]
                if nxt not in self._ESCAPE_MAP:
                    raise ParseError(
                        f"Escape desconocido '\\{nxt}' en expr",
                        self._span(i, i + 2),
                    )
                chars.append(self._ESCAPE_MAP[nxt])
                i += 2
            else:
                chars.append(ch)
                i += 1

        raise ParseError(
            "Comillas '\"' sin cerrar en expr",
            self._span(start_pos, start_pos + 1),
        )

    @_(r"\$")
    def VAR(self, t):
        """Reconoce $x, $a(indice) y ${x} con las mismas reglas del perfil."""
        name, idx_val, next_i, span = _lex_common.scan_variable_reference(
            self.text,
            t.index,
            self.base_offset,
            self.source_name,
            in_expr=True,
        )
        self.index = next_i
        t.value = Variable(name=name, index=idx_val, span=span)
        return t

    @_(r"\[")
    def CMD_SUBST(self, t):
        """
        Delega la lectura balanceada de '[...]' al analizador manual mediante el callback.
        Actualiza self.index y self.lineno.
        """
        callback = self._resolve_subst_callback()
        start_pos = t.index
        script_ast, next_index = callback(
            self.text, start_pos, self.base_offset, self.source_name
        )
        consumed_text = self.text[start_pos:next_index]
        self.lineno += consumed_text.count("\n")
        self.index = next_index
        t.value = (script_ast, self._span(start_pos, next_index))
        return t

    @_(r"[A-Za-z_][A-Za-z0-9_]*")
    def IDENT(self, t):
        """Clasifica palabras completas: eq, ne, booleanos o identificador de función."""
        word = t.value
        low = word.lower()
        if word == "eq":
            t.type = "STREQ"
            return t
        if word == "ne":
            t.type = "STRNE"
            return t
        if low in {"true", "yes", "on"}:
            t.type = "BOOL"
            t.value = (True, len(word))
            return t
        if low in {"false", "no", "off"}:
            t.type = "BOOL"
            t.value = (False, len(word))
            return t

        t.value = (word, self._span(t.index, t.index + len(word)))
        return t

    def error(self, t):
        raise ParseError(
            f"Carácter inválido en expr: {t.value[0]!r}",
            self._span(t.index, t.index + 1),
        )


__all__ = ["ExprLexer", "SubstCallback"]

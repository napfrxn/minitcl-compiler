"""Analizador sintáctico descendente recursivo para scripts de MiniTcl 1.1."""

from __future__ import annotations

from minitcl.errors import ParseError, Span, cover
from minitcl.frontend.ast_nodes import (
    Command,
    CommandSubstitution,
    Literal,
    Part,
    Script,
    TokenCursor,
    Variable,
    Word,
)
from minitcl.frontend.script_lexer import tokenize_script


class ScriptParser(TokenCursor):
    """
    Parser descendente recursivo para scripts de MiniTcl 1.1.
    Construye la jerarquía: Script -> Command -> Word -> Part.
    """

    WORD_START = {"TEXT", "VAR", "BRACED", "QOPEN", "LBRACKET"}
    PART_START = {"TEXT", "VAR", "LBRACKET"}

    def parse(self) -> Script:
        """Analiza un script completo hasta EOF."""
        result = self.parse_script(stop="EOF")
        self.expect("EOF")
        return result

    def parse_script(self, stop: str = "EOF") -> Script:
        """Analiza una secuencia de comandos hasta encontrar el token `stop`."""
        start = self.current.span
        commands: list[Command] = []
        self.skip("WS", "SEP")
        while self.current.kind != stop:
            if self.current.kind == "EOF":
                raise ParseError(
                    f"Falta {stop} para cerrar la estructura",
                    self.current.span,
                )
            commands.append(self.parse_command())
            self.skip("WS")
            if self.current.kind == stop:
                break
            self.expect("SEP")
            self.skip("WS", "SEP")
        end = commands[-1].span if commands else self.current.span
        return Script(commands=tuple(commands), span=cover(start, end))

    def parse_command(self) -> Command:
        """Analiza un comando formado por una o más palabras separadas por WS."""
        words = [self.parse_word()]
        while self.accept("WS"):
            if self.current.kind not in self.WORD_START:
                break
            words.append(self.parse_word())
        return Command(words=tuple(words), span=cover(words[0].span, words[-1].span))

    def parse_word(self) -> Word:
        """Analiza una palabra entre llaves, entre comillas o simple."""
        kind = self.current.kind
        if kind == "BRACED":
            return self.parse_braced_word()
        if kind == "QOPEN":
            return self.parse_quoted_word()
        if kind in self.PART_START:
            return self.parse_bare_word()
        raise ParseError(
            f"Se esperaba el inicio de una palabra; se encontró {kind}",
            self.current.span,
        )

    def parse_braced_word(self) -> Word:
        """Analiza una palabra entre llaves `{...}` conservando el span interior."""
        token = self.expect("BRACED")
        # El span de Literal cubre el interior [start+1, end-1) y Word las llaves
        inner_span = Span(
            token.span.start + 1,
            token.span.end - 1,
            token.span.source,
        )
        part = Literal(text=token.value, span=inner_span)
        return Word(parts=(part,), mode="braced", span=token.span)

    def parse_quoted_word(self) -> Word:
        """Analiza una palabra entre comillas con interpolación."""
        open_tok = self.expect("QOPEN")
        parts: list[Part] = []
        while self.current.kind in self.PART_START:
            parts.append(self.parse_part())
        close_tok = self.expect("QCLOSE")
        return Word(
            parts=tuple(parts),
            mode="quoted",
            span=cover(open_tok.span, close_tok.span),
        )

    def parse_bare_word(self) -> Word:
        """Analiza una palabra desnuda formada por una o más partes contiguas."""
        parts: list[Part] = [self.parse_part()]
        while self.current.kind in self.PART_START:
            parts.append(self.parse_part())
        return Word(
            parts=tuple(parts),
            mode="bare",
            span=cover(parts[0].span, parts[-1].span),
        )

    def parse_part(self) -> Part:
        """Analiza un fragmento de palabra (texto literal, variable o sustitución)."""
        kind = self.current.kind
        if kind == "TEXT":
            tok = self.expect("TEXT")
            return Literal(text=tok.value, span=tok.span)
        if kind == "VAR":
            tok = self.expect("VAR")
            return Variable(name=tok.value, index=tok.index, span=tok.span)
        if kind == "LBRACKET":
            return self.parse_substitution()
        raise ParseError(
            f"Se esperaba una parte de palabra (TEXT, VAR o '['); se encontró {kind}",
            self.current.span,
        )

    def parse_substitution(self) -> CommandSubstitution:
        """Analiza una sustitución de comando `[...]`."""
        open_tok = self.expect("LBRACKET")
        nested_script = self.parse_script(stop="RBRACKET")
        close_tok = self.expect("RBRACKET")
        return CommandSubstitution(
            script=nested_script,
            span=cover(open_tok.span, close_tok.span),
        )


def parse_minitcl(source: str, source_name: str = "<input>") -> Script:
    """Fachada principal para analizar scripts de MiniTcl 1.1."""
    tokens = tokenize_script(source, source_name=source_name)
    return ScriptParser(tokens).parse()


def read_substitution(
    text: str,
    opening_index: int,
    base_offset: int = 0,
    source_name: str = "<expr>",
) -> tuple[Script, int]:
    """
    Callback para `ExprLexer`: lee una sustitución `[...]` que inicia en
    `opening_index` dentro de `text`, desplaza sus spans con `base_offset`
    y devuelve `(Script, indice_despues_de_RBRACKET)`.
    """
    sub_source = text[opening_index:]
    offset = base_offset + opening_index
    shifted_tokens = tokenize_script(
        sub_source,
        source_name=source_name,
        base_offset=offset,
    )

    parser = ScriptParser(shifted_tokens)
    subst_node = parser.parse_substitution()

    consumed_len = subst_node.span.end - offset
    next_index = opening_index + consumed_len
    return subst_node.script, next_index


__all__ = ["ScriptParser", "parse_minitcl", "read_substitution"]

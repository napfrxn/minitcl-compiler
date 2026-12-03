"""Pruebas unitarias para modelos AST, posiciones fuente y diagnósticos."""

from __future__ import annotations

import pytest

from minitcl.errors import (
    MiniTclError,
    ParseError,
    Span,
    cover,
    offset_to_line_col,
    register_source,
)
from minitcl.frontend import ast_nodes
from minitcl.frontend.ast_nodes import (
    Binary,
    Command,
    CommandSubstitution,
    Constant,
    Literal,
    Script,
    SubstitutionExpr,
    Token,
    TokenCursor,
    Unary,
    Variable,
    VariableExpr,
    Word,
    show_ast,
)


def test_reexports_and_exception_hierarchy() -> None:
    assert ast_nodes.Span is Span
    assert ast_nodes.cover is cover
    assert ast_nodes.ParseError is ParseError
    assert ast_nodes.register_source is register_source
    assert issubclass(ParseError, MiniTclError)

    base_err = MiniTclError("error general")
    assert str(base_err) == "error general"
    assert base_err.span is None
    assert base_err.lineno is None
    assert base_err.column is None


def test_cover_valid_and_different_sources() -> None:
    first = Span(2, 5, "a.tcl")
    last = Span(8, 12, "a.tcl")
    assert cover(first, last) == Span(2, 12, "a.tcl")

    with pytest.raises(ValueError, match="fuentes diferentes"):
        cover(Span(0, 1, "a.tcl"), Span(1, 2, "b.tcl"))


def test_offset_to_line_col_multiline_and_bounds() -> None:
    text = "set x 10\nputs $x\nreturn"
    assert offset_to_line_col(text, 0) == (1, 1, "set x 10")
    assert offset_to_line_col(text, 4) == (1, 5, "set x 10")
    assert offset_to_line_col(text, 8) == (1, 9, "set x 10")
    assert offset_to_line_col(text, 9) == (2, 1, "puts $x")
    assert offset_to_line_col(text, 14) == (2, 6, "puts $x")
    assert offset_to_line_col(text, 17) == (3, 1, "return")
    # Límites fuera de rango se ajustan al inicio/fin del texto
    assert offset_to_line_col(text, -5) == (1, 1, "set x 10")
    assert offset_to_line_col(text, 999) == (3, 7, "return")


def test_parse_error_without_registered_source() -> None:
    err = ParseError("Token inesperado", Span(4, 9, "unregistered_source.tcl"))
    assert isinstance(err, MiniTclError)
    assert err.lineno == 1
    assert err.column == 5
    assert err.line_text == ""
    assert str(err) == "unregistered_source.tcl:4: Token inesperado"


def test_parse_error_with_registered_source_and_without_open_span() -> None:
    source = "<test_parse_error_no_open>"
    text = "set x 10\nputs $y\n"
    register_source(source, text)

    # Apunta a "$y" en línea 2 ("puts $y"), offsets 14..16
    err = ParseError("Variable inválida", Span(14, 16, source))
    assert err.lineno == 2
    assert err.column == 6
    assert err.line_text == "puts $y"
    assert str(err) == (
        f"{source}:2:6: Variable inválida\n"
        "  | puts $y\n"
        "  |      ^^"
    )

    # Span vacío o más largo que la línea se ajusta entre 1 y lo que resta de línea
    zero_err = ParseError("Falta cierre", Span(16, 16, source))
    assert str(zero_err).endswith("  |        ^")

    long_err = ParseError("Error largo", Span(14, 100, source))
    assert str(long_err).endswith("  |      ^^")


def test_parse_error_with_open_span() -> None:
    source = "<test_parse_error_with_open>"
    text = 'puts "hola\nmundo'
    register_source(source, text)

    open_span = Span(5, 6, source)  # comilla '"' en línea 1, columna 6
    end_span = Span(len(text), len(text), source)  # EOF en línea 2, columna 6
    err = ParseError("Cadena sin cerrar", end_span, open_span=open_span)

    assert err.open_span == open_span
    assert err.lineno == 2
    assert err.column == 6
    assert str(err) == (
        f"{source}:2:6: Cadena sin cerrar (abierto en línea 1, columna 6)\n"
        "  | mundo\n"
        "  |      ^"
    )


def test_token_cursor_validation_and_operations() -> None:
    span0 = Span(0, 3, "<cursor>")
    span1 = Span(3, 4, "<cursor>")
    span2 = Span(4, 5, "<cursor>")
    span3 = Span(5, 5, "<cursor>")

    with pytest.raises(ValueError, match="EOF"):
        TokenCursor([])

    with pytest.raises(ValueError, match="EOF"):
        TokenCursor([Token("WORD", "set", span0)])

    tokens = [
        Token("NEWLINE", "\n", span1),
        Token("SEMI", ";", span2),
        Token("WORD", "puts", span0),
        Token("VAR", "x", span1, index="k"),
        Token("EOF", "", span3),
    ]
    cursor = TokenCursor(tokens)

    assert cursor.current.kind == "NEWLINE"
    cursor.skip("NEWLINE", "SEMI")
    assert cursor.current.kind == "WORD"

    assert cursor.accept("VAR") is None
    word_tok = cursor.accept("WORD")
    assert word_tok == tokens[2]
    assert cursor.current.kind == "VAR"
    assert cursor.current.index == "k"

    with pytest.raises(ParseError, match="Se esperaba WORD; se encontró VAR"):
        cursor.expect("WORD")

    var_tok = cursor.expect("VAR")
    assert var_tok.value == "x"
    assert cursor.current.kind == "EOF"

    # accept/skip no avanzan más allá de EOF
    cursor.skip("EOF", "NEWLINE")
    eof_tok = cursor.accept("EOF")
    assert eof_tok == tokens[-1]
    assert cursor.current.kind == "EOF"


def test_ast_dataclasses_and_show_ast(capsys: pytest.CaptureFixture[str]) -> None:
    span = Span(0, 1)
    assert span.source == "<input>"

    lit = Literal(span=span, text="hola")
    var = Variable(span=span, name="arr", index="idx")
    inner_cmd = Command(span=span, words=(Word(span=span, parts=(lit,)),))
    inner_script = Script(span=span, commands=(inner_cmd,))
    subst = CommandSubstitution(span=span, script=inner_script)

    word_default = Word(span=span, parts=(lit, var, subst))
    assert word_default.mode == "bare"

    expr_node = Binary(
        span=span,
        operator="+",
        left=Unary(span=span, operator="-", operand=Constant(span=span, value=5)),
        right=VariableExpr(span=span, variable=Variable(span=span, name="n")),
    )
    sub_expr = SubstitutionExpr(span=span, script=inner_script)
    assert expr_node.operator == "+"
    assert sub_expr.script is inner_script

    root = Script(span=span, commands=(Command(span=span, words=(word_default,)),))
    show_ast(root)
    captured = capsys.readouterr().out

    assert "Script\n" in captured
    assert "  commands:\n" in captured
    assert "    Command\n" in captured
    assert "        Word\n" in captured
    assert "            Literal\n" in captured
    assert "              text:\n" in captured
    assert "                'hola'\n" in captured
    assert "            Variable\n" in captured
    assert "              index:\n" in captured
    assert "                'idx'\n" in captured
    assert "            CommandSubstitution\n" in captured
    assert "span:" not in captured

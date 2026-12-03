"""Pruebas unitarias para ScriptLexer y ExprLexer de MiniTcl 1.1."""

from __future__ import annotations

import pytest

from minitcl.errors import ParseError, Span, register_source
from minitcl.frontend.ast_nodes import Script, Variable
from minitcl.frontend.expr_lexer import ExprLexer
from minitcl.frontend.script_lexer import ScriptLexer, tokenize_script


class TestScriptLexerMigrated:
    """Pruebas migradas de script_lexer.py original."""

    def test_basic_command_and_comments(self) -> None:
        src = "# Comentario inicial\nputs a#b #dato"
        tokens = tokenize_script(src)
        kinds = [t.kind for t in tokens]
        assert kinds == ["SEP", "TEXT", "WS", "TEXT", "WS", "TEXT", "EOF"]
        assert tokens[3].value == "a#b"
        assert tokens[5].value == "#dato"

    def test_compound_word_and_braced_var(self) -> None:
        src = "set x hola_${nombre}_fin"
        tokens = tokenize_script(src)
        assert [t.kind for t in tokens] == [
            "TEXT",
            "WS",
            "TEXT",
            "WS",
            "TEXT",
            "VAR",
            "TEXT",
            "EOF",
        ]
        assert tokens[5].value == "nombre"

    def test_quotes_with_nested_substitution(self) -> None:
        src = 'puts "Hola $nombre: [expr {2 + 3}]"'
        tokens = tokenize_script(src)
        kinds = [t.kind for t in tokens]
        assert kinds == [
            "TEXT",
            "WS",
            "QOPEN",
            "TEXT",
            "VAR",
            "TEXT",
            "LBRACKET",
            "TEXT",
            "WS",
            "BRACED",
            "RBRACKET",
            "QCLOSE",
            "EOF",
        ]

    def test_escaped_braces_inside_braced(self) -> None:
        src = r"puts {a\{b\}c}"
        tokens = tokenize_script(src)
        assert tokens[2].kind == "BRACED"
        assert tokens[2].value == r"a\{b\}c"

    def test_array_var_and_invalid_dynamic_index(self) -> None:
        tokens = tokenize_script("puts $a(3)")
        assert tokens[2].kind == "VAR"
        assert tokens[2].value == "a"
        assert tokens[2].index == "3"

        with pytest.raises(ParseError):
            tokenize_script("puts $a($i)")

    def test_grouped_word_adjacent_error(self) -> None:
        with pytest.raises(ParseError):
            tokenize_script("puts {a}b")
        with pytest.raises(ParseError):
            tokenize_script('puts "a"b')


class TestScriptLexerBugfixes:
    """Pruebas para los defectos A (base_offset) y B (barra + salto de línea)."""

    def test_comment_with_trailing_backslash_is_valid(self) -> None:
        src = "# comentario con barra \\\nputs ok"
        tokens = tokenize_script(src)
        assert [t.kind for t in tokens] == ["SEP", "TEXT", "WS", "TEXT", "EOF"]
        assert tokens[1].value == "puts"
        assert tokens[3].value == "ok"

    def test_braced_block_with_backslash_newline_is_valid(self) -> None:
        src = "puts {linea1\\\nlinea2}"
        tokens = tokenize_script(src)
        assert [t.kind for t in tokens] == ["TEXT", "WS", "BRACED", "EOF"]
        assert tokens[2].value == "linea1\\\nlinea2"

    def test_line_continuation_outside_braces_and_comments_fails(self) -> None:
        with pytest.raises(ParseError, match="Continuación de línea"):
            tokenize_script("set x 1\\\n2")

        with pytest.raises(ParseError, match="Continuación de línea"):
            tokenize_script("set x 1\\\r\n2")

        with pytest.raises(ParseError, match="Continuación de línea"):
            tokenize_script('puts "hola\\\nmundo"')

    def test_base_offset_unclosed_brace_error_span(self) -> None:
        with pytest.raises(ParseError) as exc_info:
            tokenize_script("puts {abierto", source_name="test.tcl", base_offset=10)

        err = exc_info.value
        assert err.span is not None
        assert err.span.start == 15
        assert err.span.end == 16
        assert err.span.source == "test.tcl"

    def test_base_offset_shifts_tokens_once_and_all_errors(self) -> None:
        # Los tokens no deben sumar base_offset dos veces
        tokens = tokenize_script("puts $x", source_name="once.tcl", base_offset=10)
        assert tokens[0].span == Span(10, 14, "once.tcl")
        assert tokens[2].span == Span(15, 17, "once.tcl")
        assert tokens[-1].span == Span(17, 17, "once.tcl")

        # quote_open_span también debe respetar base_offset
        full_src = "if {$ok} {\nputs \"sin cerrar\n}"
        source_name = "quote_offset.tcl"
        register_source(source_name, full_src)
        sub_start = len("if {$ok} {\n")  # 11
        with pytest.raises(ParseError) as exc_info:
            tokenize_script('puts "sin cerrar', source_name=source_name, base_offset=sub_start)

        err = exc_info.value
        assert err.span == Span(sub_start + 5, sub_start + 6, source_name)
        assert err.lineno == 2
        assert err.column == 6

        # Otros errores léxicos con base_offset > 0
        error_cases = [
            ("puts }", 15, 16),
            ("puts a{b", 16, 17),
            ('puts a"b', 16, 17),
            ("puts {a}b", 18, 19),
            ("puts $1", 15, 17),
            ("puts ${bad!}", 15, 22),
            ("puts $a()", 17, 19),
            ("puts \\q", 15, 17),
            ("puts \\", 15, 16),
            ("puts 1\\\n2", 16, 18),
        ]
        for snippet, exp_start, exp_end in error_cases:
            with pytest.raises(ParseError) as case_exc:
                tokenize_script(snippet, source_name="cases.tcl", base_offset=10)
            assert case_exc.value.span == Span(exp_start, exp_end, "cases.tcl")

    def test_script_lexer_class_attributes_and_escapes(self) -> None:
        tokens = ScriptLexer(r'puts "a\nb\tc\\\$"').tokenize()
        assert tokens[3].kind == "TEXT"
        assert tokens[3].value == "a\nb\tc\\$"


class TestExprLexer:
    """Pruebas unitarias para el lexer SLY de expresiones (ExprLexer)."""

    def test_array_comparison_and_string_eq(self) -> None:
        tokens = list(ExprLexer().tokenize('$a(3) != 0 && "hola" eq "hola"'))
        assert [(t.type, t.value) for t in tokens] == [
            ("VAR", Variable(span=Span(0, 5, "<expr>"), name="a", index="3")),
            ("NE", "!="),
            ("NUMBER", "0"),
            ("AND", "&&"),
            ("STRING", ("hola", Span(14, 20, "<expr>"))),
            ("STREQ", "eq"),
            ("STRING", ("hola", Span(24, 30, "<expr>"))),
        ]

    def test_two_char_operators_precedence_over_one_char(self) -> None:
        expr = "1 || 0 && 2 == 2 && 3 != 4 && 1 <= 2 && 3 >= 2 && 2 ** 3 < 10 > 0"
        tokens = list(ExprLexer().tokenize(expr))
        op_types = [t.type for t in tokens if t.type != "NUMBER"]
        assert op_types == [
            "OR",
            "AND",
            "EQ",
            "AND",
            "NE",
            "AND",
            "LE",
            "AND",
            "GE",
            "AND",
            "POWER",
            "LT",
            "GT",
        ]

    def test_single_char_operators_numbers_and_booleans(self) -> None:
        expr = "!(1 + 2.5 - .5 * 4 / 2 % 3) || true && off ne \"x\""
        tokens = list(ExprLexer().tokenize(expr))
        assert [t.type for t in tokens] == [
            "NOT",
            "LPAREN",
            "NUMBER",
            "PLUS",
            "NUMBER",
            "MINUS",
            "NUMBER",
            "TIMES",
            "NUMBER",
            "DIVIDE",
            "NUMBER",
            "MOD",
            "NUMBER",
            "RPAREN",
            "OR",
            "BOOL",
            "AND",
            "BOOL",
            "STRNE",
            "STRING",
        ]
        bool_tokens = [t.value for t in tokens if t.type == "BOOL"]
        assert bool_tokens == [(True, 4), (False, 3)]

        sci_tokens = list(ExprLexer().tokenize("1e-3 + 2.5E+4"))
        assert [(t.type, t.value) for t in sci_tokens] == [
            ("NUMBER", "1e-3"),
            ("PLUS", "+"),
            ("NUMBER", "2.5E+4"),
        ]

    def test_variables_and_invalid_variables_in_expr(self) -> None:
        tokens = list(ExprLexer().tokenize("$x + ${y_1} + $arr(k-1:2.0)"))
        assert [t.type for t in tokens] == ["VAR", "PLUS", "VAR", "PLUS", "VAR"]
        assert tokens[0].value == Variable(span=Span(0, 2, "<expr>"), name="x", index=None)
        assert tokens[2].value == Variable(span=Span(5, 11, "<expr>"), name="y_1", index=None)
        assert tokens[4].value == Variable(span=Span(14, 27, "<expr>"), name="arr", index="k-1:2.0")

        for bad in ["$", "$1", "${}", "${sin_cerrar", "$a()", "$a($i)", "$a(1"]:
            with pytest.raises(ParseError):
                list(ExprLexer(base_offset=5, source_name="e.tcl").tokenize(bad))

    def test_strings_escapes_and_rejected_interpolation(self) -> None:
        tokens = list(ExprLexer().tokenize(r'"hola\nmundo\"\\\$"'))
        assert len(tokens) == 1
        assert tokens[0].type == "STRING"
        assert tokens[0].value[0] == 'hola\nmundo"\\$'

        for bad in ['"$x"', '"[puts 1]"', r'"\q"', '"sin cerrar', '"fin\\']:
            with pytest.raises(ParseError):
                list(ExprLexer().tokenize(bad))

    def test_cmd_subst_callback_dependency_injection(self) -> None:
        calls: list[tuple[str, int, int, str]] = []
        dummy_script = Script(span=Span(12, 20, "main.tcl"), commands=())

        def fake_subst(
            text: str, opening_index: int, base_offset: int, source_name: str
        ) -> tuple[Script, int]:
            calls.append((text, opening_index, base_offset, source_name))
            return dummy_script, text.index("]", opening_index) + 1

        lexer = ExprLexer(
            base_offset=10,
            source_name="main.tcl",
            subst_callback=fake_subst,
        )
        tokens = list(lexer.tokenize("1 + [set a\n2] + 3"))

        assert len(calls) == 1
        assert calls[0] == ("1 + [set a\n2] + 3", 4, 10, "main.tcl")
        assert [t.type for t in tokens] == [
            "NUMBER",
            "PLUS",
            "CMD_SUBST",
            "PLUS",
            "NUMBER",
        ]
        subst_script, subst_span = tokens[2].value
        assert subst_script is dummy_script
        assert subst_span == Span(14, 23, "main.tcl")
        assert lexer.lineno == 2

    def test_function_identifiers_comma_and_invalid_chars_rejected(self) -> None:
        # Los identificadores válidos para llamadas a función ahora emiten IDENT (word, span)
        for ident in ["foo", "eqa", "trueish"]:
            tokens = list(ExprLexer(base_offset=10, source_name="id.tcl").tokenize(ident))
            assert len(tokens) == 1
            assert tokens[0].type == "IDENT"
            assert tokens[0].value == (ident, Span(10, 10 + len(ident), "id.tcl"))

        call_tokens = list(ExprLexer().tokenize("max(1, $x)"))
        assert [(t.type, t.value if t.type != "VAR" else t.value.name) for t in call_tokens] == [
            ("IDENT", ("max", Span(0, 3, "<expr>"))),
            ("LPAREN", "("),
            ("NUMBER", "1"),
            ("COMMA", ","),
            ("VAR", "x"),
            ("RPAREN", ")"),
        ]

        # Caracteres inválidos siguen siendo rechazados en el lexer
        for bad in ["@", ";"]:
            with pytest.raises(ParseError) as exc_info:
                list(ExprLexer(base_offset=10, source_name="bad.tcl").tokenize(bad))
            assert exc_info.value.span is not None
            assert exc_info.value.span.start == 10
            assert exc_info.value.span.source == "bad.tcl"

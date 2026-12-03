"""Pruebas unitarias para ScriptParser y ExprParser (incluyendo FunctionCall y LALR(1))."""

from __future__ import annotations

import pytest

from minitcl.errors import ParseError, Span
from minitcl.frontend import parse_minitcl, parse_minitcl_expr
from minitcl.frontend.ast_nodes import (
    CommandSubstitution,
    FunctionCall,
    SubstitutionExpr,
)
from minitcl.frontend.expr_parser import ExprParser, expr_shape
from minitcl.frontend.script_parser import read_substitution


class TestScriptParser:
    """Pruebas migradas de script_parser.py y casos adicionales."""

    def test_braced_and_quoted_words(self) -> None:
        script = parse_minitcl('puts "Hola $nombre"; set x {a b}')
        assert len(script.commands) == 2
        assert len(script.commands[0].words) == 2

        greeting = script.commands[0].words[1]
        assert greeting.mode == "quoted"
        assert [type(p).__name__ for p in greeting.parts] == ["Literal", "Variable"]

        block = script.commands[1].words[2]
        assert block.mode == "braced"
        assert block.parts[0].text == "a b"
        assert block.parts[0].span.start == block.span.start + 1
        assert block.parts[0].span.end == block.span.end - 1

    def test_multi_part_bare_word(self) -> None:
        script = parse_minitcl("set x hola_${nombre}_fin")
        word = script.commands[0].words[2]
        assert word.mode == "bare"
        assert len(word.parts) == 3
        assert word.parts[0].text == "hola_"
        assert word.parts[1].name == "nombre"
        assert word.parts[2].text == "_fin"

    def test_empty_quoted_and_braced(self) -> None:
        s1 = parse_minitcl('puts ""')
        w1 = s1.commands[0].words[1]
        assert w1.mode == "quoted"
        assert w1.parts == ()

        s2 = parse_minitcl("puts {}")
        w2 = s2.commands[0].words[1]
        assert w2.mode == "braced"
        assert len(w2.parts) == 1
        assert w2.parts[0].text == ""

    def test_nested_command_substitution(self) -> None:
        script = parse_minitcl("puts [list [set x] y]")
        subst1 = script.commands[0].words[1].parts[0]
        assert isinstance(subst1, CommandSubstitution)
        inner_cmd = subst1.script.commands[0]
        assert inner_cmd.words[0].parts[0].text == "list"
        subst2 = inner_cmd.words[1].parts[0]
        assert isinstance(subst2, CommandSubstitution)
        assert subst2.script.commands[0].words[0].parts[0].text == "set"

    def test_unmatched_rbracket_and_missing_rbracket(self) -> None:
        with pytest.raises(ParseError):
            parse_minitcl("puts ]")
        with pytest.raises(ParseError):
            parse_minitcl("puts [set x 1")

    def test_read_substitution_with_base_offset(self) -> None:
        text = "1 + [set a 2] + 3"
        script, next_idx = read_substitution(
            text, opening_index=4, base_offset=10, source_name="s.tcl"
        )
        assert next_idx == 13
        assert len(script.commands) == 1
        assert script.commands[0].words[0].span == Span(15, 18, "s.tcl")


class TestExprParserSLY:
    """Pruebas de ExprParser LALR(1), precedencia, CMD_SUBST y FunctionCall."""

    def test_lalr_has_zero_conflicts(self) -> None:
        assert not ExprParser._lrtable.sr_conflicts
        assert not ExprParser._lrtable.rr_conflicts

    def test_precedence_and_associativity(self) -> None:
        assert expr_shape(parse_minitcl_expr("2 + 3 * 4")) == ("+", 2, ("*", 3, 4))
        assert expr_shape(parse_minitcl_expr("10 - 3 - 2")) == ("-", ("-", 10, 3), 2)
        assert expr_shape(parse_minitcl_expr("8 / 2 * 3")) == ("*", ("/", 8, 2), 3)
        assert expr_shape(parse_minitcl_expr("2 ** 3 ** 2")) == ("**", 2, ("**", 3, 2))
        assert expr_shape(parse_minitcl_expr("-2 ** 2")) == ("-", ("**", 2, 2))
        assert expr_shape(parse_minitcl_expr("2 ** -3")) == ("**", 2, ("-", 3))
        assert expr_shape(parse_minitcl_expr("$x != 0 && 10 / $x > 1")) == (
            "&&",
            ("!=", "$x", 0),
            (">", ("/", 10, "$x"), 1),
        )
        assert expr_shape(parse_minitcl_expr('!(true || "a" eq "b")')) == (
            "!",
            ("||", True, ("eq", "a", "b")),
        )

    def test_cmd_subst_and_arrays_inside_expr(self) -> None:
        ast = parse_minitcl_expr("$a(3) + [doble 2]")
        assert expr_shape(ast) == ("+", "$a(3)", "[cmd:1]")
        assert isinstance(ast.right, SubstitutionExpr)
        assert ast.right.script.commands[0].words[0].parts[0].text == "doble"

    def test_short_circuit_ast_does_not_execute(self) -> None:
        ast = parse_minitcl_expr("0 && [error inesperado]")
        assert expr_shape(ast) == ("&&", 0, "[cmd:1]")

    def test_function_calls_zero_one_two_and_nested_arguments(self) -> None:
        # 0 argumentos
        rand_ast = parse_minitcl_expr("rand()")
        assert isinstance(rand_ast, FunctionCall)
        assert expr_shape(rand_ast) == ("call", "rand", ())
        assert rand_ast.span == Span(0, 6, "<expr>")

        # 1 y 2 argumentos anidados en llamada de 3 argumentos
        nested_ast = parse_minitcl_expr("max(abs(-10), sqrt($x), pow(2, 3))")
        assert expr_shape(nested_ast) == (
            "call",
            "max",
            (
                ("call", "abs", (("-", 10),)),
                ("call", "sqrt", ("$x",)),
                ("call", "pow", (2, 3)),
            ),
        )
        assert nested_ast.span == Span(0, 34, "<expr>")

        # Llamadas combinadas con CMD_SUBST [doble 2] y base_offset > 0
        mixed_ast = parse_minitcl_expr(
            "max(abs(-10), sqrt($x), [doble 2])",
            base_offset=10,
            source_name="mix.tcl",
        )
        assert isinstance(mixed_ast, FunctionCall)
        assert expr_shape(mixed_ast) == (
            "call",
            "max",
            (
                ("call", "abs", (("-", 10),)),
                ("call", "sqrt", ("$x",)),
                "[cmd:1]",
            ),
        )
        assert mixed_ast.span == Span(10, 44, "mix.tcl")
        assert isinstance(mixed_ast.arguments[2], SubstitutionExpr)
        assert mixed_ast.arguments[2].span == Span(34, 43, "mix.tcl")

    def test_invalid_expressions_and_bare_words_rejected(self) -> None:
        for bad in [
            "",
            "   ",
            "2 + ",
            "2 3",
            '"hola $x"',
            "palabra_suelta",
            "foo",
            "eqa",
            "trueish",
            "palabra_suelta + 1",
            "max(1, )",
            "max(1 2)",
            "(1 + 2",
        ]:
            with pytest.raises(ParseError):
                parse_minitcl_expr(bad)

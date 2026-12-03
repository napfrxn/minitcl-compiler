"""Analizador sintáctico LALR(1) con SLY para expresiones de MiniTcl 1.1."""

from __future__ import annotations

from dataclasses import replace

from sly import Parser

from minitcl.errors import ParseError, Span, cover, register_source
from minitcl.frontend.ast_nodes import (
    Binary,
    Constant,
    Expr,
    FunctionCall,
    SubstitutionExpr,
    Unary,
    VariableExpr,
)
from minitcl.frontend.expr_lexer import ExprLexer
from minitcl.frontend.script_parser import read_substitution


class ExprParser(Parser):
    """Analizador sintáctico LALR(1) con SLY para expresiones de MiniTcl 1.1."""

    tokens = ExprLexer.tokens
    start = "expression"

    def __init__(
        self,
        text: str = "",
        base_offset: int = 0,
        source_name: str = "<expr>",
    ) -> None:
        self.text = text
        self.base_offset = base_offset
        self.source_name = source_name

    def _tok_span(self, index: int, length: int) -> Span:
        start = self.base_offset + index
        return Span(start, start + length, self.source_name)

    @staticmethod
    def _binary(p) -> Binary:
        return Binary(
            operator=p[1],
            left=p[0],
            right=p[2],
            span=cover(p[0].span, p[2].span),
        )

    # 1. expression = logical_or
    @_("logical_or")
    def expression(self, p):
        return p.logical_or

    # 2. logical_or = logical_or "||" logical_and | logical_and
    @_("logical_or OR logical_and")
    def logical_or(self, p):
        return self._binary(p)

    @_("logical_and")
    def logical_or(self, p):
        return p.logical_and

    # 3. logical_and = logical_and "&&" equality | equality
    @_("logical_and AND equality")
    def logical_and(self, p):
        return self._binary(p)

    @_("equality")
    def logical_and(self, p):
        return p.equality

    # 4. equality = equality ("==" | "!=" | "eq" | "ne") relational | relational
    @_(
        "equality EQ relational",
        "equality NE relational",
        "equality STREQ relational",
        "equality STRNE relational",
    )
    def equality(self, p):
        return self._binary(p)

    @_("relational")
    def equality(self, p):
        return p.relational

    # 5. relational = relational ("<" | "<=" | ">" | ">=") additive | additive
    @_(
        "relational LT additive",
        "relational LE additive",
        "relational GT additive",
        "relational GE additive",
    )
    def relational(self, p):
        return self._binary(p)

    @_("additive")
    def relational(self, p):
        return p.additive

    # 6. additive = additive ("+" | "-") multiplicative | multiplicative
    @_("additive PLUS multiplicative", "additive MINUS multiplicative")
    def additive(self, p):
        return self._binary(p)

    @_("multiplicative")
    def additive(self, p):
        return p.multiplicative

    # 7. multiplicative = multiplicative ("*" | "/" | "%") unary | unary
    @_(
        "multiplicative TIMES unary",
        "multiplicative DIVIDE unary",
        "multiplicative MOD unary",
    )
    def multiplicative(self, p):
        return self._binary(p)

    @_("unary")
    def multiplicative(self, p):
        return p.unary

    # 8. unary = ("+" | "-" | "!") unary | power
    @_("PLUS unary", "MINUS unary", "NOT unary")
    def unary(self, p):
        op_span = self._tok_span(p.index, len(p[0]))
        return Unary(
            operator=p[0],
            operand=p.unary,
            span=cover(op_span, p.unary.span),
        )

    @_("power")
    def unary(self, p):
        return p.power

    # 9. power = primary "**" unary | primary (asociatividad derecha)
    @_("primary POWER unary")
    def power(self, p):
        return self._binary(p)

    @_("primary")
    def power(self, p):
        return p.primary

    # 10. primary = IDENT "(" arguments ")" | NUMBER | BOOL | VAR | STRING | CMD_SUBST | "(" expression ")"
    @_("IDENT LPAREN arguments RPAREN")
    def primary(self, p):
        name, ident_span = p.IDENT
        rparen_span = self._tok_span(p._slice[3].index, 1)
        return FunctionCall(
            name=name,
            arguments=p.arguments,
            span=cover(ident_span, rparen_span),
        )

    @_("")
    def arguments(self, p):
        return ()

    @_("argument_list")
    def arguments(self, p):
        return p.argument_list

    @_("expression")
    def argument_list(self, p):
        return (p.expression,)

    @_("argument_list COMMA expression")
    def argument_list(self, p):
        return p.argument_list + (p.expression,)

    @_("NUMBER")
    def primary(self, p):
        raw = p.NUMBER
        value = float(raw) if any(c in raw for c in ".eE") else int(raw)
        return Constant(value=value, span=self._tok_span(p.index, len(raw)))

    @_("BOOL")
    def primary(self, p):
        val, length = p.BOOL
        return Constant(value=val, span=self._tok_span(p.index, length))

    @_("STRING")
    def primary(self, p):
        val, span = p.STRING
        return Constant(value=val, span=span)

    @_("VAR")
    def primary(self, p):
        var_node = p.VAR
        return VariableExpr(variable=var_node, span=var_node.span)

    @_("CMD_SUBST")
    def primary(self, p):
        script_node, span = p.CMD_SUBST
        return SubstitutionExpr(script=script_node, span=span)

    @_("LPAREN expression RPAREN")
    def primary(self, p):
        open_span = self._tok_span(p.index, 1)
        close_span = self._tok_span(p._slice[2].index, 1)
        # Conservamos la expresión interior actualizando su span para cubrir paréntesis
        return replace(p.expression, span=cover(open_span, close_span))

    def error(self, token):
        if token is None:
            position = self.base_offset + len(self.text)
            raise ParseError(
                "Fin inesperado de expresión",
                Span(position, position, self.source_name),
            )
        position = self.base_offset + token.index
        raise ParseError(
            f"Token inesperado en expr: {token.type}",
            Span(position, position + 1, self.source_name),
        )


def parse_minitcl_expr(
    source: str,
    *,
    base_offset: int = 0,
    source_name: str = "<expr>",
) -> Expr:
    """
    Fachada común para analizar expresiones de MiniTcl 1.1.
    Crea instancias frescas de `ExprLexer` y `ExprParser` para soportar anidamiento seguro.
    """
    normalized = source.replace("\r\n", "\n").replace("\r", "\n")
    if base_offset == 0:
        register_source(source_name, normalized)
    if not normalized.strip():
        raise ParseError(
            "Expresión vacía no válida",
            Span(base_offset, base_offset + len(normalized), source_name),
        )
    lexer = ExprLexer(
        base_offset=base_offset,
        source_name=source_name,
        subst_callback=read_substitution,
    )
    parser = ExprParser(
        text=normalized,
        base_offset=base_offset,
        source_name=source_name,
    )
    result = parser.parse(lexer.tokenize(normalized))
    if result is None:
        raise ParseError(
            "Expresión inválida",
            Span(base_offset, base_offset + len(normalized), source_name),
        )
    return result


def expr_shape(node: Expr) -> object:
    """Proyección estructural del AST de expresiones sin depender de offsets."""
    if isinstance(node, Constant):
        return node.value
    if isinstance(node, VariableExpr):
        var = node.variable
        return f"${var.name}" if var.index is None else f"${var.name}({var.index})"
    if isinstance(node, SubstitutionExpr):
        return f"[cmd:{len(node.script.commands)}]"
    if isinstance(node, Unary):
        return (node.operator, expr_shape(node.operand))
    if isinstance(node, Binary):
        return (node.operator, expr_shape(node.left), expr_shape(node.right))
    if isinstance(node, FunctionCall):
        return ("call", node.name, tuple(expr_shape(arg) for arg in node.arguments))
    raise TypeError(type(node).__name__)


__all__ = ["ExprParser", "expr_shape", "parse_minitcl_expr"]

"""Traductor (lowering) del AST sintáctico y AnalysisResult al AST semántico (IR)."""

from __future__ import annotations

import re

from minitcl.errors import MiniTclError, Span, cover
from minitcl.frontend import ast_nodes as fe
from minitcl.frontend.command_analyzer import AnalysisResult
from minitcl.ir import nodes as ir

_TARGET_ARRAY_RE = re.compile(
    r"^([A-Za-z_][A-Za-z0-9_]*)\(([A-Za-z0-9_.\-:]+)\)$"
)

_SIMPLE_BUILTINS = frozenset({"list", "llength", "lindex", "split", "join"})


class ASTLowerer:
    """
    Convierte un `AnalysisResult` validado por el frontend 1.1 en un programa
    compuesto por nodos del IR (`minitcl.ir.nodes`).
    """

    def __init__(self, analysis: AnalysisResult) -> None:
        self.analysis = analysis
        self._handlers = {
            "set": self._lower_set,
            "unset": self._lower_unset,
            "incr": self._lower_incr,
            "append": self._lower_append,
            "puts": self._lower_puts,
            "expr": self._lower_expr_cmd,
            "if": self._lower_if,
            "while": self._lower_while,
            "for": self._lower_for,
            "foreach": self._lower_foreach,
            "proc": self._lower_proc,
            "return": self._lower_return,
            "break": self._lower_break,
            "continue": self._lower_continue,
            "global": self._lower_global,
            "catch": self._lower_catch,
            "error": self._lower_error,
            "lappend": self._lower_target_builtin,
            "lset": self._lower_target_builtin,
            "dict": self._lower_dict,
            "string": self._lower_string,
        }

    def lower(self) -> ir.Block:
        """Traduce el script raíz del `AnalysisResult` a un bloque IR."""
        return self.lower_script(self.analysis.script)

    def lower_script(self, script: fe.Script) -> ir.Block:
        """Traduce un `Script` del frontend en un `Block` del IR."""
        statements = [self.lower_command(cmd) for cmd in script.commands]
        return ir.Block(statements=statements, span=script.span)

    def lower_command(self, cmd: fe.Command) -> object:
        """Traduce un comando validado del frontend al nodo IR correspondiente."""
        first_word = cmd.words[0]
        cmd_name = self._literal_text(first_word)
        if cmd_name is None:
            raise MiniTclError(
                "No se puede bajar un comando sin nombre literal",
                first_word.span,
            )

        args = cmd.words[1:]
        handler = self._handlers.get(cmd_name)
        if handler is not None:
            return handler(cmd, cmd_name, args)

        if cmd_name in _SIMPLE_BUILTINS:
            return ir.BuiltinCall(
                name=cmd_name,
                subcommand=None,
                arguments=[self.lower_word(arg) for arg in args],
                span=cmd.span,
            )

        return ir.Call(
            name=cmd_name,
            arguments=[self.lower_word(arg) for arg in args],
            span=cmd.span,
        )

    def lower_word(self, word: fe.Word) -> object:
        """Traduce una palabra según el número de partes interpoladas."""
        if not word.parts:
            return ir.Literal("", span=word.span)
        if len(word.parts) == 1:
            return self.lower_part(word.parts[0])
        return ir.Join(
            parts=[self.lower_part(part) for part in word.parts],
            span=word.span,
        )

    def lower_part(self, part: fe.Part) -> object:
        """Traduce un fragmento `Literal`, `Variable` o `CommandSubstitution`."""
        if isinstance(part, fe.Literal):
            return ir.Literal(part.text, span=part.span)
        if isinstance(part, fe.Variable):
            if part.index is None:
                return ir.Var(part.name, span=part.span)
            return ir.ArrayGet(
                name=part.name,
                index=ir.Literal(part.index, span=part.span),
                span=part.span,
            )
        if isinstance(part, fe.CommandSubstitution):
            return self.lower_script(part.script)
        raise TypeError(f"Parte de palabra no soportada en lowering: {type(part).__name__}")

    def lower_expr(self, expr: fe.Expr) -> object:
        """Traduce una expresión SLY del frontend a nodos del IR."""
        if isinstance(expr, fe.Constant):
            return ir.Literal(expr.value, span=expr.span)
        if isinstance(expr, fe.VariableExpr):
            var = expr.variable
            if var.index is None:
                return ir.Var(var.name, span=expr.span)
            return ir.ArrayGet(
                name=var.name,
                index=ir.Literal(var.index, span=var.span),
                span=expr.span,
            )
        if isinstance(expr, fe.SubstitutionExpr):
            return self.lower_script(expr.script)
        if isinstance(expr, fe.Unary):
            return ir.Unary(
                op=expr.operator,
                operand=self.lower_expr(expr.operand),
                span=expr.span,
            )
        if isinstance(expr, fe.Binary):
            return ir.Binary(
                op=expr.operator,
                left=self.lower_expr(expr.left),
                right=self.lower_expr(expr.right),
                span=expr.span,
            )
        if isinstance(expr, fe.FunctionCall):
            return ir.FunctionCall(
                name=expr.name,
                arguments=[self.lower_expr(arg) for arg in expr.arguments],
                span=expr.span,
            )
        raise TypeError(f"Expresión no soportada en lowering: {type(expr).__name__}")

    # ------------------------------------------------------------------
    # Auxiliares internos de lookup y desdoblamiento de destinos
    # ------------------------------------------------------------------
    @staticmethod
    def _literal_text(word: fe.Word) -> str | None:
        if len(word.parts) == 1 and isinstance(word.parts[0], fe.Literal):
            return word.parts[0].text
        return None

    def _require_literal(self, word: fe.Word, context: str) -> str:
        txt = self._literal_text(word)
        if txt is None:
            raise MiniTclError(
                f"Se esperaba palabra literal en {context} durante lowering",
                word.span,
            )
        return txt

    def _split_target(self, word: fe.Word) -> tuple[str, ir.Literal | None]:
        txt = self._require_literal(word, "destino de variable")
        match = _TARGET_ARRAY_RE.match(txt)
        if not match:
            return txt, None
        name, index = match.group(1), match.group(2)
        idx_span = Span(
            word.span.start + len(name) + 1,
            word.span.end - 1,
            word.span.source,
        )
        return name, ir.Literal(index, span=idx_span)

    def _lower_target_node(self, word: fe.Word) -> ir.Var | ir.ArrayGet:
        name, index_lit = self._split_target(word)
        if index_lit is None:
            return ir.Var(name, span=word.span)
        return ir.ArrayGet(name, index_lit, span=word.span)

    def _lower_test_word(self, word: fe.Word) -> object:
        expr_ast = self.analysis.expressions.get(word.span)
        if expr_ast is None:
            raise MiniTclError(
                "Falta AST de expresión preanalizado para palabra entre llaves",
                word.span,
            )
        return self.lower_expr(expr_ast)

    def _lower_body_word(self, word: fe.Word) -> ir.Block:
        body_script = self.analysis.bodies.get(word.span)
        if body_script is None:
            raise MiniTclError(
                "Falta AST de bloque preanalizado para cuerpo entre llaves",
                word.span,
            )
        return self.lower_script(body_script)

    # ------------------------------------------------------------------
    # Manejadores de comandos
    # ------------------------------------------------------------------
    def _lower_set(
        self, cmd: fe.Command, _name: str, args: tuple[fe.Word, ...]
    ) -> object:
        name, index_lit = self._split_target(args[0])
        if len(args) == 1:
            if index_lit is None:
                return ir.Var(name, span=cmd.span)
            return ir.ArrayGet(name, index_lit, span=cmd.span)

        value = self.lower_word(args[1])
        if index_lit is None:
            return ir.Assign(name, value, span=cmd.span)
        return ir.ArraySet(name, index_lit, value, span=cmd.span)

    def _lower_unset(
        self, cmd: fe.Command, _name: str, args: tuple[fe.Word, ...]
    ) -> ir.Unset:
        name, index_lit = self._split_target(args[0])
        return ir.Unset(name, index=index_lit, span=cmd.span)

    def _lower_incr(
        self, cmd: fe.Command, _name: str, args: tuple[fe.Word, ...]
    ) -> ir.Incr:
        name, index_lit = self._split_target(args[0])
        amount = self.lower_word(args[1]) if len(args) == 2 else None
        return ir.Incr(name, index=index_lit, amount=amount, span=cmd.span)

    def _lower_append(
        self, cmd: fe.Command, _name: str, args: tuple[fe.Word, ...]
    ) -> ir.Append:
        name, index_lit = self._split_target(args[0])
        values = [self.lower_word(arg) for arg in args[1:]]
        return ir.Append(name, index=index_lit, values=values, span=cmd.span)

    def _lower_puts(
        self, cmd: fe.Command, _name: str, args: tuple[fe.Word, ...]
    ) -> ir.Print:
        if len(args) == 1:
            return ir.Print(self.lower_word(args[0]), newline=True, span=cmd.span)
        return ir.Print(self.lower_word(args[1]), newline=False, span=cmd.span)

    def _lower_expr_cmd(
        self, _cmd: fe.Command, _name: str, args: tuple[fe.Word, ...]
    ) -> object:
        return self._lower_test_word(args[0])

    def _lower_if(
        self, cmd: fe.Command, _name: str, args: tuple[fe.Word, ...]
    ) -> ir.If:
        clauses: list[tuple[fe.Word, fe.Word]] = []
        i = 0
        n = len(args)

        cond_w = args[i]
        i += 1
        if i < n and self._literal_text(args[i]) == "then" and args[i].mode == "bare":
            i += 1
        body_w = args[i]
        i += 1
        clauses.append((cond_w, body_w))

        while i < n and self._literal_text(args[i]) == "elseif" and args[i].mode == "bare":
            i += 1
            cond_w = args[i]
            i += 1
            if i < n and self._literal_text(args[i]) == "then" and args[i].mode == "bare":
                i += 1
            body_w = args[i]
            i += 1
            clauses.append((cond_w, body_w))

        else_word: fe.Word | None = None
        if i < n and self._literal_text(args[i]) == "else" and args[i].mode == "bare":
            i += 1
            else_word = args[i]

        else_block = (
            self._lower_body_word(else_word)
            if else_word is not None
            else ir.Block([], span=Span(cmd.span.end, cmd.span.end, cmd.span.source))
        )

        # Desazucara de atrás hacia adelante anidando `If` en `else_body`
        current_if: ir.If | None = None
        for idx in range(len(clauses) - 1, -1, -1):
            c_word, b_word = clauses[idx]
            end_span = else_block.span if else_block.span is not None else b_word.span
            node_span = cmd.span if idx == 0 else cover(c_word.span, end_span)
            current_if = ir.If(
                condition=self._lower_test_word(c_word),
                then_body=self._lower_body_word(b_word),
                else_body=else_block,
                span=node_span,
            )
            if idx > 0:
                else_block = ir.Block([current_if], span=current_if.span)

        assert current_if is not None
        return current_if

    def _lower_while(
        self, cmd: fe.Command, _name: str, args: tuple[fe.Word, ...]
    ) -> ir.While:
        return ir.While(
            condition=self._lower_test_word(args[0]),
            body=self._lower_body_word(args[1]),
            span=cmd.span,
        )

    def _lower_for(
        self, cmd: fe.Command, _name: str, args: tuple[fe.Word, ...]
    ) -> ir.For:
        return ir.For(
            init=self._lower_body_word(args[0]),
            condition=self._lower_test_word(args[1]),
            update=self._lower_body_word(args[2]),
            body=self._lower_body_word(args[3]),
            span=cmd.span,
        )

    def _lower_foreach(
        self, cmd: fe.Command, _name: str, args: tuple[fe.Word, ...]
    ) -> ir.Foreach:
        return ir.Foreach(
            name=self._require_literal(args[0], "foreach"),
            iterable=self.lower_word(args[1]),
            body=self._lower_body_word(args[2]),
            span=cmd.span,
        )

    def _lower_proc(
        self, cmd: fe.Command, _name: str, args: tuple[fe.Word, ...]
    ) -> ir.Proc:
        params = self.analysis.parameters.get(args[1].span)
        if params is None:
            raise MiniTclError(
                "Falta lista de parámetros preanalizada para 'proc'",
                args[1].span,
            )
        return ir.Proc(
            name=self._require_literal(args[0], "proc"),
            parameters=list(params),
            body=self._lower_body_word(args[2]),
            span=cmd.span,
        )

    def _lower_return(
        self, cmd: fe.Command, _name: str, args: tuple[fe.Word, ...]
    ) -> ir.Return:
        if args:
            return ir.Return(value=self.lower_word(args[0]), span=cmd.span)
        return ir.Return(span=cmd.span)

    def _lower_break(
        self, cmd: fe.Command, _name: str, _args: tuple[fe.Word, ...]
    ) -> ir.Break:
        return ir.Break(span=cmd.span)

    def _lower_continue(
        self, cmd: fe.Command, _name: str, _args: tuple[fe.Word, ...]
    ) -> ir.Continue:
        return ir.Continue(span=cmd.span)

    def _lower_global(
        self, cmd: fe.Command, _name: str, args: tuple[fe.Word, ...]
    ) -> ir.Global:
        return ir.Global(
            names=[self._require_literal(arg, "global") for arg in args],
            span=cmd.span,
        )

    def _lower_catch(
        self, cmd: fe.Command, _name: str, args: tuple[fe.Word, ...]
    ) -> ir.Catch:
        result_var = (
            self._require_literal(args[1], "catch") if len(args) == 2 else None
        )
        return ir.Catch(
            body=self._lower_body_word(args[0]),
            result_var=result_var,
            span=cmd.span,
        )

    def _lower_error(
        self, cmd: fe.Command, _name: str, args: tuple[fe.Word, ...]
    ) -> ir.ErrorCmd:
        return ir.ErrorCmd(message=self.lower_word(args[0]), span=cmd.span)

    def _lower_target_builtin(
        self, cmd: fe.Command, cmd_name: str, args: tuple[fe.Word, ...]
    ) -> ir.BuiltinCall:
        target = self._lower_target_node(args[0])
        rest = [self.lower_word(arg) for arg in args[1:]]
        return ir.BuiltinCall(
            name=cmd_name,
            subcommand=None,
            arguments=[target, *rest],
            span=cmd.span,
        )

    def _lower_dict(
        self, cmd: fe.Command, _name: str, args: tuple[fe.Word, ...]
    ) -> ir.BuiltinCall:
        sub = self._require_literal(args[0], "dict")
        if sub == "set":
            target = self._lower_target_node(args[1])
            rest = [self.lower_word(arg) for arg in args[2:]]
            return ir.BuiltinCall(
                name="dict",
                subcommand=sub,
                arguments=[target, *rest],
                span=cmd.span,
            )
        return ir.BuiltinCall(
            name="dict",
            subcommand=sub,
            arguments=[self.lower_word(arg) for arg in args[1:]],
            span=cmd.span,
        )

    def _lower_string(
        self, cmd: fe.Command, _name: str, args: tuple[fe.Word, ...]
    ) -> ir.BuiltinCall:
        sub = self._require_literal(args[0], "string")
        return ir.BuiltinCall(
            name="string",
            subcommand=sub,
            arguments=[self.lower_word(arg) for arg in args[1:]],
            span=cmd.span,
        )


def lower_program(analysis: AnalysisResult) -> ir.Block:
    """Traduce un `AnalysisResult` completo al AST semántico (IR) ejecutable."""
    return ASTLowerer(analysis).lower()


__all__ = ["ASTLowerer", "lower_program"]

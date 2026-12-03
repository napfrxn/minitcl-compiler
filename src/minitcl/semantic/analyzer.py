"""Analizador semántico de dos pasadas sobre el IR de MiniTcl 1.1."""

from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass

from minitcl.errors import SemanticError
from minitcl.frontend.command_analyzer import AnalysisResult
from minitcl.ir import nodes as ir
from minitcl.ir.lowerer import lower_program
from minitcl.semantic.symbols import SymbolKind, SymbolTable


@dataclass(frozen=True)
class _AnalysisContext:
    """Estado contextual de control durante la validación semántica."""

    in_proc: bool = False
    loop_depth: int = 0

    def enter_loop(self) -> _AnalysisContext:
        return _AnalysisContext(in_proc=self.in_proc, loop_depth=self.loop_depth + 1)

    def enter_proc(self) -> _AnalysisContext:
        # Las fronteras de proc aíslan los ciclos del llamador/entorno exterior
        return _AnalysisContext(in_proc=True, loop_depth=0)


class SemanticAnalyzer:
    """
    Ejecuta dos pasadas estáticas sobre el IR de MiniTcl 1.1:
    1) Recolección global de firmas `proc`.
    2) Validación contextual de flujo, `global`, aridad y consistencia escalar/arreglo.
    """

    def __init__(self) -> None:
        self.symbols = SymbolTable()
        self._validators = {
            ir.Var: self._validate_var,
            ir.Assign: self._validate_assign,
            ir.ArrayGet: self._validate_array_get,
            ir.ArraySet: self._validate_array_set,
            ir.While: self._validate_while,
            ir.For: self._validate_for,
            ir.Foreach: self._validate_foreach,
            ir.Proc: self._validate_proc,
            ir.Call: self._validate_call,
            ir.Return: self._validate_return,
            ir.Break: self._validate_break,
            ir.Continue: self._validate_continue,
            ir.Unset: self._validate_unset,
            ir.Incr: self._validate_incr,
            ir.Append: self._validate_append,
            ir.Global: self._validate_global,
            ir.Catch: self._validate_catch,
        }

    def analyze(self, program: ir.Block | AnalysisResult) -> SymbolTable:
        """Ejecuta las dos pasadas semánticas y retorna la `SymbolTable` resultante."""
        self.symbols = SymbolTable()
        block = (
            lower_program(program) if isinstance(program, AnalysisResult) else program
        )
        self._collect_procs(block)
        self._validate(block, _AnalysisContext())
        return self.symbols

    # ------------------------------------------------------------------
    # Pasada 1: Recolección global de firmas de procedimientos
    # ------------------------------------------------------------------
    def _collect_procs(self, node: object) -> None:
        if isinstance(node, ir.Proc):
            self.symbols.register_proc(node.name, node.parameters, node.span)
        if is_dataclass(node):
            for field_info in fields(node):
                if field_info.name == "span":
                    continue
                self._collect_procs(getattr(node, field_info.name))
        elif isinstance(node, (list, tuple)):
            for item in node:
                self._collect_procs(item)

    # ------------------------------------------------------------------
    # Pasada 2: Validación contextual y consistencia de símbolos
    # ------------------------------------------------------------------
    def _validate(self, node: object, ctx: _AnalysisContext) -> None:
        if isinstance(node, (list, tuple)):
            for item in node:
                self._validate(item, ctx)
            return
        if not is_dataclass(node):
            return

        validator = self._validators.get(type(node))
        if validator is not None:
            validator(node, ctx)
        else:
            self._validate_children(node, ctx)

    def _validate_children(self, node: object, ctx: _AnalysisContext) -> None:
        for field_info in fields(node):
            if field_info.name == "span":
                continue
            self._validate(getattr(node, field_info.name), ctx)

    def _validate_var(self, node: ir.Var, _ctx: _AnalysisContext) -> None:
        self.symbols.declare_symbol(node.name, SymbolKind.SCALAR, node.span)

    def _validate_assign(self, node: ir.Assign, ctx: _AnalysisContext) -> None:
        self._validate(node.value, ctx)
        self.symbols.declare_symbol(node.name, SymbolKind.SCALAR, node.span)

    def _validate_array_get(self, node: ir.ArrayGet, ctx: _AnalysisContext) -> None:
        self._validate(node.index, ctx)
        self.symbols.declare_symbol(node.name, SymbolKind.ARRAY, node.span)

    def _validate_array_set(self, node: ir.ArraySet, ctx: _AnalysisContext) -> None:
        self._validate(node.index, ctx)
        self._validate(node.value, ctx)
        self.symbols.declare_symbol(node.name, SymbolKind.ARRAY, node.span)

    def _validate_while(self, node: ir.While, ctx: _AnalysisContext) -> None:
        self._validate(node.condition, ctx)
        self._validate(node.body, ctx.enter_loop())

    def _validate_for(self, node: ir.For, ctx: _AnalysisContext) -> None:
        self._validate(node.init, ctx)
        self._validate(node.condition, ctx)
        loop_ctx = ctx.enter_loop()
        self._validate(node.body, loop_ctx)
        self._validate(node.update, loop_ctx)

    def _validate_foreach(self, node: ir.Foreach, ctx: _AnalysisContext) -> None:
        self._validate(node.iterable, ctx)
        self.symbols.declare_symbol(node.name, SymbolKind.SCALAR, node.span)
        self._validate(node.body, ctx.enter_loop())

    def _validate_proc(self, node: ir.Proc, ctx: _AnalysisContext) -> None:
        self.symbols.push_scope(f"proc:{node.name}")
        try:
            for param in node.parameters:
                self.symbols.declare_symbol(param, SymbolKind.SCALAR, node.span)
            self._validate(node.body, ctx.enter_proc())
        finally:
            self.symbols.pop_scope()

    def _validate_call(self, node: ir.Call, ctx: _AnalysisContext) -> None:
        for arg in node.arguments:
            self._validate(arg, ctx)
        signature = self.symbols.get_proc(node.name)
        if signature is not None and len(node.arguments) != len(signature.params):
            raise SemanticError(
                f"El procedimiento '{node.name}' espera {len(signature.params)} "
                f"argumento(s), recibió {len(node.arguments)}",
                node.span,
            )

    def _validate_return(self, node: ir.Return, ctx: _AnalysisContext) -> None:
        if not ctx.in_proc:
            raise SemanticError("'return' fuera de procedimiento", node.span)
        self._validate(node.value, ctx)

    def _validate_break(self, node: ir.Break, ctx: _AnalysisContext) -> None:
        if ctx.loop_depth <= 0:
            raise SemanticError("'break' fuera de ciclo", node.span)

    def _validate_continue(self, node: ir.Continue, ctx: _AnalysisContext) -> None:
        if ctx.loop_depth <= 0:
            raise SemanticError("'continue' fuera de ciclo", node.span)

    def _validate_unset(self, node: ir.Unset, ctx: _AnalysisContext) -> None:
        if node.index is not None:
            self._validate(node.index, ctx)
            self.symbols.declare_symbol(node.name, SymbolKind.ARRAY, node.span)
        else:
            # `unset nombre` puede eliminar tanto escalares como arreglos completos
            self.symbols.declare_symbol(node.name, SymbolKind.UNKNOWN, node.span)

    def _validate_incr(self, node: ir.Incr, ctx: _AnalysisContext) -> None:
        if node.amount is not None:
            self._validate(node.amount, ctx)
        if node.index is not None:
            self._validate(node.index, ctx)
            self.symbols.declare_symbol(node.name, SymbolKind.ARRAY, node.span)
        else:
            self.symbols.declare_symbol(node.name, SymbolKind.SCALAR, node.span)

    def _validate_append(self, node: ir.Append, ctx: _AnalysisContext) -> None:
        for value in node.values:
            self._validate(value, ctx)
        if node.index is not None:
            self._validate(node.index, ctx)
            self.symbols.declare_symbol(node.name, SymbolKind.ARRAY, node.span)
        else:
            self.symbols.declare_symbol(node.name, SymbolKind.SCALAR, node.span)

    def _validate_global(self, node: ir.Global, ctx: _AnalysisContext) -> None:
        if not ctx.in_proc:
            raise SemanticError(
                "'global' solo puede usarse dentro de un procedimiento",
                node.span,
            )
        for name in node.names:
            self.symbols.link_global(name, node.span)

    def _validate_catch(self, node: ir.Catch, ctx: _AnalysisContext) -> None:
        self._validate(node.body, ctx)
        if node.result_var is not None:
            self.symbols.declare_symbol(
                node.result_var, SymbolKind.SCALAR, node.span
            )


def analyze_semantics(program: ir.Block | AnalysisResult) -> SymbolTable:
    """Fachada principal de análisis semántico sobre `Block` o `AnalysisResult`."""
    return SemanticAnalyzer().analyze(program)


__all__ = ["SemanticAnalyzer", "analyze_semantics"]

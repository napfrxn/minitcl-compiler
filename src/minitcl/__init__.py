"""Paquete principal y fachada unificada del compilador e intérprete MiniTcl 1.1."""

from __future__ import annotations

from minitcl.errors import (
    MiniTclError,
    MiniTclRuntimeError,
    ParseError,
    SemanticError,
    Span,
    cover,
    offset_to_line_col,
    register_source,
)
from minitcl.frontend.command_analyzer import analyze_minitcl
from minitcl.ir.lowerer import lower_program
from minitcl.ir.nodes import Block
from minitcl.runtime.interpreter import MiniTcl, RunResult
from minitcl.semantic.analyzer import SemanticAnalyzer

__version__ = "0.1.0"


def compile_source(source: str, source_name: str = "<input>") -> Block:
    """Compila código fuente MiniTcl 1.1: frontend, lowering al IR y análisis semántico."""
    analysis = analyze_minitcl(source, source_name=source_name)
    ir_block = lower_program(analysis)
    SemanticAnalyzer().analyze(ir_block)
    return ir_block


def run_source(
    source: str,
    source_name: str = "<input>",
    max_steps: int = 10000,
    max_depth: int = 80,
) -> RunResult:
    """Compila y ejecuta código fuente MiniTcl 1.1 devolviendo su `RunResult`."""
    ir_block = compile_source(source, source_name=source_name)
    return MiniTcl(max_steps=max_steps, max_depth=max_depth).run(ir_block)


__all__ = [
    "__version__",
    "Block",
    "MiniTcl",
    "MiniTclError",
    "MiniTclRuntimeError",
    "ParseError",
    "RunResult",
    "SemanticError",
    "Span",
    "compile_source",
    "cover",
    "offset_to_line_col",
    "register_source",
    "run_source",
]

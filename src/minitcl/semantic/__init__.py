"""Subpaquete de análisis semántico estático y tabla de símbolos para MiniTcl 1.1."""

from minitcl.semantic.analyzer import SemanticAnalyzer, analyze_semantics
from minitcl.semantic.symbols import (
    ProcSignature,
    Scope,
    SymbolEntry,
    SymbolKind,
    SymbolTable,
)

__all__ = [
    "ProcSignature",
    "Scope",
    "SemanticAnalyzer",
    "SymbolEntry",
    "SymbolKind",
    "SymbolTable",
    "analyze_semantics",
]

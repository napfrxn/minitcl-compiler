"""Subpaquete de ejecución (entorno, funciones, builtins e intérprete) para MiniTcl 1.1."""

from minitcl.runtime.builtins import coerce_dict, coerce_list, execute_builtin
from minitcl.runtime.environment import Environment
from minitcl.runtime.interpreter import (
    BreakSignal,
    ContinueSignal,
    Interpreter,
    MiniTcl,
    ReturnSignal,
    RunResult,
)
from minitcl.runtime.math_funcs import ARITIES, UNARY, MathFunctions
from minitcl.runtime.values import TclDict, ValueOps, boolean, integer, number, stringify

__all__ = [
    "ARITIES",
    "BreakSignal",
    "ContinueSignal",
    "Environment",
    "Interpreter",
    "MathFunctions",
    "MiniTcl",
    "ReturnSignal",
    "RunResult",
    "TclDict",
    "UNARY",
    "ValueOps",
    "boolean",
    "coerce_dict",
    "coerce_list",
    "execute_builtin",
    "integer",
    "number",
    "stringify",
]

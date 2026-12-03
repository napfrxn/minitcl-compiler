"""Registro de las 31 funciones matemáticas y de conversión de `expr` en MiniTcl 1.1."""

from __future__ import annotations

import math
import time
from collections.abc import Sequence

from minitcl.errors import MiniTclRuntimeError, Span
from minitcl.runtime.values import ValueOps

UNARY = {
    name: getattr(math, name)
    for name in (
        "acos",
        "asin",
        "atan",
        "cos",
        "cosh",
        "exp",
        "log",
        "log10",
        "sin",
        "sinh",
        "sqrt",
        "tan",
        "tanh",
    )
}

ARITIES: dict[str, tuple[int, int | None]] = {
    name: (1, 1)
    for name in (
        *UNARY,
        "abs",
        "bool",
        "ceil",
        "double",
        "entier",
        "floor",
        "int",
        "isqrt",
        "round",
        "srand",
        "wide",
    )
}
ARITIES.update({name: (2, 2) for name in ("atan2", "fmod", "hypot", "pow")})
ARITIES.update({"rand": (0, 0), "min": (1, None), "max": (1, None)})


class MathFunctions:
    """Registro explícito de las 31 funciones de `expr` con semilla LCG independiente."""

    def __init__(self) -> None:
        self.seed = time.time_ns() % 2147483646 + 1

    def _rand(self) -> float:
        self.seed = (16807 * self.seed) % 2147483647
        return self.seed / 2147483647.0

    def call(
        self,
        name: str,
        values: Sequence[object],
        context: ValueOps | None = None,
        span: Span | None = None,
    ) -> int | float:
        """Valida aridad y dominio de `name`, ejecuta la función y retorna número finito."""
        ctx = context if context is not None else ValueOps()
        if name not in ARITIES:
            raise MiniTclRuntimeError(f"Función matemática desconocida: {name}", span)

        minimum, maximum = ARITIES[name]
        if len(values) < minimum or (maximum is not None and len(values) > maximum):
            expected = str(minimum) if minimum == maximum else f"al menos {minimum}"
            raise MiniTclRuntimeError(
                f"{name} requiere {expected} argumentos; llegaron {len(values)}",
                span,
            )

        try:
            if name == "bool":
                val = values[0]
                if isinstance(val, str):
                    low = val.lower()
                    choices = {
                        "true": 1,
                        "yes": 1,
                        "on": 1,
                        "false": 0,
                        "no": 0,
                        "off": 0,
                    }
                    matches = {
                        res
                        for word, res in choices.items()
                        if low and word.startswith(low)
                    }
                    if len(matches) == 1:
                        return matches.pop()
                return int(ctx.boolean(val, span))

            args = [ctx.number(v, span) for v in values]

            if name in UNARY:
                result: int | float = UNARY[name](*args)
            elif name == "abs":
                result = abs(args[0])
            elif name in ("min", "max"):
                result = (min if name == "min" else max)(args)
            elif name in ("ceil", "floor"):
                fn = math.ceil if name == "ceil" else math.floor
                result = float(fn(args[0]))
            elif name == "double":
                result = float(args[0])
            elif name in ("entier", "int", "wide"):
                result = int(args[0])
                # Perfil Tcl 8.6 de 64 bits con signo para `int` y `wide`
                if name != "entier":
                    result = (result + 2**63) % 2**64 - 2**63
            elif name == "round":
                x = args[0]
                if isinstance(x, int):
                    result = x
                else:
                    result = math.trunc(x)
                    fraction = x - result
                    if fraction >= 0.5:
                        result += 1
                    elif fraction <= -0.5:
                        result -= 1
            elif name == "isqrt":
                if args[0] < 0:
                    raise ValueError("isqrt requiere argumento no negativo")
                result = math.isqrt(int(args[0]))
            elif name == "atan2":
                if args[0] == 0 and args[1] == 0:
                    raise ValueError("atan2 no admite ambos argumentos cero")
                result = math.atan2(*args)
            elif name in ("fmod", "hypot", "pow"):
                result = getattr(math, name)(*args)
            elif name == "srand":
                seed = ctx.integer(values[0], span)
                self.seed = seed % 2147483647 or 1
                result = self._rand()
            else:  # rand
                result = self._rand()

            return ctx.number(result, span)
        except (ValueError, OverflowError, ZeroDivisionError) as exc:
            raise MiniTclRuntimeError(
                f"{name}: argumento fuera de dominio o resultado fuera de rango ({exc})",
                span,
            ) from exc


__all__ = ["ARITIES", "MathFunctions", "UNARY"]

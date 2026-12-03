"""Intérprete tree-walk basado en `multimethod.multimeta` para MiniTcl 1.1."""

# IMPORTANTE: No activar anotaciones diferidas (`__future__.annotations`) en este
# módulo para no romper el despacho dinámico por tipo de `multimethod.multimeta`.

from dataclasses import dataclass, field
import operator

from multimethod import multimeta

from minitcl.errors import MiniTclError, MiniTclRuntimeError, ParseError, Span
from minitcl.frontend.lists import parse_list
from minitcl.ir.nodes import (
    Append,
    ArrayGet,
    ArraySet,
    Assign,
    Binary,
    Block,
    Break,
    BuiltinCall,
    Call,
    Catch,
    Continue,
    ErrorCmd,
    For,
    Foreach,
    FunctionCall,
    Global,
    If,
    Incr,
    Join,
    ListExpr,
    Literal,
    MathCall,
    Print,
    Proc,
    Return,
    Unary,
    Unset,
    Var,
    While,
)
from minitcl.runtime.builtins import execute_builtin
from minitcl.runtime.environment import Environment
from minitcl.runtime.math_funcs import MathFunctions
from minitcl.runtime.values import ValueOps

_MISSING = object()

_NUMERIC_OPS = {
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "/": operator.truediv,
    "**": operator.pow,
    "<": operator.lt,
    "<=": operator.le,
    ">": operator.gt,
    ">=": operator.ge,
}


class ReturnSignal(Exception):
    """Señal interna de retorno desde un procedimiento."""

    def __init__(self, value: object, span: Span | None = None) -> None:
        self.value = value
        self.span = span


class BreakSignal(Exception):
    """Señal interna de interrupción de ciclo (`break`)."""

    def __init__(self, span: Span | None = None) -> None:
        self.span = span


class ContinueSignal(Exception):
    """Señal interna de salto a la siguiente iteración (`continue`)."""

    def __init__(self, span: Span | None = None) -> None:
        self.span = span


@dataclass
class RunResult:
    """Resultado de ejecutar un programa en la fachada `MiniTcl`."""

    value: object
    output: list[str]
    raw_output: list[str] = field(default_factory=list, compare=False)

    @property
    def text_output(self) -> str:
        """Cadena completa de salida respetando `puts -nonewline`."""
        return "".join(self.raw_output)


class Interpreter(metaclass=multimeta):
    """Intérprete tree-walk para el IR de MiniTcl 1.1 y el taller 70/30."""

    def __init__(
        self,
        max_steps: int = 10000,
        max_depth: int = 80,
        *,
        strict_workshop_mode: bool = False,
    ) -> None:
        self.env = Environment()
        self.procedures: dict[str, Proc] = {}
        self.output: list[str] = []
        self.raw_output: list[str] = []
        self._open_line = False
        self.steps = 0
        self.max_steps = max_steps
        self.max_depth = max_depth
        self.strict_workshop_mode = strict_workshop_mode
        self.math_functions = MathFunctions()
        self.values = ValueOps(strict_numbers=strict_workshop_mode)

    def reset_output_state(self) -> None:
        """Reinicia los acumuladores de salida manteniendo la lista `output`."""
        self.output.clear()
        self.raw_output.clear()
        self._open_line = False

    def tick(self, span: Span | None = None) -> None:
        """Contabiliza un paso de ejecución y detiene ciclos infinitos."""
        self.steps += 1
        if self.steps > self.max_steps:
            raise MiniTclRuntimeError("Presupuesto de pasos agotado", span)

    def visit(self, nodo: Literal) -> object:
        self.tick(nodo.span)
        return nodo.value

    def visit(self, nodo: Var) -> object:
        self.tick(nodo.span)
        return self.env.get(nodo.name, nodo.span)

    def visit(self, nodo: Block) -> object:
        self.tick(nodo.span)
        result: object = ""
        for statement in nodo.statements:
            result = self.visit(statement)
        return result

    def visit(self, nodo: Assign) -> object:
        self.tick(nodo.span)
        return self.env.set(nodo.name, self.visit(nodo.value), nodo.span)

    def visit(self, nodo: Join) -> str:
        self.tick(nodo.span)
        return "".join(
            self.values.stringify(self.visit(part), nodo.span) for part in nodo.parts
        )

    def visit(self, nodo: ListExpr) -> list:
        self.tick(nodo.span)
        return [self.visit(item) for item in nodo.items]

    def visit(self, nodo: Print) -> str:
        self.tick(nodo.span)
        text = self.values.stringify(self.visit(nodo.value), nodo.span)
        if self._open_line:
            self.output[-1] += text
        else:
            self.output.append(text)
        self._open_line = not nodo.newline
        self.raw_output.append(text + ("\n" if nodo.newline else ""))
        return ""

    def visit(self, nodo: Unary) -> int | float:
        self.tick(nodo.span)
        if nodo.op == "!":
            return int(not self.values.boolean(self.visit(nodo.operand), nodo.span))
        value = self.values.number(self.visit(nodo.operand), nodo.span)
        if nodo.op == "+":
            return +value
        if nodo.op == "-":
            return -value
        raise MiniTclRuntimeError(f"Operador unario desconocido: {nodo.op}", nodo.span)

    def visit(self, nodo: Binary) -> int | float:
        self.tick(nodo.span)
        if nodo.op in ("&&", "||"):
            return self.logic(nodo)

        left_val = self.visit(nodo.left)
        right_val = self.visit(nodo.right)

        if nodo.op in ("eq", "ne"):
            same = (
                self.values.stringify(left_val, nodo.span)
                == self.values.stringify(right_val, nodo.span)
            )
            return int(same if nodo.op == "eq" else not same)

        if nodo.op in ("==", "!="):
            if self.strict_workshop_mode:
                same = (
                    self.values.number(left_val, nodo.span)
                    == self.values.number(right_val, nodo.span)
                )
            else:
                try:
                    same = (
                        self.values.number(left_val, nodo.span)
                        == self.values.number(right_val, nodo.span)
                    )
                except MiniTclError:
                    same = (
                        self.values.stringify(left_val, nodo.span)
                        == self.values.stringify(right_val, nodo.span)
                    )
            return int(same if nodo.op == "==" else not same)

        if nodo.op == "%":
            a = self.values.integer(left_val, nodo.span)
            b = self.values.integer(right_val, nodo.span)
            if b == 0:
                raise MiniTclRuntimeError("Módulo por cero", nodo.span)
            return a - (a // b) * b

        if nodo.op not in _NUMERIC_OPS:
            raise MiniTclRuntimeError(f"Operador desconocido: {nodo.op}", nodo.span)

        a_num = self.values.number(left_val, nodo.span)
        b_num = self.values.number(right_val, nodo.span)
        if nodo.op == "/" and b_num == 0:
            raise MiniTclRuntimeError("División por cero", nodo.span)

        try:
            result = _NUMERIC_OPS[nodo.op](a_num, b_num)
        except (ArithmeticError, ValueError) as exc:
            raise MiniTclRuntimeError(str(exc), nodo.span) from None

        if isinstance(result, complex):
            raise MiniTclRuntimeError("Resultado complejo no admitido", nodo.span)
        if isinstance(result, bool):
            return int(result)
        return self.values.number(result, nodo.span)

    def logic(self, nodo: Binary) -> int:
        """Evalúa `&&` y `||` con cortocircuito estricto retornando 0 o 1."""
        left_truth = self.values.boolean(self.visit(nodo.left), nodo.span)
        if nodo.op == "&&":
            if not left_truth:
                return 0
            return int(self.values.boolean(self.visit(nodo.right), nodo.span))
        if left_truth:
            return 1
        return int(self.values.boolean(self.visit(nodo.right), nodo.span))

    def visit(self, nodo: MathCall) -> int | float:
        self.tick(nodo.span)
        arg_val = self.visit(nodo.argument)
        return self.math_functions.call(nodo.name, [arg_val], self.values, nodo.span)

    def visit(self, nodo: FunctionCall) -> int | float:
        self.tick(nodo.span)
        arg_values = [self.visit(arg) for arg in nodo.arguments]
        return self.math_functions.call(nodo.name, arg_values, self.values, nodo.span)

    def visit(self, nodo: If) -> object:
        self.tick(nodo.span)
        branch = (
            nodo.then_body
            if self.values.boolean(self.visit(nodo.condition), nodo.span)
            else nodo.else_body
        )
        result = self.visit(branch)
        if self.strict_workshop_mode:
            return ""
        return result

    def visit(self, nodo: Proc) -> str:
        self.tick(nodo.span)
        if len(set(nodo.parameters)) != len(nodo.parameters):
            raise MiniTclRuntimeError("Parámetros repetidos", nodo.span)
        self.procedures[nodo.name] = nodo
        return ""

    def visit(self, nodo: Return) -> None:
        self.tick(nodo.span)
        raise ReturnSignal(self.visit(nodo.value), span=nodo.span)

    def visit(self, nodo: Break) -> None:
        self.tick(nodo.span)
        raise BreakSignal(span=nodo.span)

    def visit(self, nodo: Continue) -> None:
        self.tick(nodo.span)
        raise ContinueSignal(span=nodo.span)

    def visit(self, nodo: ArrayGet) -> object:
        self.tick(nodo.span)
        key = self.values.stringify(self.visit(nodo.index), nodo.span)
        return self.env.array_get(nodo.name, key, nodo.span)

    def visit(self, nodo: ArraySet) -> object:
        self.tick(nodo.span)
        key = self.values.stringify(self.visit(nodo.index), nodo.span)
        value = self.visit(nodo.value)
        return self.env.array_set(nodo.name, key, value, nodo.span)

    def visit(self, nodo: While) -> str:
        self.tick(nodo.span)
        while self.values.boolean(self.visit(nodo.condition), nodo.span):
            self.tick(nodo.span)
            try:
                self.visit(nodo.body)
            except ContinueSignal:
                continue
            except BreakSignal:
                break
        return ""

    def visit(self, nodo: For) -> str:
        self.tick(nodo.span)
        self.visit(nodo.init)
        while self.values.boolean(self.visit(nodo.condition), nodo.span):
            self.tick(nodo.span)
            try:
                self.visit(nodo.body)
            except ContinueSignal:
                pass
            except BreakSignal:
                break
            try:
                self.visit(nodo.update)
            except ContinueSignal:
                continue
            except BreakSignal:
                break
        return ""

    def visit(self, nodo: Foreach) -> str:
        self.tick(nodo.span)
        raw_iterable = self.visit(nodo.iterable)
        if self.strict_workshop_mode:
            if not isinstance(raw_iterable, list):
                raise MiniTclRuntimeError("Se esperaba una lista en foreach", nodo.span)
            items = list(raw_iterable)
        else:
            if isinstance(raw_iterable, list):
                items = list(raw_iterable)
            elif isinstance(raw_iterable, str):
                try:
                    items = list(parse_list(raw_iterable))
                except ParseError as exc:
                    raise MiniTclRuntimeError(exc.message, nodo.span) from exc
            else:
                raise MiniTclRuntimeError("Se esperaba una lista en foreach", nodo.span)

        for item in items:
            self.tick(nodo.span)
            self.env.set(nodo.name, item, nodo.span)
            try:
                self.visit(nodo.body)
            except ContinueSignal:
                continue
            except BreakSignal:
                break
        return ""

    def visit(self, nodo: Call) -> object:
        self.tick(nodo.span)
        if nodo.name not in self.procedures:
            raise MiniTclRuntimeError(
                f"Procedimiento no definido: {nodo.name}", nodo.span
            )
        proc = self.procedures[nodo.name]
        if len(nodo.arguments) != len(proc.parameters):
            raise MiniTclRuntimeError(
                f"El procedimiento '{nodo.name}' espera {len(proc.parameters)} "
                f"argumento(s), recibió {len(nodo.arguments)}",
                nodo.span,
            )
        if len(self.env.frames) - 1 >= self.max_depth:
            raise MiniTclRuntimeError(
                f"Profundidad máxima de llamadas excedida ({self.max_depth})",
                nodo.span,
            )

        # Evalúa los argumentos de izquierda a derecha en el marco del llamador
        arg_values = [self.visit(arg) for arg in nodo.arguments]
        local_frame = dict(zip(proc.parameters, arg_values))

        self.env.push_frame(local_frame)
        try:
            return self.visit(proc.body)
        except ReturnSignal as signal:
            return signal.value
        except (BreakSignal, ContinueSignal) as sig:
            raise MiniTclRuntimeError(
                "Señal de ciclo ('break'/'continue') no puede escapar de un procedimiento",
                sig.span or nodo.span,
            ) from None
        finally:
            self.env.pop_frame()

    def visit(self, nodo: Unset) -> str:
        self.tick(nodo.span)
        if nodo.index is not None:
            key = self.values.stringify(self.visit(nodo.index), nodo.span)
            self.env.array_unset(nodo.name, key, nodo.span)
        else:
            self.env.unset(nodo.name, nodo.span)
        return ""

    def visit(self, nodo: Incr) -> int:
        self.tick(nodo.span)
        delta = (
            self.values.integer(self.visit(nodo.amount), nodo.span)
            if nodo.amount is not None
            else 1
        )
        key = (
            self.values.stringify(self.visit(nodo.index), nodo.span)
            if nodo.index is not None
            else None
        )
        current = self.values.integer(
            self.env.read_slot(nodo.name, key, nodo.span),
            nodo.span,
        )
        updated = current + delta
        self.env.write_slot(nodo.name, key, updated, nodo.span)
        return updated

    def visit(self, nodo: Append) -> str:
        self.tick(nodo.span)
        key = (
            self.values.stringify(self.visit(nodo.index), nodo.span)
            if nodo.index is not None
            else None
        )
        suffix = "".join(
            self.values.stringify(self.visit(val), nodo.span) for val in nodo.values
        )
        existing = self.env.read_slot(nodo.name, key, nodo.span, default=_MISSING)
        prev = "" if existing is _MISSING else self.values.stringify(existing, nodo.span)
        updated = prev + suffix
        self.env.write_slot(nodo.name, key, updated, nodo.span)
        return updated

    def visit(self, nodo: Global) -> str:
        self.tick(nodo.span)
        for name in nodo.names:
            self.env.link_global(name, nodo.span)
        return ""

    def visit(self, nodo: Catch) -> int:
        self.tick(nodo.span)
        code = 0
        try:
            result: object = self.visit(nodo.body)
        except (ReturnSignal, BreakSignal, ContinueSignal):
            raise
        except MiniTclError as err:
            code = 1
            result = str(err)

        if nodo.result_var is not None:
            self.env.set(nodo.result_var, result, nodo.span)
        return code

    def visit(self, nodo: ErrorCmd) -> None:
        self.tick(nodo.span)
        message = self.values.stringify(self.visit(nodo.message), nodo.span)
        raise MiniTclRuntimeError(message, nodo.span)

    def visit(self, nodo: BuiltinCall) -> object:
        self.tick(nodo.span)
        return execute_builtin(nodo, self)


class MiniTcl:
    """Fachada principal de ejecución del intérprete MiniTcl 1.1."""

    def __init__(
        self,
        max_steps: int = 10000,
        max_depth: int = 80,
        *,
        strict_workshop_mode: bool = False,
    ) -> None:
        self.interpreter = Interpreter(
            max_steps=max_steps,
            max_depth=max_depth,
            strict_workshop_mode=strict_workshop_mode,
        )

    def run(self, program: Block) -> RunResult:
        """Ejecuta `program` conservando el entorno entre invocaciones."""
        engine = self.interpreter
        engine.reset_output_state()
        engine.steps = 0
        try:
            value = engine.visit(program)
        except ReturnSignal as sig:
            raise MiniTclRuntimeError("return fuera de procedimiento", sig.span) from None
        except BreakSignal as sig:
            raise MiniTclRuntimeError("break fuera de ciclo", sig.span) from None
        except ContinueSignal as sig:
            raise MiniTclRuntimeError("continue fuera de ciclo", sig.span) from None
        return RunResult(value, engine.output.copy(), engine.raw_output.copy())


__all__ = [
    "BreakSignal",
    "ContinueSignal",
    "Interpreter",
    "MiniTcl",
    "ReturnSignal",
    "RunResult",
]

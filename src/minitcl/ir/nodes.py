"""Nodos del AST semántico (IR) para MiniTcl 1.1 y el intérprete tree-walk."""

# IMPORTANTE: No activar anotaciones diferidas (`__future__.annotations`) en este
# módulo para preservar los tipos reales en tiempo de ejecución usados por `multimeta`.

from dataclasses import dataclass, field

from minitcl.errors import Span


@dataclass
class Literal:
    """Valor literal en el IR (número, cadena o booleano)."""

    value: object
    span: Span | None = field(default=None, compare=False)


@dataclass
class Var:
    """Lectura de una variable escalar."""

    name: str
    span: Span | None = field(default=None, compare=False)


@dataclass
class Binary:
    """Operación binaria en una expresión."""

    op: str
    left: object
    right: object
    span: Span | None = field(default=None, compare=False)


@dataclass
class Unary:
    """Operación unaria en una expresión."""

    op: str
    operand: object
    span: Span | None = field(default=None, compare=False)


@dataclass
class MathCall:
    """Llamada matemática unaria compatible con el contrato del taller 70/30."""

    name: str
    argument: object
    span: Span | None = field(default=None, compare=False)


@dataclass
class FunctionCall:
    """Llamada a función matemática o de conversión con 0 o más argumentos."""

    name: str
    arguments: list
    span: Span | None = field(default=None, compare=False)


@dataclass
class Join:
    """Concatenación de partes interpoladas dentro de una palabra."""

    parts: list
    span: Span | None = field(default=None, compare=False)


@dataclass
class ListExpr:
    """Construcción directa de una lista de valores en el IR."""

    items: list
    span: Span | None = field(default=None, compare=False)


@dataclass
class Block:
    """Bloque secuencial de instrucciones."""

    statements: list
    span: Span | None = field(default=None, compare=False)


@dataclass
class Assign:
    """Asignación a una variable escalar."""

    name: str
    value: object
    span: Span | None = field(default=None, compare=False)


@dataclass
class ArrayGet:
    """Lectura de una clave en un arreglo asociativo."""

    name: str
    index: object
    span: Span | None = field(default=None, compare=False)


@dataclass
class ArraySet:
    """Escritura de una clave en un arreglo asociativo."""

    name: str
    index: object
    value: object
    span: Span | None = field(default=None, compare=False)


@dataclass
class Print:
    """Salida estándar mediante `puts` (con soporte para `-nonewline`)."""

    value: object
    newline: bool = True
    span: Span | None = field(default=None, compare=False)


@dataclass
class If:
    """Condicional con rama verdadera y rama falsa (puede anidar `elseif`)."""

    condition: object
    then_body: Block
    else_body: Block = field(default_factory=lambda: Block([]))
    span: Span | None = field(default=None, compare=False)


@dataclass
class While:
    """Ciclo condicional `while`."""

    condition: object
    body: Block
    span: Span | None = field(default=None, compare=False)


@dataclass
class For:
    """Ciclo `for` con inicialización, condición, actualización y cuerpo."""

    init: Block
    condition: object
    update: Block
    body: Block
    span: Span | None = field(default=None, compare=False)


@dataclass
class Foreach:
    """Iteración sobre los elementos de una lista."""

    name: str
    iterable: object
    body: Block
    span: Span | None = field(default=None, compare=False)


@dataclass
class Proc:
    """Declaración de procedimiento definido por el usuario."""

    name: str
    parameters: list[str]
    body: Block
    span: Span | None = field(default=None, compare=False)


@dataclass
class Call:
    """Invocación de procedimiento definido por el usuario."""

    name: str
    arguments: list
    span: Span | None = field(default=None, compare=False)


@dataclass
class Return:
    """Retorno explícito desde un procedimiento."""

    value: object = field(default_factory=lambda: Literal(""))
    span: Span | None = field(default=None, compare=False)


@dataclass
class Break:
    """Interrupción inmediata del ciclo más interno."""

    span: Span | None = field(default=None, compare=False)


@dataclass
class Continue:
    """Salto a la siguiente iteración del ciclo más interno."""

    span: Span | None = field(default=None, compare=False)


@dataclass
class Unset:
    """Eliminación de una variable escalar o entrada de arreglo."""

    name: str
    index: object = None
    span: Span | None = field(default=None, compare=False)


@dataclass
class Incr:
    """Incremento numérico de una variable escalar o elemento de arreglo."""

    name: str
    index: object = None
    amount: object = None
    span: Span | None = field(default=None, compare=False)


@dataclass
class Append:
    """Concatenación de texto sobre una variable escalar o elemento de arreglo."""

    name: str
    index: object = None
    values: list = field(default_factory=list)
    span: Span | None = field(default=None, compare=False)


@dataclass
class Global:
    """Vinculación de variables del marco global en un procedimiento."""

    names: list[str]
    span: Span | None = field(default=None, compare=False)


@dataclass
class Catch:
    """Captura protegida de errores durante la ejecución de un bloque."""

    body: Block
    result_var: str | None = None
    span: Span | None = field(default=None, compare=False)


@dataclass
class ErrorCmd:
    """Lanzamiento explícito de un error de usuario mediante `error`."""

    message: object
    span: Span | None = field(default=None, compare=False)


@dataclass
class BuiltinCall:
    """Invocación a comandos incorporados de listas, diccionarios y cadenas."""

    name: str
    subcommand: str | None
    arguments: list
    span: Span | None = field(default=None, compare=False)


__all__ = [
    "Append",
    "ArrayGet",
    "ArraySet",
    "Assign",
    "Binary",
    "Block",
    "Break",
    "BuiltinCall",
    "Call",
    "Catch",
    "Continue",
    "ErrorCmd",
    "For",
    "Foreach",
    "FunctionCall",
    "Global",
    "If",
    "Incr",
    "Join",
    "ListExpr",
    "Literal",
    "MathCall",
    "Print",
    "Proc",
    "Return",
    "Unary",
    "Unset",
    "Var",
    "While",
]

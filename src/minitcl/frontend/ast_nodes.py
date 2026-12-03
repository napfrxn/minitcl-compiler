"""Nodos del AST de scripts y expresiones, tokens y cursor de lectura de MiniTcl 1.1."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, fields, is_dataclass
from typing import Literal as Mode

from minitcl.errors import ParseError, Span, cover, register_source


@dataclass(frozen=True, kw_only=True)
class Node:
    """Nodo base del AST con información de posición en el código fuente."""

    span: Span


@dataclass(frozen=True)
class Literal(Node):
    """Fragmento literal de texto dentro de una palabra."""

    text: str


@dataclass(frozen=True)
class Variable(Node):
    """Referencia a una variable escalar o entrada de arreglo asociativo."""

    name: str
    index: str | None = None


@dataclass(frozen=True)
class CommandSubstitution(Node):
    """Sustitución de comando delimitada por corchetes `[...]`."""

    script: Script


Part = Literal | Variable | CommandSubstitution


@dataclass(frozen=True)
class Word(Node):
    """Palabra de un comando compuesta por partes y modo de entrecomillado."""

    parts: tuple[Part, ...]
    mode: Mode["bare", "quoted", "braced"] = "bare"


@dataclass(frozen=True)
class Command(Node):
    """Invocación de comando compuesta por una tupla de palabras."""

    words: tuple[Word, ...]


@dataclass(frozen=True)
class Script(Node):
    """Secuencia de comandos que conforman un script o bloque."""

    commands: tuple[Command, ...]


@dataclass(frozen=True, kw_only=True)
class Expr(Node):
    """Nodo base para expresiones aritméticas, relacionales y lógicas."""


@dataclass(frozen=True)
class Constant(Expr):
    """Constante numérica, booleana o textual en una expresión."""

    value: int | float | str | bool


@dataclass(frozen=True)
class VariableExpr(Expr):
    """Lectura de variable dentro de una expresión."""

    variable: Variable


@dataclass(frozen=True)
class SubstitutionExpr(Expr):
    """Sustitución de comando `[...]` dentro de una expresión."""

    script: Script


@dataclass(frozen=True)
class Unary(Expr):
    """Operación unaria dentro de una expresión."""

    operator: str
    operand: Expr


@dataclass(frozen=True)
class Binary(Expr):
    """Operación binaria dentro de una expresión."""

    operator: str
    left: Expr
    right: Expr


@dataclass(frozen=True)
class FunctionCall(Expr):
    """Llamada a función dentro de una expresión."""

    name: str
    arguments: tuple[Expr, ...]


@dataclass(frozen=True)
class Token:
    """Token léxico emitido por el lexer de scripts."""

    kind: str
    value: str
    span: Span
    index: str | None = None


class TokenCursor:
    """Cursor secuencial sobre un flujo de tokens finalizado en EOF."""

    def __init__(self, tokens: Iterable[Token]) -> None:
        self.tokens = tuple(tokens)
        if not self.tokens or self.tokens[-1].kind != "EOF":
            raise ValueError("El lexer debe agregar EOF")
        self.position = 0

    @property
    def current(self) -> Token:
        """Retorna el token actual sin avanzar el cursor."""
        return self.tokens[self.position]

    def accept(self, kind: str) -> Token | None:
        """Consume y retorna el token actual si coincide con `kind`."""
        if self.current.kind != kind:
            return None
        token = self.current
        if kind != "EOF":
            self.position += 1
        return token

    def expect(self, kind: str) -> Token:
        """Exige que el token actual sea de tipo `kind` o lanza ParseError."""
        token = self.accept(kind)
        if token is None:
            raise ParseError(
                f"Se esperaba {kind}; se encontró {self.current.kind}",
                self.current.span,
            )
        return token

    def skip(self, *kinds: str) -> None:
        """Descarta consecutivamente todos los tokens cuyo tipo esté en `kinds`."""
        while self.current.kind in kinds and self.current.kind != "EOF":
            self.position += 1


def show_ast(value: object, indent: int = 0) -> None:
    """Impresión estructurada del AST en consola."""
    prefix = " " * indent
    if is_dataclass(value):
        print(prefix + type(value).__name__)
        for field in fields(value):
            if field.name == "span":
                continue
            item = getattr(value, field.name)
            print(prefix + "  " + field.name + ":")
            show_ast(item, indent + 4)
    elif isinstance(value, tuple):
        for item in value:
            show_ast(item, indent)
    else:
        print(prefix + repr(value))


__all__ = [
    "Binary",
    "Command",
    "CommandSubstitution",
    "Constant",
    "Expr",
    "FunctionCall",
    "Literal",
    "Node",
    "ParseError",
    "Part",
    "Script",
    "Span",
    "SubstitutionExpr",
    "Token",
    "TokenCursor",
    "Unary",
    "Variable",
    "VariableExpr",
    "Word",
    "cover",
    "register_source",
    "show_ast",
]

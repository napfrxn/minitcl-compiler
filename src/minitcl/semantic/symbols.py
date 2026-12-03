"""Tabla de símbolos, ámbitos y firmas de procedimientos para MiniTcl 1.1."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from enum import Enum, auto

from minitcl.errors import SemanticError, Span


class SymbolKind(Enum):
    """Clasificación estática de un símbolo de variable en un ámbito."""

    SCALAR = auto()
    ARRAY = auto()
    UNKNOWN = auto()


@dataclass(frozen=True)
class ProcSignature:
    """Firma estática de un procedimiento definido mediante `proc`."""

    name: str
    params: tuple[str, ...]
    span: Span | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.params, tuple):
            object.__setattr__(self, "params", tuple(self.params))


@dataclass
class SymbolEntry:
    """Registro de un símbolo dentro de un ámbito con su clase y origen."""

    kind: SymbolKind = SymbolKind.UNKNOWN
    span: Span | None = None


@dataclass
class Scope:
    """Ámbito léxico de variables (global o local de un procedimiento)."""

    name: str
    symbols: dict[str, SymbolEntry] = field(default_factory=dict)
    global_links: set[str] = field(default_factory=set)

    def get_kind(self, name: str) -> SymbolKind:
        """Retorna la clase conocida del símbolo o `SymbolKind.UNKNOWN`."""
        entry = self.symbols.get(name)
        return entry.kind if entry is not None else SymbolKind.UNKNOWN

    def declare(
        self,
        name: str,
        kind: SymbolKind,
        span: Span | None = None,
    ) -> SymbolEntry:
        """Registra o valida la consistencia de `name` como escalar o arreglo."""
        entry = self.symbols.get(name)
        if entry is None:
            entry = SymbolEntry(kind=kind, span=span)
            self.symbols[name] = entry
            return entry

        if kind == SymbolKind.UNKNOWN:
            return entry

        if entry.kind == SymbolKind.UNKNOWN:
            entry.kind = kind
            if entry.span is None:
                entry.span = span
            return entry

        if entry.kind != kind:
            prev_label = "escalar" if entry.kind == SymbolKind.SCALAR else "arreglo"
            new_label = "escalar" if kind == SymbolKind.SCALAR else "arreglo"
            raise SemanticError(
                f"Conflicto de símbolo '{name}' en ámbito {self.name}: "
                f"usado como {prev_label} y también como {new_label}",
                span,
            )
        return entry


class SymbolTable:
    """Pila de ámbitos de variables y registro global de procedimientos."""

    def __init__(self) -> None:
        self.scopes: list[Scope] = [Scope("<global>")]
        self.procedures: dict[str, ProcSignature] = {}

    @property
    def global_scope(self) -> Scope:
        """Retorna el ámbito global raíz."""
        return self.scopes[0]

    @property
    def current_scope(self) -> Scope:
        """Retorna el ámbito activo en el tope de la pila."""
        return self.scopes[-1]

    def push_scope(self, name: str = "<local>") -> Scope:
        """Apila un nuevo ámbito local."""
        scope = Scope(name=name)
        self.scopes.append(scope)
        return scope

    def pop_scope(self) -> Scope:
        """Desapila el ámbito local actual conservando el ámbito global."""
        if len(self.scopes) <= 1:
            raise RuntimeError("No se puede desapilar el ámbito global")
        return self.scopes.pop()

    def register_proc(
        self,
        name: str,
        params: Sequence[str],
        span: Span | None = None,
    ) -> ProcSignature:
        """Registra la firma global de un procedimiento validando duplicados."""
        param_tuple = tuple(params)
        if len(set(param_tuple)) != len(param_tuple):
            raise SemanticError(
                f"Parámetros duplicados en el procedimiento '{name}'",
                span,
            )
        signature = ProcSignature(name=name, params=param_tuple, span=span)
        self.procedures[name] = signature
        return signature

    def get_proc(self, name: str) -> ProcSignature | None:
        """Obtiene la firma de un procedimiento registrado o `None`."""
        return self.procedures.get(name)

    def resolve_scope(self, name: str) -> Scope:
        """Resuelve el ámbito efectivo considerando enlaces `global`."""
        if name in self.current_scope.global_links:
            return self.global_scope
        return self.current_scope

    def declare_symbol(
        self,
        name: str,
        kind: SymbolKind,
        span: Span | None = None,
    ) -> SymbolEntry:
        """Declara o valida `name` en el ámbito efectivo actual."""
        return self.resolve_scope(name).declare(name, kind, span)

    def lookup_kind(self, name: str) -> SymbolKind:
        """Consulta el tipo conocido de `name` en su ámbito efectivo."""
        return self.resolve_scope(name).get_kind(name)

    def link_global(self, name: str, span: Span | None = None) -> None:
        """Enlaza un nombre del ámbito actual con el ámbito global."""
        if self.current_scope is self.global_scope:
            raise SemanticError(
                "'global' solo puede usarse dentro de un procedimiento",
                span,
            )

        local_entry = self.current_scope.symbols.pop(name, None)
        if local_entry is not None:
            self.global_scope.declare(
                name,
                local_entry.kind,
                span if span is not None else local_entry.span,
            )
        self.current_scope.global_links.add(name)


__all__ = ["ProcSignature", "Scope", "SymbolEntry", "SymbolKind", "SymbolTable"]

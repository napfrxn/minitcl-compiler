"""Entorno de ejecución con marcos locales, enlaces `global` y arreglos."""

from __future__ import annotations

from minitcl.errors import MiniTclRuntimeError, Span
from minitcl.runtime.values import TclDict

_MISSING = object()


def _is_array(value: object) -> bool:
    """Distingue un arreglo asociativo (`dict` interno) de un valor `TclDict`."""
    return isinstance(value, dict) and not isinstance(value, TclDict)


class Environment:
    """Administra la pila de marcos de variables y la separación escalar/arreglo."""

    def __init__(self) -> None:
        self.frames: list[dict[str, object]] = [{}]
        self.global_links: list[set[str]] = [set()]

    @property
    def current(self) -> dict[str, object]:
        """Retorna el marco activo en el tope de la pila."""
        return self.frames[-1]

    @property
    def global_frame(self) -> dict[str, object]:
        """Retorna el marco global raíz."""
        return self.frames[0]

    def push_frame(self, locals_dict: dict[str, object] | None = None) -> None:
        """Apila un nuevo marco local para una llamada a procedimiento."""
        self.frames.append(dict(locals_dict) if locals_dict is not None else {})
        self.global_links.append(set())

    def pop_frame(self) -> dict[str, object]:
        """Retira el marco local superior preservando el marco global."""
        if len(self.frames) <= 1:
            raise RuntimeError("No se puede retirar el marco global")
        self.global_links.pop()
        return self.frames.pop()

    def link_global(self, name: str, span: Span | None = None) -> None:
        """Vincula `name` en el marco actual con el marco global."""
        if len(self.frames) <= 1:
            raise MiniTclRuntimeError(
                "'global' solo puede usarse dentro de un procedimiento",
                span,
            )
        if name in self.current and name not in self.global_links[-1]:
            raise MiniTclRuntimeError(
                f"La variable '{name}' ya existe en el ámbito local",
                span,
            )
        self.global_links[-1].add(name)

    def _target_frame(self, name: str) -> dict[str, object]:
        if name in self.global_links[-1]:
            return self.frames[0]
        return self.frames[-1]

    # ------------------------------------------------------------------
    # Operaciones escalares
    # ------------------------------------------------------------------
    def get(self, name: str, span: Span | None = None) -> object:
        """Lee una variable escalar del marco efectivo."""
        frame = self._target_frame(name)
        if name not in frame:
            raise MiniTclRuntimeError(f"Variable inexistente: {name}", span)
        value = frame[name]
        if _is_array(value):
            raise MiniTclRuntimeError(f"{name} es un arreglo", span)
        return value

    def set(self, name: str, value: object, span: Span | None = None) -> object:
        """Asigna un valor escalar rechazando sobrescribir un arreglo."""
        frame = self._target_frame(name)
        if _is_array(frame.get(name)):
            raise MiniTclRuntimeError(f"{name} es un arreglo", span)
        frame[name] = value
        return value

    def unset(self, name: str, span: Span | None = None) -> None:
        """Elimina una variable (escalar o arreglo completo) del marco efectivo."""
        frame = self._target_frame(name)
        if name not in frame:
            raise MiniTclRuntimeError(f"Variable inexistente: {name}", span)
        del frame[name]

    # ------------------------------------------------------------------
    # Operaciones sobre arreglos asociativos
    # ------------------------------------------------------------------
    def array_get(self, name: str, key: str, span: Span | None = None) -> object:
        """Lee una clave en un arreglo sin crearlo si no existe."""
        frame = self._target_frame(name)
        if name not in frame:
            raise MiniTclRuntimeError(f"Variable inexistente: {name}", span)
        container = frame[name]
        if not _is_array(container):
            raise MiniTclRuntimeError(f"{name} es un escalar", span)
        if key not in container:
            raise MiniTclRuntimeError(f"Clave inexistente en {name}({key})", span)
        return container[key]

    def array_set(
        self,
        name: str,
        key: str,
        value: object,
        span: Span | None = None,
    ) -> object:
        """Escribe `value` en `name(key)` creando el arreglo si no existe."""
        frame = self._target_frame(name)
        if name in frame:
            container = frame[name]
            if not _is_array(container):
                raise MiniTclRuntimeError(f"{name} es un escalar", span)
        else:
            container = {}
            frame[name] = container
        container[key] = value
        return value

    def array_unset(self, name: str, key: str, span: Span | None = None) -> None:
        """Elimina una clave específica dentro de un arreglo."""
        frame = self._target_frame(name)
        if name not in frame:
            raise MiniTclRuntimeError(f"Variable inexistente: {name}", span)
        container = frame[name]
        if not _is_array(container):
            raise MiniTclRuntimeError(f"{name} es un escalar", span)
        if key not in container:
            raise MiniTclRuntimeError(f"Clave inexistente en {name}({key})", span)
        del container[key]

    # ------------------------------------------------------------------
    # Acceso unificado por slot (escalar o arreglo) para comandos mutadores
    # ------------------------------------------------------------------
    def read_slot(
        self,
        name: str,
        key: str | None,
        span: Span | None = None,
        *,
        default: object = _MISSING,
    ) -> object:
        """Lee un escalar (`key is None`) o clave de arreglo con respaldo opcional."""
        frame = self._target_frame(name)
        if key is None:
            if name not in frame:
                if default is not _MISSING:
                    return default
                raise MiniTclRuntimeError(f"Variable inexistente: {name}", span)
            value = frame[name]
            if _is_array(value):
                raise MiniTclRuntimeError(f"{name} es un arreglo", span)
            return value

        if name not in frame:
            if default is not _MISSING:
                return default
            raise MiniTclRuntimeError(f"Variable inexistente: {name}", span)
        container = frame[name]
        if not _is_array(container):
            raise MiniTclRuntimeError(f"{name} es un escalar", span)
        if key not in container:
            if default is not _MISSING:
                return default
            raise MiniTclRuntimeError(f"Clave inexistente en {name}({key})", span)
        return container[key]

    def write_slot(
        self,
        name: str,
        key: str | None,
        value: object,
        span: Span | None = None,
    ) -> object:
        """Escribe un escalar (`key is None`) o clave de arreglo."""
        if key is None:
            return self.set(name, value, span)
        return self.array_set(name, key, value, span)


__all__ = ["Environment"]

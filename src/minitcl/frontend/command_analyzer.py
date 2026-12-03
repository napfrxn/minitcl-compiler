"""Validador sintáctico-estático de comandos y reanálisis de bloques en MiniTcl 1.1."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from minitcl.errors import ParseError, Span
from minitcl.frontend.ast_nodes import (
    Binary,
    Command,
    CommandSubstitution,
    Expr,
    FunctionCall,
    Literal,
    Script,
    SubstitutionExpr,
    Unary,
    Word,
)
from minitcl.frontend.expr_parser import parse_minitcl_expr
from minitcl.frontend.lists import parse_list
from minitcl.frontend.script_lexer import tokenize_script
from minitcl.frontend.script_parser import ScriptParser, parse_minitcl


@dataclass
class AnalysisResult:
    """
    Conserva el AST estructural original y asocia a cada Word estático
    (por su Span) su AST reanalizado (Expr, Script o lista de parámetros).
    """

    script: Script
    expressions: dict[Span, Expr] = field(default_factory=dict)
    bodies: dict[Span, Script] = field(default_factory=dict)
    parameters: dict[Span, tuple[str, ...]] = field(default_factory=dict)


class CommandAnalyzer:
    """
    Valida las formas sintácticas y restricciones estáticas de los comandos
    y reanaliza cuerpos y condiciones entre llaves.
    """

    IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
    NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*(?:\([A-Za-z0-9_.\-:]+\))?$")

    BUILTINS = {
        "set",
        "unset",
        "incr",
        "append",
        "puts",
        "expr",
        "if",
        "while",
        "for",
        "foreach",
        "proc",
        "return",
        "break",
        "continue",
        "global",
        "catch",
        "error",
        "list",
        "llength",
        "lindex",
        "lappend",
        "lset",
        "dict",
        "string",
        "split",
        "join",
    }

    def __init__(self) -> None:
        self.result: AnalysisResult | None = None

    def analyze_script(self, script: Script) -> AnalysisResult:
        """Analiza todos los comandos de un Script y retorna el `AnalysisResult`."""
        res = AnalysisResult(script=script)
        self._visit_script(script, res)
        return res

    def _visit_script(self, script: Script, res: AnalysisResult) -> None:
        for cmd in script.commands:
            self.analyze_command(cmd, res)

    def _visit_word_substitutions(self, word: Word, res: AnalysisResult) -> None:
        """Visita recursivamente todos los `[...]` dentro de una palabra."""
        for part in word.parts:
            if isinstance(part, CommandSubstitution):
                self._visit_script(part.script, res)

    def _visit_expr_substitutions(self, expr: Expr, res: AnalysisResult) -> None:
        """Visita recursivamente todos los `[...]` dentro de una expresión SLY."""
        if isinstance(expr, SubstitutionExpr):
            self._visit_script(expr.script, res)
        elif isinstance(expr, Unary):
            self._visit_expr_substitutions(expr.operand, res)
        elif isinstance(expr, Binary):
            self._visit_expr_substitutions(expr.left, res)
            self._visit_expr_substitutions(expr.right, res)
        elif isinstance(expr, FunctionCall):
            for arg in expr.arguments:
                self._visit_expr_substitutions(arg, res)

    @staticmethod
    def _literal_text(word: Word) -> str | None:
        """Devuelve el texto si la palabra es un único Literal sin interpolación."""
        if len(word.parts) == 1 and isinstance(word.parts[0], Literal):
            return word.parts[0].text
        return None

    def _require_literal_pattern(
        self,
        word: Word,
        pattern: re.Pattern[str],
        error_msg: str,
    ) -> str:
        txt = self._literal_text(word)
        if txt is None or word.mode != "bare" or not pattern.match(txt):
            raise ParseError(error_msg, word.span)
        return txt

    def _require_identifier(self, word: Word, context: str) -> str:
        return self._require_literal_pattern(
            word,
            self.IDENT_RE,
            f"Se esperaba un identificador literal válido en {context}",
        )

    def _require_target_name(self, word: Word, context: str) -> str:
        return self._require_literal_pattern(
            word,
            self.NAME_RE,
            f"Se esperaba un nombre de variable literal (escalar o a(k)) en {context}",
        )

    def _analyze_test_word(
        self,
        word: Word,
        res: AnalysisResult,
        context: str,
    ) -> Expr:
        if word.mode != "braced":
            raise ParseError(
                f"La condición/expresión de '{context}' debe escribirse entre llaves {{...}}",
                word.span,
            )
        inner_text = word.parts[0].text
        expr_ast = parse_minitcl_expr(
            inner_text,
            base_offset=word.span.start + 1,
            source_name=word.span.source,
        )
        res.expressions[word.span] = expr_ast
        self._visit_expr_substitutions(expr_ast, res)
        return expr_ast

    def _analyze_body_word(
        self,
        word: Word,
        res: AnalysisResult,
        context: str,
    ) -> Script:
        if word.mode != "braced":
            raise ParseError(
                f"El cuerpo de '{context}' debe escribirse entre llaves {{...}}",
                word.span,
            )
        inner_text = word.parts[0].text
        offset = word.span.start + 1
        source_name = word.span.source

        shifted_tokens = tokenize_script(
            inner_text,
            source_name=source_name,
            base_offset=offset,
        )
        body_script = ScriptParser(shifted_tokens).parse()
        res.bodies[word.span] = body_script
        self._visit_script(body_script, res)
        return body_script

    def _analyze_proc_parameters(
        self,
        word: Word,
        res: AnalysisResult,
    ) -> tuple[str, ...]:
        if word.mode != "braced":
            raise ParseError(
                "La lista de parámetros de 'proc' debe escribirse entre llaves {...}",
                word.span,
            )
        inner_text = word.parts[0].text
        raw_params = parse_list(
            inner_text,
            base_offset=word.span.start + 1,
            source_name=word.span.source,
        )
        seen: set[str] = set()
        for param in raw_params:
            if not self.IDENT_RE.match(param):
                raise ParseError(
                    f"Nombre de parámetro inválido en proc: {param!r}",
                    word.span,
                )
            if param in seen:
                raise ParseError(
                    f"Parámetro duplicado en proc: {param!r}",
                    word.span,
                )
            seen.add(param)
        params_tuple = tuple(raw_params)
        res.parameters[word.span] = params_tuple
        return params_tuple

    def analyze_command(
        self,
        command: Command,
        res: AnalysisResult | None = None,
    ) -> AnalysisResult:
        """Valida un comando individual y registra los AST secundarios en `res`."""
        if res is None:
            res = AnalysisResult(script=Script(commands=(command,), span=command.span))

        # Primero visitamos sustituciones `[...]` en todas las palabras del comando
        for word in command.words:
            self._visit_word_substitutions(word, res)

        first_word = command.words[0]
        cmd_name = self._literal_text(first_word)
        if cmd_name is None or first_word.mode != "bare":
            raise ParseError(
                "Los nombres de comandos calculados o agrupados están fuera del perfil estático",
                first_word.span,
            )

        args = command.words[1:]
        n = len(args)

        if cmd_name == "set":
            if n not in (1, 2):
                raise ParseError(f"'set' exige 1 o 2 argumentos, recibió {n}", command.span)
            self._require_target_name(args[0], "set")

        elif cmd_name == "unset":
            if n != 1:
                raise ParseError(f"'unset' exige exactamente 1 argumento, recibió {n}", command.span)
            self._require_target_name(args[0], "unset")

        elif cmd_name == "incr":
            if n not in (1, 2):
                raise ParseError(f"'incr' exige 1 o 2 argumentos, recibió {n}", command.span)
            self._require_target_name(args[0], "incr")

        elif cmd_name == "append":
            if n < 2:
                raise ParseError(
                    "'append' exige nombre de variable y al menos un valor",
                    command.span,
                )
            self._require_target_name(args[0], "append")

        elif cmd_name == "puts":
            if n == 1:
                pass
            elif n == 2:
                opt = self._literal_text(args[0])
                if opt != "-nonewline":
                    raise ParseError(
                        f"Opción inválida {opt!r} en 'puts' (se esperaba '-nonewline')",
                        args[0].span,
                    )
            else:
                raise ParseError(f"'puts' exige 1 o 2 argumentos, recibió {n}", command.span)

        elif cmd_name == "expr":
            if n != 1:
                raise ParseError(
                    f"'expr' exige exactamente 1 expresión entre llaves, recibió {n}",
                    command.span,
                )
            self._analyze_test_word(args[0], res, "expr")

        elif cmd_name == "if":
            self._analyze_if(command, args, res)

        elif cmd_name == "while":
            if n != 2:
                raise ParseError(
                    f"'while' exige condición y cuerpo (2 argumentos), recibió {n}",
                    command.span,
                )
            self._analyze_test_word(args[0], res, "while")
            self._analyze_body_word(args[1], res, "while")

        elif cmd_name == "for":
            if n != 4:
                raise ParseError(
                    f"'for' exige 4 argumentos (inicio, condición, paso, cuerpo), recibió {n}",
                    command.span,
                )
            self._analyze_body_word(args[0], res, "for (inicio)")
            self._analyze_test_word(args[1], res, "for (condición)")
            self._analyze_body_word(args[2], res, "for (paso)")
            self._analyze_body_word(args[3], res, "for (cuerpo)")

        elif cmd_name == "foreach":
            if n != 3:
                raise ParseError(
                    f"'foreach' exige 3 argumentos (variable, lista, cuerpo), recibió {n}",
                    command.span,
                )
            self._require_identifier(args[0], "foreach")
            self._analyze_body_word(args[2], res, "foreach")

        elif cmd_name == "proc":
            if n != 3:
                raise ParseError(
                    f"'proc' exige 3 argumentos (nombre, parámetros, cuerpo), recibió {n}",
                    command.span,
                )
            proc_name = self._require_identifier(args[0], "proc")
            if proc_name in self.BUILTINS:
                raise ParseError(
                    f"No se permite redefinir el comando incorporado {proc_name!r}",
                    args[0].span,
                )
            self._analyze_proc_parameters(args[1], res)
            self._analyze_body_word(args[2], res, "proc")

        elif cmd_name == "return":
            if n > 1:
                raise ParseError(
                    f"'return' acepta como máximo 1 argumento, recibió {n}",
                    command.span,
                )

        elif cmd_name in ("break", "continue"):
            if n != 0:
                raise ParseError(f"'{cmd_name}' no acepta argumentos", command.span)

        elif cmd_name == "global":
            if n < 1:
                raise ParseError("'global' exige al menos un identificador", command.span)
            for arg in args:
                self._require_identifier(arg, "global")

        elif cmd_name == "catch":
            if n not in (1, 2):
                raise ParseError(f"'catch' exige 1 o 2 argumentos, recibió {n}", command.span)
            self._analyze_body_word(args[0], res, "catch")
            if n == 2:
                self._require_identifier(args[1], "catch")

        elif cmd_name == "error":
            if n != 1:
                raise ParseError(
                    f"'error' exige exactamente 1 argumento, recibió {n}",
                    command.span,
                )

        elif cmd_name == "list":
            pass

        elif cmd_name == "llength":
            if n != 1:
                raise ParseError(f"'llength' exige 1 argumento, recibió {n}", command.span)

        elif cmd_name == "lindex":
            if n != 2:
                raise ParseError(
                    f"'lindex' exige 2 argumentos (lista, índice), recibió {n}",
                    command.span,
                )

        elif cmd_name == "lappend":
            if n < 1:
                raise ParseError("'lappend' exige el nombre de la variable lista", command.span)
            self._require_target_name(args[0], "lappend")

        elif cmd_name == "lset":
            if n != 3:
                raise ParseError(
                    f"'lset' exige 3 argumentos (nombre, índice, valor), recibió {n}",
                    command.span,
                )
            self._require_target_name(args[0], "lset")

        elif cmd_name == "dict":
            self._analyze_dict(command, args)

        elif cmd_name == "string":
            self._analyze_string(command, args)

        elif cmd_name in ("split", "join"):
            if n not in (1, 2):
                raise ParseError(f"'{cmd_name}' exige 1 o 2 argumentos, recibió {n}", command.span)

        else:
            if not self.IDENT_RE.match(cmd_name):
                raise ParseError(
                    f"Nombre de procedimiento inválido: {cmd_name!r}",
                    first_word.span,
                )

        return res

    def _analyze_if(
        self,
        command: Command,
        args: tuple[Word, ...],
        res: AnalysisResult,
    ) -> None:
        i = 0
        n = len(args)
        if n < 2:
            raise ParseError("'if' incompleto: falta condición o cuerpo", command.span)

        # Rama principal
        self._analyze_test_word(args[i], res, "if")
        i += 1
        if i < n and self._literal_text(args[i]) == "then" and args[i].mode == "bare":
            i += 1
        if i >= n:
            raise ParseError("Falta el cuerpo principal de 'if'", command.span)
        self._analyze_body_word(args[i], res, "if")
        i += 1

        # Ramas elseif
        while i < n and self._literal_text(args[i]) == "elseif" and args[i].mode == "bare":
            i += 1
            if i >= n:
                raise ParseError("Falta condición después de 'elseif'", command.span)
            self._analyze_test_word(args[i], res, "elseif")
            i += 1
            if i < n and self._literal_text(args[i]) == "then" and args[i].mode == "bare":
                i += 1
            if i >= n:
                raise ParseError(
                    "Falta cuerpo después de condición de 'elseif'",
                    command.span,
                )
            self._analyze_body_word(args[i], res, "elseif")
            i += 1

        # Rama else opcional
        if i < n and self._literal_text(args[i]) == "else" and args[i].mode == "bare":
            i += 1
            if i >= n:
                raise ParseError("Falta cuerpo después de 'else'", command.span)
            self._analyze_body_word(args[i], res, "else")
            i += 1

        if i != n:
            raise ParseError(
                "Argumentos sobrantes o cláusula mal formada en 'if'",
                args[i].span,
            )

    def _analyze_dict(self, command: Command, args: tuple[Word, ...]) -> None:
        if not args:
            raise ParseError("Falta subcomando en 'dict'", command.span)
        sub = self._literal_text(args[0])
        rest = args[1:]
        if sub == "create":
            if len(rest) % 2 != 0:
                raise ParseError(
                    "'dict create' exige un número par de argumentos (clave valor)",
                    command.span,
                )
        elif sub in ("get", "exists"):
            if len(rest) != 2:
                raise ParseError(
                    f"'dict {sub}' exige 2 argumentos (diccionario, clave)",
                    command.span,
                )
        elif sub == "set":
            if len(rest) != 3:
                raise ParseError(
                    "'dict set' exige 3 argumentos (nombre, clave, valor)",
                    command.span,
                )
            self._require_target_name(rest[0], "dict set")
        else:
            raise ParseError(f"Subcomando desconocido en 'dict': {sub!r}", args[0].span)

    def _analyze_string(self, command: Command, args: tuple[Word, ...]) -> None:
        if not args:
            raise ParseError("Falta subcomando en 'string'", command.span)
        sub = self._literal_text(args[0])
        rest = args[1:]
        if sub in ("length", "tolower", "toupper"):
            if len(rest) != 1:
                raise ParseError(f"'string {sub}' exige 1 argumento", command.span)
        elif sub == "compare":
            if len(rest) != 2:
                raise ParseError("'string compare' exige 2 argumentos", command.span)
        else:
            raise ParseError(f"Subcomando desconocido en 'string': {sub!r}", args[0].span)


def analyze_minitcl(source: str, source_name: str = "<input>") -> AnalysisResult:
    """Fachada completa: parsea el script y ejecuta el análisis estático de comandos."""
    script = parse_minitcl(source, source_name=source_name)
    return CommandAnalyzer().analyze_script(script)


def analyze_command(command: Command) -> AnalysisResult:
    """Analiza un `Command` individual y devuelve su `AnalysisResult`."""
    return CommandAnalyzer().analyze_command(command)


__all__ = [
    "AnalysisResult",
    "CommandAnalyzer",
    "analyze_command",
    "analyze_minitcl",
]

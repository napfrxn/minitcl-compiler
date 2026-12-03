"""Interfaz de línea de comandos (CLI) para el compilador e intérprete MiniTcl 1.1."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from dataclasses import fields, is_dataclass
from pathlib import Path
import sys

from minitcl import compile_source, run_source
from minitcl.errors import MiniTclError
from minitcl.frontend import analyze_minitcl, show_ast, tokenize_script
from minitcl.ir import lower_program


def _print_ir(value: object, indent: int = 0) -> None:
    """Impresión estructurada del IR semántico omitiendo spans internos."""
    prefix = " " * indent
    if is_dataclass(value):
        print(prefix + type(value).__name__)
        for field_info in fields(value):
            if field_info.name == "span":
                continue
            item = getattr(value, field_info.name)
            if isinstance(item, (list, tuple)) and not item:
                print(f"{prefix}  {field_info.name}: []")
            elif is_dataclass(item) or isinstance(item, (list, tuple)):
                print(f"{prefix}  {field_info.name}:")
                _print_ir(item, indent + 4)
            else:
                print(f"{prefix}  {field_info.name}: {item!r}")
    elif isinstance(value, (list, tuple)):
        for item in value:
            _print_ir(item, indent)
    else:
        print(prefix + repr(value))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="minitcl",
        description="Compilador e intérprete educativo para MiniTcl 1.1.",
    )
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--tokens",
        action="store_true",
        help="Muestra los tokens generados por ScriptLexer.",
    )
    mode_group.add_argument(
        "--ast",
        action="store_true",
        help="Muestra el AST estructural y el resumen de AnalysisResult.",
    )
    mode_group.add_argument(
        "--ir",
        action="store_true",
        help="Muestra el IR semántico generado tras el lowering.",
    )
    mode_group.add_argument(
        "--check",
        action="store_true",
        help="Valida léxico, sintaxis, lowering y semántica sin ejecutar.",
    )
    parser.add_argument(
        "--max-steps",
        type=int,
        default=10000,
        help="Límite máximo de pasos de ejecución (por defecto: 10000).",
    )
    parser.add_argument(
        "--max-depth",
        type=int,
        default=80,
        help="Profundidad máxima de llamadas recursivas (por defecto: 80).",
    )
    parser.add_argument(
        "file",
        metavar="archivo.tcl",
        help="Ruta al archivo fuente MiniTcl 1.1.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Punto de entrada principal de la CLI `minitcl`."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    path = Path(args.file)
    source_name = str(path)
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        print(f"Error al leer '{source_name}': {exc}", file=sys.stderr)
        return 1

    try:
        if args.tokens:
            tokens = tokenize_script(source, source_name=source_name)
            for tok in tokens:
                idx_part = f" index={tok.index!r}" if tok.index is not None else ""
                print(
                    f"{tok.kind:<10} {tok.value!r} [{tok.span.start}:{tok.span.end}]{idx_part}"
                )
            return 0

        if args.ast:
            analysis = analyze_minitcl(source, source_name=source_name)
            show_ast(analysis.script)
            print("--- Resumen AnalysisResult ---")
            print(f"Comandos raíz: {len(analysis.script.commands)}")
            print(f"Expresiones reanalizadas: {len(analysis.expressions)}")
            print(f"Cuerpos reanalizados: {len(analysis.bodies)}")
            print(f"Listas de parámetros: {len(analysis.parameters)}")
            return 0

        if args.ir:
            analysis = analyze_minitcl(source, source_name=source_name)
            ir_block = lower_program(analysis)
            _print_ir(ir_block)
            return 0

        if args.check:
            compile_source(source, source_name=source_name)
            print(f"OK: {source_name}")
            return 0

        result = run_source(
            source,
            source_name=source_name,
            max_steps=args.max_steps,
            max_depth=args.max_depth,
        )
        if result.text_output:
            sys.stdout.write(result.text_output)
            sys.stdout.flush()
        return 0
    except MiniTclError as err:
        print(err, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

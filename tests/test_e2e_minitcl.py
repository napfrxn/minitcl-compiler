"""Pruebas end-to-end completas para MiniTcl 1.1 (ejemplos, lenguaje y CLI)."""

from __future__ import annotations

import math
from pathlib import Path
import subprocess
import sys

import pytest

from minitcl import MiniTclRuntimeError, run_source

EXAMPLES_DIR = Path(__file__).resolve().parent.parent / "examples"


def _run_cli_file(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "minitcl.cli", str(path)],
        capture_output=True,
        text=True,
        check=False,
    )


class TestExamplesEndToEnd:
    """Ejecuta los 4 programas de aceptación de examples/ vía run_source y CLI."""

    def test_factorial_example(self) -> None:
        path = EXAMPLES_DIR / "factorial.tcl"
        res = run_source(path.read_text(encoding="utf-8"), source_name=str(path))
        assert res.output == ["720"]
        assert res.text_output == "720\n"

        proc = _run_cli_file(path)
        assert proc.returncode == 0
        assert proc.stdout == "720\n"
        assert proc.stderr == ""

    def test_estadisticas_example(self) -> None:
        path = EXAMPLES_DIR / "estadisticas.tcl"
        res = run_source(path.read_text(encoding="utf-8"), source_name=str(path))
        assert res.output == ["Promedio: 18.0"]
        assert res.text_output == "Promedio: 18.0\n"

        proc = _run_cli_file(path)
        assert proc.returncode == 0
        assert proc.stdout == "Promedio: 18.0\n"
        assert proc.stderr == ""

    def test_histograma_example(self) -> None:
        path = EXAMPLES_DIR / "histograma.tcl"
        res = run_source(path.read_text(encoding="utf-8"), source_name=str(path))
        assert res.output == ["3"]
        assert res.text_output == "3\n"

        proc = _run_cli_file(path)
        assert proc.returncode == 0
        assert proc.stdout == "3\n"
        assert proc.stderr == ""

    def test_for_catch_example(self) -> None:
        path = EXAMPLES_DIR / "for_catch.tcl"
        res = run_source(path.read_text(encoding="utf-8"), source_name=str(path))
        assert res.output[:4] == ["0", "1", "9", "16"]
        assert res.output[4].startswith("1: ")
        assert "División por cero" in res.output[4]
        assert res.output[5] == "9"

        proc = _run_cli_file(path)
        assert proc.returncode == 0
        lines = proc.stdout.splitlines()
        assert lines[:4] == ["0", "1", "9", "16"]
        assert lines[4].startswith("1: ")
        assert "División por cero" in lines[4]
        assert lines[-1] == "9"
        assert proc.stderr == ""


class TestLanguageSemanticsEndToEnd:
    """Pruebas end-to-end de alcance, cortocircuito, biblioteca, control y funciones."""

    def test_global_scope_and_local_isolation(self) -> None:
        src = """
        set g 10
        set arr(k) 100
        set x 999

        proc modificar {} {
            global g arr
            set x 1
            incr g 5
            set arr(k) [expr {$arr(k) + $x}]
            return $x
        }

        proc leer_local {} {
            set g 42
            return $g
        }

        puts [modificar]
        puts [leer_local]
        puts $g
        puts $arr(k)
        puts $x
        """
        res = run_source(src)
        assert res.output == ["1", "42", "15", "101", "999"]

    def test_short_circuit_avoids_error_and_substitutions(self) -> None:
        res = run_source(
            """
            set tocado 0
            puts [expr {0 && [error inesperado]}]
            puts [expr {1 || [error inesperado]}]
            puts [expr {0 && [set tocado 1]}]
            if {0 && [error no_debe_correr]} {
                puts malo
            } else {
                puts ok
            }
            while {0 && [error tampoco]} {
                puts imposible
            }
            puts $tocado
            """
        )
        assert res.output == ["0", "1", "0", "ok", "0"]

        with pytest.raises(MiniTclRuntimeError, match="inesperado"):
            run_source("expr {1 && [error inesperado]}")

    def test_data_library_and_control_commands_end_to_end(self) -> None:
        src = """
        set xs [list 10 20 30]
        lappend xs 40 50
        lset xs 1 25
        puts [llength $xs]
        puts [lindex $xs 1]
        puts [lindex $xs 99]
        puts [join $xs "-"]

        set partes [split "uno,,dos;tres" ",;"]
        puts [llength $partes]
        puts [join $partes "|"]
        puts [join [split "abc" ""] ":"]

        set d [dict create a 1 b 2 a 9]
        puts [dict exists $d a]
        puts [dict exists $d z]
        puts [dict get $d a]
        dict set d c 3
        puts [dict get $d c]

        puts [string length "hola"]
        puts [string tolower "MiNi"]
        puts [string toupper "MiNi"]
        puts [string compare "a" "b"]
        puts [string compare "b" "b"]
        puts [string compare "c" "b"]

        set txt "ini"
        append txt "-" "fin"
        puts -nonewline $txt
        puts "!"

        set n 5
        incr n -2
        puts $n
        unset n
        puts [catch {set n} err]
        """
        res = run_source(src)
        assert res.output == [
            "5",
            "25",
            "",
            "10-25-30-40-50",
            "4",
            "uno||dos|tres",
            "a:b:c",
            "1",
            "0",
            "9",
            "3",
            "4",
            "mini",
            "MINI",
            "-1",
            "0",
            "1",
            "ini-fin!",
            "3",
            "1",
        ]
        assert res.text_output.endswith("ini-fin!\n3\n1\n")

        with pytest.raises(MiniTclRuntimeError, match="lset"):
            run_source("set xs [list 1 2]\nlset xs 5 9")

    def test_equality_vs_string_equality(self) -> None:
        res = run_source(
            """
            puts [expr {"01" == "1"}]
            puts [expr {"01" != "1"}]
            puts [expr {"01" eq "1"}]
            puts [expr {"01" ne "1"}]
            puts [expr {"abc" == "abc"}]
            puts [expr {"abc" != "xyz"}]
            """
        )
        assert res.output == ["1", "0", "0", "1", "1", "1"]

    def test_if_elseif_else_with_then_and_branch_return_value(self) -> None:
        src = """
        proc clasificar {x} {
            set etiqueta [if {$x < 0} then {
                set r "negativo"
            } elseif {$x == 0} then {
                set r "cero"
            } else {
                set r "positivo"
            }]
            return $etiqueta
        }
        puts [clasificar -3]
        puts [clasificar 0]
        puts [clasificar 7]
        puts [if {0} {expr {99}}]
        """
        res = run_source(src)
        assert res.output == ["negativo", "cero", "positivo", ""]

    def test_catch_propagates_control_signals_inside_proc_and_loop(self) -> None:
        src = """
        proc probar_return {} {
            catch {return 42}
            return 0
        }
        puts [probar_return]

        set ultimo 0
        for {set i 0} {$i < 5} {incr i} {
            set ultimo $i
            if {$i == 2} {
                catch {break}
            }
        }
        puts $ultimo
        """
        res = run_source(src)
        assert res.output == ["42", "2"]

    def test_expr_functions_integrated_in_scripts(self) -> None:
        src1 = """
        set x 9
        puts [expr {max(abs(-10), sqrt($x), pow(2, 3))}]
        """
        assert run_source(src1).output == ["10"]

        src2 = """
        proc doble {n} {
            return [expr {$n * 2}]
        }
        set x 9
        puts [expr {max(abs(-10), sqrt($x), [doble 2])}]
        """
        assert run_source(src2).output == ["10"]

        src_phys = """
        set m 80
        set g 9.81
        set c 0.25
        set t 10
        puts [expr {sqrt($m * $g / $c) * tanh(sqrt($g * $c / $m) * $t)}]
        """
        vel = float(run_source(src_phys).output[0])
        expected = math.sqrt(80 * 9.81 / 0.25) * math.tanh(
            math.sqrt(9.81 * 0.25 / 80) * 10
        )
        assert vel == pytest.approx(expected)

        src_all_31 = """
        expr {srand(123)}
        set r1 [expr {rand()}]
        expr {srand(123)}
        set r2 [expr {rand()}]
        puts [expr {$r1 == $r2}]
        puts [expr {round(-2.5)}]
        puts [expr {int(-2.9)}]
        puts [expr {wide(42)}]
        puts [expr {entier(100000000000000000000)}]
        puts [expr {isqrt(100000000000000000000)}]
        puts [expr {double(7)}]
        puts [expr {ceil(2.1)}]
        puts [expr {floor(2.9)}]
        puts [expr {bool("yes")}]
        puts [expr {min(5, 2, 9)}]
        puts [expr {hypot(3, 4)}]
        puts [expr {fmod(-7, 3)}]
        puts [expr {atan2(0, 1) + acos(1) + asin(0) + atan(0)}]
        puts [expr {sin(0) + cos(0) + tan(0) + sinh(0) + cosh(0) + tanh(0)}]
        puts [expr {exp(0) + log(1) + log10(100)}]
        """
        res_all = run_source(src_all_31)
        assert res_all.output == [
            "1",
            "-3",
            "-2",
            "42",
            "100000000000000000000",
            "10000000000",
            "7.0",
            "3.0",
            "2.0",
            "1",
            "2",
            "5.0",
            "-1.0",
            "0.0",
            "2.0",
            "3.0",
        ]

    def test_mutual_recursion_and_forward_call_in_script(self) -> None:
        src = """
        proc es_par {n} {
            if {$n == 0} {return 1}
            return [es_impar [expr {$n - 1}]]
        }

        proc es_impar {n} {
            if {$n == 0} {return 0}
            return [es_par [expr {$n - 1}]]
        }

        puts [es_par 6]
        puts [es_impar 6]
        """
        assert run_source(src).output == ["1", "0"]

        # Llamar antes de ejecutar el comando `proc` falla en runtime aunque compile
        with pytest.raises(MiniTclRuntimeError, match="Procedimiento no definido"):
            run_source("puts [f 1]\nproc f {x} {return $x}")

"""Pruebas para las 31 funciones de `expr`, cortocircuito y comandos MiniTcl 1.1."""

from __future__ import annotations

import math

import pytest

from minitcl.errors import MiniTclError
from minitcl.frontend import analyze_minitcl, parse_minitcl_expr
from minitcl.ir import ASTLowerer, lower_program
from minitcl.runtime import ARITIES, MathFunctions, MiniTcl, ValueOps
from minitcl.semantic import analyze_semantics


def _eval_expr_text(expr_source: str, variables: dict[str, object] | None = None) -> str:
    app = MiniTcl()
    if variables:
        for key, value in variables.items():
            if "(" in key and key.endswith(")"):
                name, idx = key[:-1].split("(", 1)
                app.interpreter.env.array_set(name, idx, value)
            else:
                app.interpreter.env.set(key, value)
    ast_expr = parse_minitcl_expr(expr_source)
    ir_expr = ASTLowerer(analyze_minitcl(f"expr {{{expr_source}}}")).lower_expr(ast_expr)
    result = app.interpreter.visit(ir_expr)
    return app.interpreter.values.stringify(result)


def _run_minitcl(source: str) -> tuple[object, list[str]]:
    analysis = analyze_minitcl(source)
    ir_block = lower_program(analysis)
    analyze_semantics(ir_block)
    res = MiniTcl().run(ir_block)
    return res.value, res.output


class TestExprFunctionsCatalog:
    """Pruebas de las 31 funciones matemáticas y reglas de evaluación de `expr`."""

    def test_31_functions_registered(self) -> None:
        assert len(ARITIES) == 31

    def test_20_notebook_expression_cases(self) -> None:
        cases = {
            "2 + 3 * 4": "14",
            "10 - 3 - 2": "5",
            "2 ** 3 ** 2": "512",
            "-2 ** 2": "-4",
            "2 ** -3": "0.125",
            "7 / 2": "3.5",
            "sqrt($x)": "3.0",
            "sqrt($a(k))": "4.0",
            "sqrt(${x})": "3.0",
            "round(-2.5)": "-3",
            "int(-2.9)": "-2",
            "sin(0)": "0.0",
            "max(1, min(8, 3), 2)": "3",
            "hypot(3,4)": "5.0",
            '"02" == "2"': "1",
            '"02" eq "2"': "0",
            "isqrt(100000000000000000000)": "10000000000",
            'bool("yes")': "1",
            "fmod(-7,3)": "-1.0",
            "exp(0)": "1.0",
        }
        assert len(cases) == 20
        variables = {"x": 9, "a(k)": 16}
        for expression, expected in cases.items():
            assert _eval_expr_text(expression, variables) == expected

    def test_remaining_math_and_conversion_functions(self) -> None:
        assert _eval_expr_text("max(abs(-10), sqrt(9), pow(2, 3))") == "10"
        assert _eval_expr_text("round(2.5)") == "3"
        assert _eval_expr_text("ceil(2.1)") == "3.0"
        assert _eval_expr_text("floor(2.9)") == "2.0"
        assert _eval_expr_text("double(4)") == "4.0"
        assert _eval_expr_text("entier(100000000000000000000)") == "100000000000000000000"
        assert _eval_expr_text("int(9223372036854775808)") == "-9223372036854775808"
        assert _eval_expr_text("wide(42)") == "42"
        assert _eval_expr_text("cos(0)") == "1.0"
        assert _eval_expr_text("tan(0)") == "0.0"
        assert _eval_expr_text("asin(0)") == "0.0"
        assert _eval_expr_text("acos(1)") == "0.0"
        assert _eval_expr_text("atan(0)") == "0.0"
        assert _eval_expr_text("atan2(0, 1)") == "0.0"
        assert _eval_expr_text("sinh(0)") == "0.0"
        assert _eval_expr_text("cosh(0)") == "1.0"
        assert _eval_expr_text("tanh(0)") == "0.0"
        assert _eval_expr_text("log(1)") == "0.0"
        assert _eval_expr_text("log10(100)") == "2.0"
        assert _eval_expr_text('bool("tr")') == "1"
        assert _eval_expr_text('bool("fa")') == "0"
        assert _eval_expr_text('"a" ne "b"') == "1"
        assert _eval_expr_text("7 % 3") == "1"
        assert _eval_expr_text("-7 % 3") == "2"

    def test_short_circuit_and_domain_errors(self) -> None:
        assert _eval_expr_text("0 && sqrt(-1)") == "0"
        assert _eval_expr_text("1 || (1 / 0)") == "1"
        assert _eval_expr_text("0 && $ausente") == "0"

        for bad in [
            "sqrt()",
            "desconocida(2)",
            "sqrt(-1)",
            "atan2(0, 0)",
            "isqrt(-4)",
            "1 / 0",
            "1 % 0",
            "2.5 % 2",
            "$ausente",
            "1 && sqrt(-1)",
            "(-2) ** 0.5",
            'bool("o")',
        ]:
            with pytest.raises(MiniTclError):
                _eval_expr_text(bad)

        # NaN / Inf deben ser rechazados por ValueOps
        ops = ValueOps()
        with pytest.raises(MiniTclError, match="no finito"):
            ops.number(float("nan"))
        with pytest.raises(MiniTclError, match="no finito"):
            ops.number(float("inf"))

    def test_reproducible_seed_and_independent_instances(self) -> None:
        app = MiniTcl()
        prog_seed = lower_program(analyze_minitcl("expr {srand(123)}"))
        prog_rand = lower_program(analyze_minitcl("expr {rand()}"))

        first_seed_val = app.run(prog_seed).value
        first_rand = app.run(prog_rand).value
        assert 0 < first_rand < 1

        # Reiniciar la misma semilla produce exactamente la misma secuencia
        assert app.run(prog_seed).value == first_seed_val
        assert app.run(prog_rand).value == first_rand

        # Instancias independientes no comparten estado global del PRNG
        m1 = MathFunctions()
        m2 = MathFunctions()
        assert m1.call("srand", [123]) == m2.call("srand", [123])

    def test_physical_formula_from_notebook(self) -> None:
        variables = {"m": 80, "g": 9.81, "c": 0.25, "t": 10}
        result = float(
            _eval_expr_text("sqrt($m*$g/$c) * tanh(sqrt($g*$c/$m)*$t)", variables)
        )
        expected = math.sqrt(80 * 9.81 / 0.25) * math.tanh(
            math.sqrt(9.81 * 0.25 / 80) * 10
        )
        assert result == pytest.approx(expected)


class TestMiniTcl11EndToEnd:
    """Pruebas de ejecución completa para comandos y Programas A-D de MiniTcl 1.1."""

    def test_acceptance_programs_A_to_D(self) -> None:
        program_a = """
        proc factorial {n} {
            if {$n <= 1} {return 1}
            return [expr {$n * [factorial [expr {$n - 1}]]}]
        }
        puts [factorial 6]
        """
        _, out_a = _run_minitcl(program_a)
        assert out_a == ["720"]

        program_b = """
        set datos [list 4 8 15 16 23 42]
        set suma 0
        foreach dato $datos {
            set suma [expr {$suma + $dato}]
        }
        set promedio [expr {$suma / [llength $datos]}]
        puts "Promedio: $promedio"
        """
        _, out_b = _run_minitcl(program_b)
        assert out_b == ["Promedio: 18.0"]

        program_c = """
        set conteo [dict create]
        foreach palabra [split {sol luna sol mar luna sol}] {
            if {[dict exists $conteo $palabra]} {
                dict set conteo $palabra [expr {[dict get $conteo $palabra] + 1}]
            } else {
                dict set conteo $palabra 1
            }
        }
        puts [dict get $conteo sol]
        """
        _, out_c = _run_minitcl(program_c)
        assert out_c == ["3"]

        program_d = """
        set tabla(3) 9
        for {set i 0} {$i < 5} {incr i} {
            if {$i == 2} {continue}
            puts [expr {$i * $i}]
        }
        set codigo [catch {expr {10 / 0}} mensaje]
        puts "$codigo: $mensaje"
        puts $tabla(3)
        """
        _, out_d = _run_minitcl(program_d)
        assert out_d[:4] == ["0", "1", "9", "16"]
        assert out_d[4].startswith("1: ") and "División por cero" in out_d[4]
        assert out_d[5] == "9"

    def test_data_library_and_commands_1_1(self) -> None:
        src = """
        set total 100
        proc sumar_global {k} {
            global total
            incr total $k
            return $total
        }
        puts -nonewline "res="
        puts [sumar_global 25]

        lappend xs "a b" c
        lset xs 1 "d"
        puts [llength $xs]
        puts [lindex $xs 0]
        puts [lindex $xs 9]
        puts [join $xs "|"]
        puts [split "a,,b" ","]
        puts [split "xy" ""]

        set arr(k) "hola"
        append arr(k) " mundo"
        puts $arr(k)
        dict set arr(cfg) tema claro
        puts [dict get $arr(cfg) tema]

        puts [string length "ñandú"]
        puts [string tolower "AbC"]
        puts [string toupper "AbC"]
        puts [string compare "a" "b"]

        unset arr(k)
        set cod [catch {error "fallo controlado"} err_msg]
        puts "$cod:$err_msg"
        """
        _, output = _run_minitcl(src)
        assert output[0] == "res=125"
        assert output[1] == "2"
        assert output[2] == "a b"
        assert output[3] == ""
        assert output[4] == "a b|d"
        assert output[5] == "a {} b"
        assert output[6] == "x y"
        assert output[7] == "hola mundo"
        assert output[8] == "claro"
        assert output[9] == "5"
        assert output[10] == "abc"
        assert output[11] == "ABC"
        assert output[12] == "-1"
        assert output[13].startswith("1:") and "fallo controlado" in output[13]

"""Pruebas unitarias para listas, CommandAnalyzer y programas de aceptación."""

from __future__ import annotations

import pytest

from minitcl.errors import ParseError
from minitcl.frontend import (
    analyze_command,
    analyze_minitcl,
    format_list,
    parse_list,
    parse_minitcl,
)
from minitcl.frontend.command_analyzer import CommandAnalyzer


class TestLists:
    """Pruebas del lector y formateador estructural de listas."""

    def test_list_reader_and_formatter_contract(self) -> None:
        casos = [
            ["a", "b", "c"],
            ["hola mundo", "", "a{b}c", 'con "comillas"'],
            ["$x", "[comando]", "a;b", "linea1\nlinea2"],
            [],
        ]
        for valores in casos:
            serializado = format_list(valores)
            recuperado = parse_list(serializado)
            assert recuperado == valores

    def test_list_errors(self) -> None:
        for bad in ["{sin cerrar", '"sin cerrar', "{a}b", '"a"b', "a\\"]:
            with pytest.raises(ParseError):
                parse_list(bad)


class TestCommandAnalyzerAndAcceptance:
    """Pruebas migradas de command_analyzer.py y nuevas validaciones del Hito 3."""

    def test_builtins_count_preserved(self) -> None:
        assert len(CommandAnalyzer.BUILTINS) == 26

    def test_acceptance_program_A_factorial(self) -> None:
        src = """
        proc factorial {n} {
            if {$n <= 1} {return 1}
            return [expr {$n * [factorial [expr {$n - 1}]]}]
        }
        puts [factorial 6]
        """
        res = analyze_minitcl(src)
        assert len(res.script.commands) == 2
        assert len(res.parameters) == 1
        assert list(res.parameters.values())[0] == ("n",)
        assert len(res.expressions) == 3

    def test_acceptance_program_B_statistics(self) -> None:
        src = """
        set datos [list 4 8 15 16 23 42]
        set suma 0
        foreach dato $datos {
            set suma [expr {$suma + $dato}]
        }
        set promedio [expr {$suma / [llength $datos]}]
        puts "Promedio: $promedio"
        """
        res = analyze_minitcl(src)
        assert len(res.script.commands) == 5
        assert len(res.bodies) == 1
        assert len(res.expressions) == 2

    def test_acceptance_program_C_histogram(self) -> None:
        src = """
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
        res = analyze_minitcl(src)
        assert len(res.script.commands) == 3
        assert len(res.bodies) == 3
        assert len(res.expressions) == 2

    def test_acceptance_program_D_for_and_catch(self) -> None:
        src = """
        set tabla(3) 9
        for {set i 0} {$i < 5} {incr i} {
            if {$i == 2} {continue}
            puts [expr {$i * $i}]
        }
        set codigo [catch {expr {10 / 0}} mensaje]
        puts "$codigo: $mensaje"
        puts $tabla(3)
        """
        res = analyze_minitcl(src)
        assert len(res.script.commands) == 5
        assert len(res.expressions) == 4

    def test_static_validation_errors_from_matrix(self) -> None:
        casos_invalidos = [
            "set x 1 2",
            "if {1} {puts si} else",
            "expr {2 + }",
            "expr {2 3}",
            "expr {palabra_suelta}",
            "proc f {x x} {return $x}",
            "set $x 10",
            "$accion hola",
            "proc set {a} {return $a}",
        ]
        for codigo in casos_invalidos:
            with pytest.raises(ParseError):
                analyze_minitcl(codigo)

    def test_braced_data_in_puts_is_not_parsed_as_code(self) -> None:
        res = analyze_minitcl("puts {if mal formado}")
        assert len(res.bodies) == 0
        assert len(res.expressions) == 0

    def test_function_call_substitutions_are_recursively_analyzed(self) -> None:
        # Sustitución inválida dentro de argumento de función debe ser rechazada
        with pytest.raises(ParseError, match="'set' exige 1 o 2 argumentos"):
            analyze_minitcl("expr {max(1, [set x 1 2])}")

        # Sustitución válida dentro de argumento de función debe analizarse correctamente
        res = analyze_minitcl("expr {max(abs(-10), sqrt($x), [doble 2])}")
        assert len(res.expressions) == 1

    def test_analyze_individual_command_and_subcommands(self) -> None:
        script = parse_minitcl("puts -nonewline ok")
        res = analyze_command(script.commands[0])
        assert len(res.script.commands) == 1

        valid_extra = """
        if {$a > 0} then {puts pos} elseif {$a == 0} then {puts cero} else {puts neg}
        while {$a > 0} {incr a -1}
        global g1 g2
        lappend xs 1 2
        lset xs 0 9
        puts [lindex $xs 0]
        puts [string length "hola"]
        puts [string compare "a" "b"]
        puts [join $xs ","]
        """
        analyze_minitcl(valid_extra)

        for bad in [
            "puts -malo ok",
            "dict create a",
            "dict unknown a",
            "string upper_bad x",
            "break 1",
            "return 1 2",
        ]:
            with pytest.raises(ParseError):
                analyze_minitcl(bad)

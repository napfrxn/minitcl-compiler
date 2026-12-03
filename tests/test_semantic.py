"""Pruebas unitarias para la tabla de símbolos y SemanticAnalyzer de MiniTcl 1.1."""

from __future__ import annotations

import pytest

from minitcl.errors import MiniTclError, SemanticError, Span, register_source
from minitcl.frontend import analyze_minitcl
from minitcl.ir import (
    Block,
    Call,
    Literal,
    Proc,
    Return,
    lower_program,
)
from minitcl.semantic import (
    ProcSignature,
    Scope,
    SemanticAnalyzer,
    SymbolKind,
    SymbolTable,
    analyze_semantics,
)


def _check(source: str, source_name: str = "<input>") -> SymbolTable:
    analysis = analyze_minitcl(source, source_name=source_name)
    return analyze_semantics(analysis)


class TestSemanticErrorAndSymbols:
    """Pruebas unitarias para SemanticError, Scope y SymbolTable."""

    def test_semantic_error_formatting_with_and_without_span(self) -> None:
        plain = SemanticError("fallo semántico")
        assert isinstance(plain, MiniTclError)
        assert str(plain) == "fallo semántico"
        assert plain.span is None

        src = "set x 1\nbreak\n"
        name = "<semantic_diag_test>"
        register_source(name, src)
        err = SemanticError("'break' fuera de ciclo", Span(8, 13, name))
        assert err.lineno == 2
        assert err.column == 1
        assert str(err) == (
            f"{name}:2:1: 'break' fuera de ciclo\n"
            "  | break\n"
            "  | ^^^^^"
        )

    def test_symbol_table_and_scope_behavior(self) -> None:
        table = SymbolTable()
        assert table.current_scope is table.global_scope
        assert table.lookup_kind("inexistente") is SymbolKind.UNKNOWN

        sig = table.register_proc("f", ["a", "b"])
        assert sig == ProcSignature("f", ("a", "b"), None)
        assert table.get_proc("f") == sig

        with pytest.raises(RuntimeError):
            table.pop_scope()

        scope = Scope("local")
        scope.declare("x", SymbolKind.UNKNOWN)
        assert scope.get_kind("x") is SymbolKind.UNKNOWN
        scope.declare("x", SymbolKind.SCALAR)
        assert scope.get_kind("x") is SymbolKind.SCALAR


class TestSemanticNegativeCases:
    """Casos negativos obligatorios para validación contextual y de símbolos."""

    def test_break_and_continue_outside_loop(self) -> None:
        with pytest.raises(SemanticError, match="break"):
            _check("break")
        with pytest.raises(SemanticError, match="continue"):
            _check("continue")
        # `init` de `for` pertenece al contexto exterior, no al cuerpo del ciclo
        with pytest.raises(SemanticError, match="break"):
            _check("for {break} {1} {incr i} {}")

    def test_break_does_not_cross_proc_boundary(self) -> None:
        with pytest.raises(SemanticError, match="break"):
            _check("while {1} { proc p {} { break } }")
        with pytest.raises(SemanticError, match="continue"):
            _check("while {1} { proc p {} { continue } }")

    def test_return_at_global_level(self) -> None:
        with pytest.raises(SemanticError, match="return"):
            _check("return 5")
        with pytest.raises(SemanticError, match="return"):
            _check("if {1} { return }")

    def test_global_at_global_level(self) -> None:
        with pytest.raises(SemanticError, match="global"):
            _check("global x")

    def test_known_proc_arity_mismatch(self) -> None:
        with pytest.raises(SemanticError, match="espera 2 argumento"):
            _check("proc suma {a b} { return [expr {$a + $b}] }\nsuma 1")

        # También debe detectarse en llamadas adelantadas (definidas más abajo)
        with pytest.raises(SemanticError, match="espera 1 argumento"):
            _check("uno 1 2\nproc uno {x} { return $x }")

    def test_scalar_array_conflict_in_same_scope(self) -> None:
        with pytest.raises(SemanticError, match="Conflicto de símbolo 'a'"):
            _check("set a 1\nset a(0) 2")

        with pytest.raises(SemanticError, match="Conflicto de símbolo 'a'"):
            _check("set a(0) 2\nputs $a")

        with pytest.raises(SemanticError, match="Conflicto de símbolo 'a'"):
            _check("incr a\nset a(1) 5")

        with pytest.raises(SemanticError, match="Conflicto de símbolo 'xs'"):
            _check("lappend xs 1\nset xs(0) 2")

        with pytest.raises(SemanticError, match="Conflicto de símbolo 'p'"):
            _check("proc f {p} { set p(0) 1 }")

        with pytest.raises(SemanticError, match="Conflicto de símbolo 'g'"):
            _check("set g 1\nproc f {} { global g; set g(0) 2 }")

    def test_direct_ir_duplicate_proc_params_rejected(self) -> None:
        bad_ir = Block([Proc("dup", ["x", "x"], Block([Return(Literal(1))]))])
        with pytest.raises(SemanticError, match="Parámetros duplicados"):
            analyze_semantics(bad_ir)


class TestSemanticPositiveCases:
    """Casos positivos: recursión, llamadas adelantadas, alcance y Programas A-D."""

    def test_forward_calls_and_mutual_recursion(self) -> None:
        src = """
        puts [es_par 4]
        proc es_par {n} {
            if {$n == 0} { return 1 }
            return [es_impar [expr {$n - 1}]]
        }
        proc es_impar {n} {
            if {$n == 0} { return 0 }
            return [es_par [expr {$n - 1}]]
        }
        """
        symbols = _check(src)
        assert set(symbols.procedures.keys()) == {"es_par", "es_impar"}
        assert symbols.get_proc("es_par") == ProcSignature(
            "es_par", ("n",), symbols.get_proc("es_par").span
        )

    def test_dynamic_variables_and_isolated_scopes_allowed(self) -> None:
        src = """
        set a 10
        if {$a > 5} {
            set dinamica 1
        }
        puts $dinamica
        catch {set msg_err ok} err
        puts $err

        # Mismo nombre usado como arreglo en ámbito local aislado de proc
        proc usa_local {} {
            set a(0) 99
            return $a(0)
        }

        # Arreglo completo puede eliminarse con unset sin nombre con índice
        set tabla(1) 10
        unset tabla
        """
        symbols = _check(src)
        assert symbols.global_scope.get_kind("a") is SymbolKind.SCALAR
        assert symbols.global_scope.get_kind("tabla") is SymbolKind.ARRAY

    def test_loop_and_proc_valid_combinations_and_direct_ir(self) -> None:
        src = """
        proc buscar {xs objetivo} {
            global encontrado
            set encontrado 0
            foreach item $xs {
                if {$item == $objetivo} {
                    set encontrado 1
                    break
                }
                continue
            }
            return $encontrado
        }
        """
        ir_block = lower_program(analyze_minitcl(src))
        symbols = SemanticAnalyzer().analyze(ir_block)
        assert symbols.global_scope.get_kind("encontrado") is SymbolKind.SCALAR

        # Llamada a procedimiento no registrado estáticamente no falla en semántica
        unknown_call_ir = Block([Call("externo", [Literal(1)])])
        analyze_semantics(unknown_call_ir)

    def test_acceptance_programs_A_to_D_pass_semantic_analysis(self) -> None:
        program_a = """
        proc factorial {n} {
            if {$n <= 1} {return 1}
            return [expr {$n * [factorial [expr {$n - 1}]]}]
        }
        puts [factorial 6]
        """
        _check(program_a)

        program_b = """
        set datos [list 4 8 15 16 23 42]
        set suma 0
        foreach dato $datos {
            set suma [expr {$suma + $dato}]
        }
        set promedio [expr {$suma / [llength $datos]}]
        puts "Promedio: $promedio"
        """
        _check(program_b)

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
        _check(program_c)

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
        _check(program_d)

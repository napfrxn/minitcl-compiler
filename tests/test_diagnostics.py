"""Pruebas de diagnósticos localizados en las 4 fases, fachada pública y CLI."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

import pytest

from minitcl import (
    MiniTclError,
    MiniTclRuntimeError,
    ParseError,
    SemanticError,
    compile_source,
    run_source,
)
from minitcl.cli import main as cli_main
from minitcl.ir import Block


class TestLocalizedDiagnosticsFourPhases:
    """Verifica diagnósticos con archivo:línea:columna y fragmento en las 4 fases."""

    def test_lexical_error_location(self) -> None:
        src = 'set x 1\nputs "sin cerrar\n'
        with pytest.raises(ParseError) as exc_info:
            compile_source(src, source_name="lex.tcl")
        msg = str(exc_info.value)
        assert isinstance(exc_info.value, MiniTclError)
        assert "lex.tcl:2:6:" in msg
        assert 'puts "sin cerrar' in msg

    def test_syntactic_error_location(self) -> None:
        src = "set x 1\nset y 2\nexpr {2 + }\n"
        with pytest.raises(ParseError) as exc_info:
            compile_source(src, source_name="syn.tcl")
        msg = str(exc_info.value)
        assert "syn.tcl:3:" in msg
        assert "expr {2 + }" in msg

    def test_semantic_error_location(self) -> None:
        src = "set a 1\nset b 2\nset a(0) 3\n"
        with pytest.raises(SemanticError) as exc_info:
            compile_source(src, source_name="sem.tcl")
        msg = str(exc_info.value)
        assert isinstance(exc_info.value, MiniTclError)
        assert "sem.tcl:3:1:" in msg
        assert "set a(0) 3" in msg

    def test_runtime_division_by_zero_line_3(self) -> None:
        src = "set a 10\nset b 0\nexpr {$a / $b}"
        with pytest.raises(MiniTclRuntimeError) as exc_info:
            run_source(src, source_name="div.tcl")
        err = exc_info.value
        assert isinstance(err, MiniTclError)
        msg = str(err)
        assert "div.tcl:3:" in msg
        assert "expr {$a / $b}" in msg
        assert "División por cero" in msg

    def test_runtime_missing_var_array_key_domain_and_budget_have_span(self) -> None:
        with pytest.raises(MiniTclRuntimeError) as var_exc:
            run_source("set x 1\nputs $no_existe", source_name="var.tcl")
        assert "var.tcl:2:" in str(var_exc.value)
        assert "puts $no_existe" in str(var_exc.value)

        with pytest.raises(MiniTclRuntimeError) as arr_exc:
            run_source("set t(1) 10\nputs $t(9)", source_name="arr.tcl")
        assert "arr.tcl:2:" in str(arr_exc.value)
        assert "puts $t(9)" in str(arr_exc.value)

        with pytest.raises(MiniTclRuntimeError) as dom_exc:
            run_source("set x -1\nexpr {sqrt($x)}", source_name="dom.tcl")
        assert "dom.tcl:2:" in str(dom_exc.value)
        assert "expr {sqrt($x)}" in str(dom_exc.value)

        with pytest.raises(MiniTclRuntimeError) as loop_exc:
            run_source("set i 0\nwhile {1} {incr i}", source_name="loop.tcl", max_steps=15)
        assert "loop.tcl:2:" in str(loop_exc.value)


class TestPublicFacade:
    """Pruebas de `compile_source` y `run_source`."""

    def test_compile_source_does_not_execute(self) -> None:
        ir_block = compile_source("set x 10\nexpr {$x / 0}", source_name="no_exec.tcl")
        assert isinstance(ir_block, Block)
        assert len(ir_block.statements) == 2

    def test_run_source_preserves_nonewline_and_output_list(self) -> None:
        res = run_source('puts -nonewline "hola "\nputs "mundo"\nputs "!"')
        assert res.output == ["hola mundo", "!"]
        assert res.text_output == "hola mundo\n!\n"

        only_nonewline = run_source('puts -nonewline "sin_salto"')
        assert only_nonewline.output == ["sin_salto"]
        assert only_nonewline.text_output == "sin_salto"


class TestCLI:
    """Pruebas unitarias e integración por subproceso para `minitcl.cli`."""

    def test_cli_execute_respecting_nonewline(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        script = tmp_path / "saludo.tcl"
        script.write_text('puts -nonewline "A"\nputs "B"\nputs -nonewline "C"', encoding="utf-8")

        exit_code = cli_main([str(script)])
        captured = capsys.readouterr()
        assert exit_code == 0
        assert captured.out == "AB\nC"
        assert captured.err == ""

    def test_cli_tokens_ast_ir_and_check(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        script = tmp_path / "expr_demo.tcl"
        script.write_text("set x [expr {2 + 3}]\n", encoding="utf-8")

        assert cli_main(["--tokens", str(script)]) == 0
        tok_out = capsys.readouterr().out
        assert "TEXT" in tok_out
        assert "BRACED" in tok_out
        assert "EOF" in tok_out

        assert cli_main(["--ast", str(script)]) == 0
        ast_out = capsys.readouterr().out
        assert "Script" in ast_out
        assert "Resumen AnalysisResult" in ast_out
        assert "Expresiones reanalizadas: 1" in ast_out

        assert cli_main(["--ir", str(script)]) == 0
        ir_out = capsys.readouterr().out
        assert "Block" in ir_out
        assert "Assign" in ir_out
        assert "Binary" in ir_out
        assert "Literal" in ir_out

        assert cli_main(["--check", str(script)]) == 0
        chk_out = capsys.readouterr().out
        assert "OK:" in chk_out

    def test_cli_check_rejects_global_break_and_runtime_errors_return_1(
        self,
        tmp_path: Path,
        capsys: pytest.CaptureFixture[str],
    ) -> None:
        bad_sem = tmp_path / "bad_break.tcl"
        bad_sem.write_text("set x 1\nbreak\n", encoding="utf-8")

        assert cli_main(["--check", str(bad_sem)]) == 1
        err_out = capsys.readouterr().err
        assert f"{bad_sem}:2:1:" in err_out
        assert "break" in err_out
        assert "Traceback" not in err_out

        bad_rt = tmp_path / "bad_div.tcl"
        bad_rt.write_text("set a 10\nset b 0\nexpr {$a / $b}\n", encoding="utf-8")
        assert cli_main([str(bad_rt)]) == 1
        rt_err = capsys.readouterr().err
        assert f"{bad_rt}:3:" in rt_err
        assert "expr {$a / $b}" in rt_err
        assert "Traceback" not in rt_err

        missing = tmp_path / "no_existe.tcl"
        assert cli_main([str(missing)]) == 1
        assert "Error al leer" in capsys.readouterr().err

    def test_cli_subprocess_help_and_modes(self, tmp_path: Path) -> None:
        help_proc = subprocess.run(
            [sys.executable, "-m", "minitcl.cli", "--help"],
            capture_output=True,
            text=True,
            check=False,
        )
        assert help_proc.returncode == 0
        assert "--tokens" in help_proc.stdout
        assert "--ast" in help_proc.stdout
        assert "--ir" in help_proc.stdout
        assert "--check" in help_proc.stdout

        script = tmp_path / "cli_sub.tcl"
        script.write_text("set x [expr {2 + 3}]\nputs $x\n", encoding="utf-8")

        ir_proc = subprocess.run(
            [sys.executable, "-m", "minitcl.cli", "--ir", str(script)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert ir_proc.returncode == 0
        assert "Assign" in ir_proc.stdout
        assert "Binary" in ir_proc.stdout

        run_proc = subprocess.run(
            [sys.executable, "-m", "minitcl.cli", str(script)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert run_proc.returncode == 0
        assert run_proc.stdout == "5\n"

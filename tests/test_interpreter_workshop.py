"""Pruebas del taller 70/30 (31 casos + 4 integración + 6 propias E1-E6)."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

import pytest

from minitcl.errors import MiniTclError
from minitcl.ir import (
    ArrayGet,
    ArraySet,
    Assign,
    Binary,
    Block,
    Break,
    Call,
    Continue,
    For,
    Foreach,
    If,
    Join,
    ListExpr,
    Literal,
    MathCall,
    Print,
    Proc,
    Return,
    Unary,
    Var,
    While,
)
from minitcl.runtime import MiniTcl

L = Literal
V = Var
B = Binary
S = Assign


def K(*items: object) -> Block:
    return Block(list(items))


def inc(name: str) -> Assign:
    return S(name, B("+", V(name), L(1)))


@dataclass
class Case:
    name: str
    program: Block
    expected: object = None
    output: object = None
    error: object = None
    feature: object = None


WORKSHOP_CASES = [
    Case("expresión", K(B("+", L(2), B("*", L(3), L(4)))), 14),
    Case("asignación", K(S("x", L(4)), V("x")), 4),
    Case("unario", K(Unary("!", L(0))), 1),
    Case("función", K(MathCall("sqrt", L(81))), 9.0),
    Case("rama diferida", K(If(L(0), K(V("ausente")))), ""),
    Case("interpolación", K(Print(Join([L("x="), L(4)]))), "", ["x=4"]),
]
WORKSHOP_CASES.extend(
    [
        Case("variable ausente", K(V("x")), error=MiniTclError),
        Case("división cero", K(B("/", L(1), L(0))), error=MiniTclError),
        Case("return superior", K(Return(L(1))), error=MiniTclError),
        Case("break superior", K(Break()), error=MiniTclError),
        Case("continue superior", K(Continue()), error=MiniTclError),
        Case("E1 AND omite", K(B("&&", L(0), V("ausente"))), 0, feature="E1"),
        Case(
            "E1 OR omite",
            K(B("||", L(1), B("/", L(1), L(0)))),
            1,
            feature="E1",
        ),
        Case("E1 normaliza", K(B("&&", L(3), L(7))), 1, feature="E1"),
        Case(
            "E1 RHS necesario",
            K(B("||", L(0), V("ausente"))),
            error=MiniTclError,
            feature="E1",
        ),
        Case(
            "E2 escribir leer",
            K(ArraySet("a", L(2), L(9)), ArrayGet("a", L(2))),
            9,
            feature="E2",
        ),
        Case(
            "E2 clave ausente",
            K(ArraySet("a", L(2), L(9)), ArrayGet("a", L(3))),
            error=MiniTclError,
            feature="E2",
        ),
        Case(
            "E2 escalar",
            K(S("a", L(2)), ArraySet("a", L(0), L(1))),
            error=MiniTclError,
            feature="E2",
        ),
        Case(
            "E2 no sobrescribir",
            K(ArraySet("a", L(0), L(1)), S("a", L(3))),
            error=MiniTclError,
            feature="E2",
        ),
        Case(
            "E3 reevaluar",
            K(S("i", L(0)), While(B("<", V("i"), L(3)), K(inc("i"))), V("i")),
            3,
            feature="E3",
        ),
        Case("E3 cero vueltas", K(While(L(0), K(V("ausente")))), "", feature="E3"),
        Case("E3 break", K(While(L(1), K(Break()))), "", feature="E3"),
        Case(
            "E4 continue incrementa",
            K(
                For(K(S("i", L(0))), B("<", V("i"), L(3)), K(inc("i")), K(Continue())),
                V("i"),
            ),
            3,
            feature="E4",
        ),
        Case(
            "E4 break omite incremento",
            K(For(K(S("i", L(0))), L(1), K(inc("i")), K(Break())), V("i")),
            0,
            feature="E4",
        ),
        Case(
            "E5 suma",
            K(
                S("s", L(0)),
                Foreach("x", ListExpr([L(1), L(2), L(3)]), K(S("s", B("+", V("s"), V("x"))))),
                V("s"),
            ),
            6,
            feature="E5",
        ),
        Case(
            "E5 vacío conserva",
            K(S("x", L(9)), Foreach("x", ListExpr([]), K(V("ausente"))), V("x")),
            9,
            feature="E5",
        ),
        Case(
            "E5 exige lista",
            K(Foreach("x", L(3), K())),
            error=MiniTclError,
            feature="E5",
        ),
        Case(
            "E6 llamada",
            K(
                Proc("doble", ["x"], K(Return(B("*", V("x"), L(2))))),
                Call("doble", [L(8)]),
            ),
            16,
            feature="E6",
        ),
        Case(
            "E6 aislamiento",
            K(S("x", L(9)), Proc("p", ["x"], K(inc("x"))), Call("p", [L(2)]), V("x")),
            9,
            feature="E6",
        ),
        Case(
            "E6 aridad",
            K(Proc("p", ["x"], K()), Call("p", [])),
            error=MiniTclError,
            feature="E6",
        ),
        Case(
            "E6 break frontera",
            K(Proc("p", [], K(Break())), Call("p", [])),
            error=MiniTclError,
            feature="E6",
        ),
    ]
)

REQUIRE_COMPLETE = True


def test_interpreter_no_future_annotations() -> None:
    interp_path = (
        Path(__file__).resolve().parent.parent
        / "src"
        / "minitcl"
        / "runtime"
        / "interpreter.py"
    )
    content = interp_path.read_text(encoding="utf-8")
    tree = ast.parse(content)
    future_imports = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "__future__"
    ]
    assert future_imports == []
    assert "from __future__ import annotations" not in content


@pytest.mark.parametrize("case", WORKSHOP_CASES, ids=[c.name for c in WORKSHOP_CASES])
def test_workshop_31_cases(case: Case) -> None:
    assert REQUIRE_COMPLETE is True
    assert len(WORKSHOP_CASES) == 31

    app = MiniTcl(max_steps=1000, strict_workshop_mode=True)
    if case.error is MiniTclError:
        with pytest.raises(MiniTclError):
            app.run(case.program)
        return

    result = app.run(case.program)
    assert result.value == case.expected
    if case.output is not None:
        assert result.output == case.output


def test_workshop_integration_recursion() -> None:
    factorial = Proc(
        "fact",
        ["n"],
        K(
            If(B("<=", V("n"), L(1)), K(Return(L(1)))),
            Return(B("*", V("n"), Call("fact", [B("-", V("n"), L(1))]))),
        ),
    )
    res = MiniTcl(strict_workshop_mode=True).run(K(factorial, Call("fact", [L(5)])))
    assert res.value == 120


def test_workshop_integration_restore_frames_on_error() -> None:
    app = MiniTcl(strict_workshop_mode=True)
    app.run(K(S("x", L(9)), Proc("falla", ["x"], K(V("ausente")))))
    with pytest.raises(MiniTclError):
        app.run(K(Call("falla", [L(2)])))
    assert len(app.interpreter.env.frames) == 1
    assert app.run(K(V("x"))).value == 9


def test_workshop_integration_return_from_loop() -> None:
    program = K(Proc("p", [], K(While(L(1), K(Return(L(7)))))), Call("p", []))
    assert MiniTcl(strict_workshop_mode=True).run(program).value == 7


def test_workshop_integration_step_budget_limit() -> None:
    with pytest.raises(MiniTclError, match="Presupuesto de pasos agotado"):
        MiniTcl(max_steps=20, strict_workshop_mode=True).run(K(While(L(1), K())))


class TestOwnWorkshopExtensions:
    """Seis pruebas propias (una por actividad E1-E6) en modo taller estricto."""

    def test_e1_short_circuit_skips_side_effects_and_strict_numbers(self) -> None:
        app = MiniTcl(strict_workshop_mode=True)
        program = K(
            S("tocado", L(0)),
            B("&&", L(0), S("tocado", L(1))),
            B("||", L(5), S("tocado", L(2))),
            V("tocado"),
        )
        assert app.run(program).value == 0
        with pytest.raises(MiniTclError):
            app.run(K(B("+", L("2"), L(3))))

    def test_e2_array_order_and_no_mutation_on_error(self) -> None:
        app = MiniTcl(strict_workshop_mode=True)
        with pytest.raises(MiniTclError):
            app.run(K(ArraySet("tabla", V("ausente"), L(1))))
        assert "tabla" not in app.interpreter.env.current

        app.run(K(ArraySet("tabla", L(1), L(42))))
        with pytest.raises(MiniTclError):
            app.run(K(V("tabla")))

    def test_e3_nested_while_with_continue_and_inner_break(self) -> None:
        app = MiniTcl(strict_workshop_mode=True)
        program = K(
            S("total", L(0)),
            S("i", L(0)),
            While(
                B("<", V("i"), L(4)),
                K(
                    inc("i"),
                    If(B("==", V("i"), L(2)), K(Continue())),
                    S("j", L(0)),
                    While(
                        L(1),
                        K(
                            inc("j"),
                            S("total", B("+", V("total"), L(1))),
                            If(B("==", V("j"), L(2)), K(Break())),
                        ),
                    ),
                ),
            ),
            V("total"),
        )
        assert app.run(program).value == 6

    def test_e4_for_update_continue_and_init_return_propagation(self) -> None:
        app = MiniTcl(strict_workshop_mode=True)
        program = K(
            Proc(
                "prueba",
                [],
                K(For(K(Return(L(99))), L(1), K(), K())),
            ),
            Call("prueba", []),
        )
        assert app.run(program).value == 99

        loop_prog = K(
            S("s", L(0)),
            For(
                K(S("i", L(0))),
                B("<", V("i"), L(3)),
                K(inc("i"), Continue()),
                K(S("s", B("+", V("s"), L(10)))),
            ),
            V("s"),
        )
        assert app.run(loop_prog).value == 30

    def test_e5_foreach_shallow_copy_and_break_preserves_current_item(self) -> None:
        app = MiniTcl(strict_workshop_mode=True)
        program = K(
            S("xs", ListExpr([L(10), L(20), L(30)])),
            Foreach(
                "item",
                V("xs"),
                K(
                    S("xs", ListExpr([])),
                    If(B("==", V("item"), L(20)), K(Break())),
                ),
            ),
            V("item"),
        )
        assert app.run(program).value == 20

    def test_e6_left_to_right_arg_eval_max_depth_and_continue_boundary(self) -> None:
        app = MiniTcl(max_depth=2, strict_workshop_mode=True)
        program = K(
            Proc("rec", ["n"], K(If(B("<=", V("n"), L(0)), K(Return(L(0)))), Return(Call("rec", [B("-", V("n"), L(1))])))),
            Proc("par", ["a", "b"], K(Return(B("+", V("a"), V("b"))))),
            Call("par", [S("z", L(3)), B("*", V("z"), L(2))]),
        )
        assert app.run(program).value == 9
        assert app.run(K(Call("rec", [L(1)]))).value == 0

        with pytest.raises(MiniTclError, match="Profundidad máxima"):
            app.run(K(Call("rec", [L(2)])))
        assert len(app.interpreter.env.frames) == 1

        with pytest.raises(MiniTclError):
            app.run(K(Proc("bad", [], K(Continue())), Call("bad", [])))

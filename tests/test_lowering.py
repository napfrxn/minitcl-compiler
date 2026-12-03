"""Pruebas unitarias para los nodos del IR y ASTLowerer de MiniTcl 1.1."""

from __future__ import annotations

import ast
from pathlib import Path

from minitcl.errors import Span
from minitcl.frontend import analyze_minitcl
from minitcl.ir import (
    Append,
    ArrayGet,
    ArraySet,
    Assign,
    Binary,
    Block,
    Break,
    BuiltinCall,
    Call,
    Catch,
    Continue,
    ErrorCmd,
    For,
    Foreach,
    FunctionCall,
    Global,
    If,
    Incr,
    Join,
    ListExpr,
    Literal,
    MathCall,
    Print,
    Proc,
    Return,
    Unary,
    Unset,
    Var,
    While,
    lower_program,
)


def _lower(source: str, source_name: str = "<input>") -> Block:
    return lower_program(analyze_minitcl(source, source_name=source_name))


def test_ir_nodes_do_not_use_future_annotations_and_preserve_70_30_contract() -> None:
    nodes_path = (
        Path(__file__).resolve().parent.parent / "src" / "minitcl" / "ir" / "nodes.py"
    )
    content = nodes_path.read_text(encoding="utf-8")
    tree = ast.parse(content)
    future_imports = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == "__future__"
    ]
    assert future_imports == []
    assert "from __future__ import annotations" not in content
    # Las anotaciones deben resolverse a clases reales en tiempo de ejecución
    assert If.__annotations__["then_body"] is Block
    assert Catch.__annotations__["body"] is Block

    # Compatibilidad posicional exacta con el taller 70/30
    assert MathCall("sqrt", Literal(81)) == MathCall(name="sqrt", argument=Literal(81))
    assert Binary("+", Literal(2), Literal(3)).op == "+"
    assert Unary("!", Literal(0)).op == "!"
    assert ListExpr([Literal(1), Literal(2)]).items == [Literal(1), Literal(2)]
    assert If(Literal(1), Block([])).else_body == Block([])
    assert Return().value == Literal("")
    assert Print(Literal("hola")).newline is True
    assert Literal(1, Span(0, 1)).span == Span(0, 1)


def test_case_1_expr_with_nested_function_calls_and_assignment() -> None:
    src = "set v [expr {sqrt($m * $g / $c) * tanh(sqrt($g * $c / $m) * $t)}]"
    block = _lower(src)
    assert len(block.statements) == 1

    assign = block.statements[0]
    assert isinstance(assign, Assign)
    assert assign.name == "v"
    assert assign.span == Span(0, len(src), "<input>")
    assert isinstance(assign.value, Block)

    expr_node = assign.value.statements[0]
    assert expr_node == Binary(
        "*",
        FunctionCall(
            "sqrt",
            [Binary("/", Binary("*", Var("m"), Var("g")), Var("c"))],
        ),
        FunctionCall(
            "tanh",
            [
                Binary(
                    "*",
                    FunctionCall(
                        "sqrt",
                        [Binary("/", Binary("*", Var("g"), Var("c")), Var("m"))],
                    ),
                    Var("t"),
                )
            ],
        ),
    )


def test_case_2_function_call_with_command_substitution() -> None:
    block = _lower("expr {max(1, [doble 2])}")
    assert len(block.statements) == 1
    call = block.statements[0]
    assert call == FunctionCall(
        "max",
        [Literal(1), Block([Call("doble", [Literal("2")])])],
    )
    assert call.span is not None


def test_case_3_array_set_and_span_propagation() -> None:
    src = "set tabla(3) 9"
    block = _lower(src)
    stmt = block.statements[0]
    assert stmt == ArraySet("tabla", Literal("3"), Literal("9"))
    assert stmt.span == Span(0, len(src), "<input>")
    assert stmt.index.span == Span(10, 11, "<input>")
    assert stmt.value.span == Span(13, 14, "<input>")


def test_case_4_if_elseif_else_desugaring() -> None:
    src = "if {$x < 0} {puts neg} elseif {$x == 0} {puts cero} else {puts pos}"
    block = _lower(src)
    assert len(block.statements) == 1

    outer_if = block.statements[0]
    assert outer_if == If(
        Binary("<", Var("x"), Literal(0)),
        Block([Print(Literal("neg"))]),
        Block(
            [
                If(
                    Binary("==", Var("x"), Literal(0)),
                    Block([Print(Literal("cero"))]),
                    Block([Print(Literal("pos"))]),
                )
            ]
        ),
    )

    # También con `then` opcional y sin `else`
    no_else = _lower("if {$x > 1} then {puts ok}").statements[0]
    assert no_else == If(
        Binary(">", Var("x"), Literal(1)),
        Block([Print(Literal("ok"))]),
        Block([]),
    )


def test_word_and_part_lowering_rules() -> None:
    block = _lower('puts ""; puts {}; puts $x; puts "Hola $a(k): [f 1]!"')
    assert len(block.statements) == 4
    assert block.statements[0] == Print(Literal(""))
    assert block.statements[1] == Print(Literal(""))
    assert block.statements[2] == Print(Var("x"))
    assert block.statements[3] == Print(
        Join(
            [
                Literal("Hola "),
                ArrayGet("a", Literal("k")),
                Literal(": "),
                Block([Call("f", [Literal("1")])]),
                Literal("!"),
            ]
        )
    )


def test_all_commands_and_array_target_unfolding() -> None:
    src = """
    set x
    set a(3)
    set x 10
    unset x
    unset a(k)
    incr x
    incr a(k) -2
    append x a b
    append a(k) c
    puts -nonewline hola
    while {$x > 0} {break}
    for {set i 0} {$i < 3} {incr i} {continue}
    foreach item [list 1 2] {puts $item}
    proc f {p1 p2} {global g; return $p1}
    return
    catch {error "boom"} msg
    catch {puts ok}
    llength $xs
    lindex $xs 0
    lappend xs 1 2
    lappend a(3) 4
    lset xs 0 9
    lset a(3) 0 9
    dict create k v
    dict get $d k
    dict exists $d k
    dict set d k 1
    dict set a(3) k 2
    string length "abc"
    string compare "a" "b"
    split "a,b" ","
    join $xs "-"
    expr {rand() + -2 ** 2 + !0}
    """
    block = _lower(src)
    stmts = block.statements

    assert stmts[0] == Var("x")
    assert stmts[1] == ArrayGet("a", Literal("3"))
    assert stmts[2] == Assign("x", Literal("10"))
    assert stmts[3] == Unset("x", None)
    assert stmts[4] == Unset("a", Literal("k"))
    assert stmts[5] == Incr("x", None, None)
    assert stmts[6] == Incr("a", Literal("k"), Literal("-2"))
    assert stmts[7] == Append("x", None, [Literal("a"), Literal("b")])
    assert stmts[8] == Append("a", Literal("k"), [Literal("c")])
    assert stmts[9] == Print(Literal("hola"), newline=False)
    assert stmts[10] == While(Binary(">", Var("x"), Literal(0)), Block([Break()]))
    assert stmts[11] == For(
        Block([Assign("i", Literal("0"))]),
        Binary("<", Var("i"), Literal(3)),
        Block([Incr("i", None, None)]),
        Block([Continue()]),
    )
    assert stmts[12] == Foreach(
        "item",
        Block([BuiltinCall("list", None, [Literal("1"), Literal("2")])]),
        Block([Print(Var("item"))]),
    )
    assert stmts[13] == Proc(
        "f",
        ["p1", "p2"],
        Block([Global(["g"]), Return(Var("p1"))]),
    )
    assert stmts[14] == Return(Literal(""))
    assert stmts[15] == Catch(Block([ErrorCmd(Literal("boom"))]), result_var="msg")
    assert stmts[16] == Catch(Block([Print(Literal("ok"))]), result_var=None)
    assert stmts[17] == BuiltinCall("llength", None, [Var("xs")])
    assert stmts[18] == BuiltinCall("lindex", None, [Var("xs"), Literal("0")])
    assert stmts[19] == BuiltinCall("lappend", None, [Var("xs"), Literal("1"), Literal("2")])
    assert stmts[20] == BuiltinCall(
        "lappend", None, [ArrayGet("a", Literal("3")), Literal("4")]
    )
    assert stmts[21] == BuiltinCall("lset", None, [Var("xs"), Literal("0"), Literal("9")])
    assert stmts[22] == BuiltinCall(
        "lset", None, [ArrayGet("a", Literal("3")), Literal("0"), Literal("9")]
    )
    assert stmts[23] == BuiltinCall("dict", "create", [Literal("k"), Literal("v")])
    assert stmts[24] == BuiltinCall("dict", "get", [Var("d"), Literal("k")])
    assert stmts[25] == BuiltinCall("dict", "exists", [Var("d"), Literal("k")])
    assert stmts[26] == BuiltinCall("dict", "set", [Var("d"), Literal("k"), Literal("1")])
    assert stmts[27] == BuiltinCall(
        "dict", "set", [ArrayGet("a", Literal("3")), Literal("k"), Literal("2")]
    )
    assert stmts[28] == BuiltinCall("string", "length", [Literal("abc")])
    assert stmts[29] == BuiltinCall("string", "compare", [Literal("a"), Literal("b")])
    assert stmts[30] == BuiltinCall("split", None, [Literal("a,b"), Literal(",")])
    assert stmts[31] == BuiltinCall("join", None, [Var("xs"), Literal("-")])
    assert stmts[32] == Binary(
        "+",
        Binary("+", FunctionCall("rand", []), Unary("-", Binary("**", Literal(2), Literal(2)))),
        Unary("!", Literal(0)),
    )


def test_lowering_does_not_evaluate_expressions() -> None:
    block = _lower("expr {1 / 0}; expr {0 && [error inesperado]}")
    assert block.statements[0] == Binary("/", Literal(1), Literal(0))
    assert block.statements[1] == Binary(
        "&&",
        Literal(0),
        Block([ErrorCmd(Literal("inesperado"))]),
    )


def test_case_5_acceptance_programs_A_to_D() -> None:
    program_a = """
    proc factorial {n} {
        if {$n <= 1} {return 1}
        return [expr {$n * [factorial [expr {$n - 1}]]}]
    }
    puts [factorial 6]
    """
    ir_a = _lower(program_a)
    assert isinstance(ir_a.statements[0], Proc)
    assert ir_a.statements[0].parameters == ["n"]
    assert isinstance(ir_a.statements[1], Print)

    program_b = """
    set datos [list 4 8 15 16 23 42]
    set suma 0
    foreach dato $datos {
        set suma [expr {$suma + $dato}]
    }
    set promedio [expr {$suma / [llength $datos]}]
    puts "Promedio: $promedio"
    """
    ir_b = _lower(program_b)
    assert len(ir_b.statements) == 5
    assert isinstance(ir_b.statements[2], Foreach)
    assert isinstance(ir_b.statements[4], Print)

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
    ir_c = _lower(program_c)
    assert len(ir_c.statements) == 3
    assert isinstance(ir_c.statements[1], Foreach)
    loop_if = ir_c.statements[1].body.statements[0]
    assert isinstance(loop_if, If)
    assert isinstance(loop_if.condition, Block)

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
    ir_d = _lower(program_d)
    assert ir_d.statements[0] == ArraySet("tabla", Literal("3"), Literal("9"))
    assert isinstance(ir_d.statements[1], For)
    assert isinstance(ir_d.statements[2], Assign)
    assert isinstance(ir_d.statements[2].value, Block)
    assert isinstance(ir_d.statements[2].value.statements[0], Catch)
    assert ir_d.statements[4] == Print(ArrayGet("tabla", Literal("3")))

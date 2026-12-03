# MiniTcl educativo 1.1

Compilador e intérprete *tree-walk* en Python 3.10+ para el perfil educativo **MiniTcl 1.1**, con análisis léxico/sintáctico desacoplado, expresiones LALR(1) con `sly`, lowering a representación intermedia (IR), análisis semántico estático en dos pasadas y ejecución mediante `multimethod.multimeta` (sin usar `eval()` ni `exec()`).

## Arquitectura del compilador

```text
  Código fuente (.tcl)
          │
          ▼
  ┌─────────────────────────┐      ┌──────────────────────────────┐
  │ ScriptLexer             │      │ ExprLexer (sly.Lexer)        │
  │ (pila de modos manual)  │◄────►│ + ExprParser (sly.Parser)    │
  └───────────┬─────────────┘      │ LALR(1), 0 conflictos SR/RR  │
              ▼                    └──────────────▲───────────────┘
  ┌─────────────────────────┐                     │
  │ ScriptParser            │                     │
  │ (descendente recursivo) │                     │
  └───────────┬─────────────┘                     │
              ▼                                   │
  ┌─────────────────────────┐                     │
  │ CommandAnalyzer         ├─────────────────────┘
  │ (aridad y reanálisis)   │  -> AnalysisResult
  └───────────┬─────────────┘
              ▼
  ┌─────────────────────────┐
  │ ASTLowerer              │  -> IR (Block, FunctionCall, If, ...)
  └───────────┬─────────────┘
              ▼
  ┌─────────────────────────┐
  │ SemanticAnalyzer        │  -> SymbolTable (2 pasadas)
  └───────────┬─────────────┘
              ▼
  ┌─────────────────────────┐
  │ Interpreter (multimeta) │  -> RunResult(value, output)
  └─────────────────────────┘
```

### Estructura del repositorio

```text
MiniTCL/
├── .gitignore
├── pyproject.toml
├── README.md
├── examples/
│   ├── estadisticas.tcl
│   ├── factorial.tcl
│   ├── for_catch.tcl
│   └── histograma.tcl
├── src/minitcl/
│   ├── __init__.py
│   ├── cli.py
│   ├── errors.py
│   ├── frontend/
│   │   ├── __init__.py
│   │   ├── _lex_common.py
│   │   ├── ast_nodes.py
│   │   ├── command_analyzer.py
│   │   ├── expr_lexer.py
│   │   ├── expr_parser.py
│   │   ├── lists.py
│   │   ├── script_lexer.py
│   │   └── script_parser.py
│   ├── ir/
│   │   ├── __init__.py
│   │   ├── lowerer.py
│   │   └── nodes.py
│   ├── semantic/
│   │   ├── __init__.py
│   │   ├── analyzer.py
│   │   └── symbols.py
│   └── runtime/
│       ├── __init__.py
│       ├── builtins.py
│       ├── environment.py
│       ├── interpreter.py
│       ├── math_funcs.py
│       └── values.py
└── tests/
    ├── __init__.py
    ├── test_command_analyzer.py
    ├── test_diagnostics.py
    ├── test_e2e_minitcl.py
    ├── test_expr_functions.py
    ├── test_interpreter_workshop.py
    ├── test_lexer.py
    ├── test_lowering.py
    ├── test_model.py
    ├── test_parser.py
    └── test_semantic.py
```

### Responsabilidades por módulo

| Módulo | Responsabilidad |
|---|---|
| `src/minitcl/errors.py` | Posiciones `Span`, `cover`, `offset_to_line_col`, `_SOURCE_REGISTRY` y jerarquía `MiniTclError` → `ParseError`, `SemanticError`, `MiniTclRuntimeError`. |
| `src/minitcl/frontend/ast_nodes.py` | Nodos del AST sintáctico (`Script`, `Command`, `Word`, `Literal`, `Variable`, `CommandSubstitution`, `Expr`, `FunctionCall`, etc.), `TokenCursor` y `show_ast`. |
| `src/minitcl/frontend/script_lexer.py` | Lexer manual con pila de modos (`NORMAL`, `QUOTED`, `SUBST`), manejo de llaves `{...}` y escapes. |
| `src/minitcl/frontend/script_parser.py` | Parser descendente recursivo (`ScriptParser`, `parse_minitcl`, `read_substitution`). |
| `src/minitcl/frontend/expr_lexer.py` | Lexer SLY para `expr` con `COMMA`, `IDENT`, `VAR`, `STRING` literal y callback `CMD_SUBST`. |
| `src/minitcl/frontend/expr_parser.py` | Parser LALR(1) para `expr` (`ExprParser`, `parse_minitcl_expr`, `expr_shape`) sin conflictos SR/RR. |
| `src/minitcl/frontend/lists.py` | Lector y formateador estructural de listas (`parse_list`, `format_list`). |
| `src/minitcl/frontend/command_analyzer.py` | Validación estática de los 26 comandos incorporados y reanálisis de condiciones/cuerpos entre llaves (`AnalysisResult`). |
| `src/minitcl/ir/nodes.py` | Nodos del IR compatibles con el taller 70/30 y extensiones 1.1 (sin `from __future__ import annotations`). |
| `src/minitcl/ir/lowerer.py` | `ASTLowerer` y `lower_program`, propagación de `Span`, desazucaramiento de `if/elseif/else` y desdoblamiento de destinos `a(k)`. |
| `src/minitcl/semantic/symbols.py` | `SymbolKind`, `ProcSignature`, `Scope` y `SymbolTable` (pila de ámbitos y firmas globales). |
| `src/minitcl/semantic/analyzer.py` | `SemanticAnalyzer` de 2 pasadas: recolección de `proc` y validación de `break`/`continue`/`return`/`global`, aridad y conflictos escalar/arreglo. |
| `src/minitcl/runtime/values.py` | `ValueOps`, `TclDict` y conversiones (`stringify`, `number`, `integer`, `boolean`). |
| `src/minitcl/runtime/math_funcs.py` | `MathFunctions` con las 31 funciones de `expr` y semilla LCG por instancia. |
| `src/minitcl/runtime/environment.py` | `Environment` con pila de marcos, enlaces `global` y arreglos asociativos. |
| `src/minitcl/runtime/builtins.py` | Implementación en tiempo de ejecución de listas, diccionarios, cadenas, `split` y `join`. |
| `src/minitcl/runtime/interpreter.py` | `Interpreter(metaclass=multimeta)` (sin `from __future__ import annotations`), señales de control y fachada `MiniTcl`. |
| `src/minitcl/__init__.py` | API pública unificada (`compile_source`, `run_source`, excepciones y `Span`). |
| `src/minitcl/cli.py` | Interfaz de línea de comandos (`minitcl`). |

## Instalación y pruebas

Requiere Python 3.10 o superior.

```bash
python -m pip install -e ".[dev]"
pytest -v
```

## Uso de la CLI y la API Python

### Línea de comandos (`minitcl`)

```bash
# Ejecutar scripts de ejemplo
minitcl examples/factorial.tcl
minitcl examples/estadisticas.tcl
minitcl examples/histograma.tcl
minitcl examples/for_catch.tcl

# Modos de inspección y verificación estática
minitcl --tokens examples/factorial.tcl
minitcl --ast examples/factorial.tcl
minitcl --ir examples/factorial.tcl
minitcl --check examples/factorial.tcl

# Límites de ejecución opcionales (valores por defecto: 10000 y 80)
minitcl --max-steps 5000 --max-depth 64 examples/factorial.tcl

# También ejecutable como módulo
python -m minitcl.cli --help
```

Códigos de salida: `0` en éxito y `1` ante errores de lectura, léxicos, sintácticos, semánticos o de ejecución (reportados en `stderr` con archivo, línea, columna y fragmento afectado).

### Suite de pruebas (`tests/`)

- `test_model.py`: `Span`, `cover`, `offset_to_line_col`, `ParseError` y `TokenCursor`.
- `test_lexer.py`: `ScriptLexer` (pila de modos, `base_offset`, barra invertida) y `ExprLexer`.
- `test_parser.py`: `ScriptParser`, `ExprParser` LALR(1) (0 conflictos SR/RR), `CMD_SUBST` y `FunctionCall`.
- `test_command_analyzer.py`: listas (`parse_list`/`format_list`), 26 comandos `BUILTINS` y matriz de validación.
- `test_lowering.py`: nodos IR (sin `__future__.annotations`) y `ASTLowerer`.
- `test_semantic.py`: `SymbolTable`, `SemanticAnalyzer` en dos pasadas y `SemanticError`.
- `test_interpreter_workshop.py`: 31 casos + 4 integración del taller 70/30 + 6 pruebas propias (`E1–E6`).
- `test_expr_functions.py`: las 31 funciones matemáticas en `expr`, cortocircuito y semilla `srand`/`rand`.
- `test_diagnostics.py`: errores localizados en las 4 fases, API pública y CLI.
- `test_e2e_minitcl.py`: ejecución completa de `examples/` y semántica integral de MiniTcl 1.1.

### API en Python

```python
from minitcl import compile_source, run_source

code = """
set x 9
puts [expr {max(abs(-10), sqrt($x), pow(2, 3))}]
"""

ir_block = compile_source(code, source_name="ejemplo.tcl")
result = run_source(code, source_name="ejemplo.tcl")
print(result.output)       # ['10']
print(result.text_output)  # '10\n'
```

## Resumen del lenguaje MiniTcl 1.1

### 26 comandos incorporados

- **Variables y salida:** `set`, `unset`, `incr`, `append`, `puts` (`-nonewline`).
- **Expresiones y control de flujo:** `expr`, `if` (`then`, `elseif`, `else`), `while`, `for`, `foreach`.
- **Procedimientos, alcance y errores:** `proc`, `return`, `break`, `continue`, `global`, `catch`, `error`.
- **Biblioteca mínima de datos:** `list`, `llength`, `lindex`, `lappend`, `lset`, `dict` (`create`, `get`, `exists`, `set`), `string` (`length`, `tolower`, `toupper`, `compare`), `split`, `join`.

### 31 funciones matemáticas y de conversión en `expr`

- **Trigonométricas e hiperbólicas (10):** `acos`, `asin`, `atan`, `atan2`, `cos`, `cosh`, `sin`, `sinh`, `tan`, `tanh`.
- **Exponenciales y raíces (6):** `exp`, `log`, `log10`, `sqrt`, `isqrt`, `pow`.
- **Aritméticas, redondeo y variádicas (8):** `abs`, `ceil`, `floor`, `fmod`, `hypot`, `round`, `min`, `max`.
- **Conversión y aleatorios (7):** `bool`, `double`, `entier`, `int`, `wide`, `srand`, `rand`.

### Límites del perfil estático de MiniTcl 1.1

- Los nombres de comandos deben ser identificadores literales simples (se rechazan nombres calculados como `$cmd arg`).
- Las expresiones de `expr` y condiciones de `if`/`elseif`/`while`/`for`, así como los cuerpos de bloques y parámetros de `proc`, deben ir entre llaves `{...}`.
- Las referencias a arreglos aceptan únicamente índices literales simples (`$a(clave)`, `set a(3) 9`); no se admiten índices dinámicos `$a($i)`.
- No se permite continuación de línea mediante `\` + salto de línea fuera de comentarios y llaves `{...}`, ni concatenación pegada tras cerrar llaves o comillas (`{a}b`, `"a"b`).
- Dentro de comillas en `expr`, las cadenas son literales sin interpolación (`$` y `[` deben escaparse).
- Los procedimientos tienen aridad fija (sin valores por defecto ni `args` variádico) y las señales `return`/`break`/`continue` no se capturan en `catch` ni cruzan fronteras indebidas.

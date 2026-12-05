# Python++ Compiler

A complete compiler for **Python++**, a small educational programming language
designed for **CS 4031 – Compiler Construction** (FAST-NUCES Faisalabad-Chiniot
Campus). Python++ combines Python's readability (English keywords such as
`AND`, `OR`, `NOT`, a simple `PRINT`) with C++'s structure (explicit types,
semicolons, braces).

The compiler is written in Python and implements all **seven phases** of the
assignment, from lexical analysis to target code for a simulated register
machine. Every phase can show its output, so you can follow a program through
the whole compiler.

```
START
    PRINT("Hello, World!");
STOP
```

---

## Contents

1. [Requirements](#requirements)
2. [Quick start](#quick-start)
3. [Web interface](#web-interface)
4. [Project layout](#project-layout)
5. [Command-line options](#command-line-options)
6. [The seven phases](#the-seven-phases)
7. [Parsing-technique demonstrations](#parsing-technique-demonstrations)
8. [Testing and verification](#testing-and-verification)
9. [Example programs](#example-programs)
10. [Known limitations](#known-limitations)

---

## Requirements

- **Python 3.10 or newer** (developed and tested with Python 3.13).
- The compiler itself (`pypp/`, `main.py`) uses only the Python standard
  library.
- **PLY** (Python Lex-Yacc) is needed only for the separate LALR(1)
  demonstration in `parser_study/ply_lalr/`.
- **Streamlit** is needed only for the web interface (`app.py`).

Install both with:

```powershell
python -m pip install -r requirements.txt
```

The PLY tests are skipped automatically if PLY is not installed.

---

## Quick start

Run all commands from the project folder.

Compile a program and show the output of every phase:

```powershell
python main.py examples/hello.pypp
```

Compile and run a program (on the simulated target machine):

```powershell
python main.py examples/08_functions.pypp --run
```

Run a program that reads input, typing the input at the keyboard:

```powershell
python main.py examples/10_input_output.pypp --run
```

Run the full test suite:

```powershell
python -m unittest discover -s tests -v
```

## Web interface

`app.py` is a web page for the compiler, built with
[Streamlit](https://streamlit.io). The web page does not change the
compiler: it runs `main.py` on the code, exactly like the terminal commands
above, with a time limit of 15 seconds per run.

The page has three parts, chosen from the navigation bar at the top:

- **Compiler**
  - The **sidebar** holds the settings: an example picker, the phases to show
    (grouped as front end, intermediate code, optimization and code
    generation), the run mode (target machine, TAC interpreter or no run),
    *Skip optimization*, and the input for `INPUT` statements.
  - The **main area** holds the code editor and the **Compile** button.
  - After compiling, a coloured **status bar** shows the result: success,
    errors, runtime error or time limit. Any error messages are listed under
    it.
  - A **summary row** shows the number of tokens, errors, TAC instructions
    before and after optimization, and target instructions, taken from the
    `Summary:` line of the output.
  - Each phase appears in its own **tab**. Every code block has a copy
    button, and **Download output** saves the full text.
- **Parsing techniques**: runs the FIRST/FOLLOW, LL(1), LR and SDD
  demonstrations.
- **About**: shows this README.

### Light and dark mode

The page opens in **light mode** when the computer is set to light mode (the
default on most computers). To switch, open the **⋮** menu at the top right
and choose **Light**, **Dark** or **System**. The browser remembers the
choice. The sidebar shows which mode is active.

Both colour schemes are defined in `.streamlit/config.toml`: `[theme]` holds
the shared settings (indigo accent colour, fonts), and `[theme.light]` and
`[theme.dark]` hold the colours of each mode. Streamlit 1.68 or newer is
needed for these settings.

Run it on your own computer:

```powershell
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

The page opens in your browser at `http://localhost:8501`. Press `Ctrl+C`
in the terminal to stop it.

### Putting it online (free)

1. Upload the project to a GitHub repository, with `app.py` and
   `requirements.txt` at the top level of the repository.
2. Sign in to [share.streamlit.io](https://share.streamlit.io) with GitHub.
3. Click **Create app**, choose the repository and branch, set the main
   file to `app.py`, and click **Deploy**.

---

## Project layout

```
cc project/
├── .streamlit/
│   └── config.toml                          light and dark theme of the web page
├── docs/
│   └── Python++_Language_Specification.md   language specification v1.1
├── pypp/                                    the compiler
│   ├── tokens.py           token types, keyword table              (Phase 2)
│   ├── lexer.py            hand-written lexical analyzer           (Phase 2)
│   ├── ast_nodes.py        abstract syntax tree classes            (Phase 3)
│   ├── parser.py           hand-written recursive-descent parser   (Phase 3)
│   ├── ast_printer.py      tree / expression printing              (Phase 3)
│   ├── symbol_table.py     scopes, symbols, storage offsets        (Phase 4)
│   ├── semantic.py         type checking and semantic rules        (Phase 4)
│   ├── tac.py              three-address code, quads, triples      (Phase 5)
│   ├── tac_generator.py    AST -> TAC translation                  (Phase 5)
│   ├── tac_interpreter.py  runs TAC (used to verify phases 5-7)    (Phase 5)
│   ├── flowgraph.py        basic blocks, flow graph, DAG, liveness (Phase 6)
│   ├── optimizer.py        machine-independent optimizations       (Phase 6)
│   ├── codegen.py          register-machine code generator         (Phase 7)
│   └── vm.py               target-machine simulator                (Phase 7)
├── parser_study/                            parsing-technique demos
│   ├── grammar.py          grammars, FIRST/FOLLOW (reads G1/G2 from the spec)
│   ├── first_follow.py     FIRST/FOLLOW sets and LL(1) check
│   ├── ll1_table.py        LL(1) table and table-driven parse traces
│   ├── lr_tables.py        LR(0), SLR(1), CLR(1), LALR(1) tables and traces
│   ├── sdd_demo.py         S-attributed and L-attributed definitions
│   └── ply_lalr/           PLY lexer, LALR(1) parser for G1, verify.py
├── examples/                                eleven valid example programs
├── tests/                                   307 automated tests
├── main.py                                  command-line driver
├── app.py                                   web interface (Streamlit)
├── requirements.txt                         PLY (LALR demo), Streamlit (web page)
└── README.md
```

---

## Command-line options

```
python main.py FILE.pypp [options]
```

| Option | Shows / does | Phase |
|---|---|---|
| *(no option)* | tokens, typed AST, symbol table, TAC, optimized TAC, target code | all |
| `--tokens` | token table (type, category, lexeme, line, column) | 2 |
| `--ast` | abstract syntax tree (with types after Phase 4) | 3, 4 |
| `--symbols` | symbol table: scopes, kinds, types, offsets, frame sizes | 4 |
| `--tac` | three-address code listing | 5 |
| `--quads` | TAC as quadruples | 5 |
| `--triples` | TAC as triples | 5 |
| `--indirect` | TAC as indirect triples | 5 |
| `--blocks` | basic blocks, flow graph and loops | 6 |
| `--dag` | DAG of every basic block | 6 |
| `--opt` | optimized TAC and an optimization report | 6 |
| `--asm` | target machine code | 7 |
| `-o FILE` | save the target machine code to `FILE` | 7 |
| `--run` | run the target code on the simulated machine | 7 |
| `--run-tac` | run the TAC with the TAC interpreter instead | 5, 6 |
| `--no-opt` | skip optimization for `--asm` / `--run` / `--run-tac` | 6 |
| `--input FILE` | read `INPUT` data from `FILE` instead of the keyboard | – |

Options can be combined, e.g. `--opt --asm --run`. Errors and warnings are
always printed, and each phase runs only when the earlier phases found no
errors.

**Exit codes:** `0` success, `1` lexical/syntax/semantic errors, `2` a file
could not be read or written, `3` runtime error while running.

---

## The seven phases

### Phase 1 – Language specification and grammar design

[`docs/Python++_Language_Specification.md`](docs/Python++_Language_Specification.md)
(v1.1) defines the whole language:

- lexical rules, the **28 keywords**, five data types (`INT`, `FLOAT`,
  `CHAR`, `STRING`, `BOOL`), operators with precedence and associativity;
- `IF` / `ELSE IF` / `ELSE` (braces are mandatory, so there is no dangling
  ELSE), `SWITCH`-`CASE`-`DEFAULT` without fall-through, C-style `FOR`,
  `WHILE`, `DO-WHILE`, functions, one-dimensional arrays, `INPUT`, `PRINT`,
  `//` and `/* */` comments;
- scope, type-compatibility and error-handling rules;
- **grammar G1** (natural, left-recursive BNF for LR parsers) and **grammar
  G2** (after left-recursion elimination and left factoring, LL(1)), with
  FIRST/FOLLOW sets, the LL(1) proof, dangling-ELSE discussion and Chomsky
  classification;
- 11 valid example programs and 32 invalid ones (lexical, syntax, semantic)
  with the expected errors.

### Phase 2 – Lexical analysis (`pypp/lexer.py`)

A hand-written scanner reads the source one character at a time; the first
character selects a small state machine (identifier/keyword, number,
character, string, comment, operator). Two-character operators are tried
before one-character ones (maximal munch), and keywords are recognised by
looking up a whole identifier in the keyword table, so `IFX` is an
identifier. Lexical errors (invalid characters, malformed numbers, bad
escapes, unterminated strings and comments, ...) are reported with line and
column, and scanning continues.

### Phase 3 – Syntax analysis (`pypp/parser.py`)

A **hand-written recursive-descent parser** for grammar G2: one method per
non-terminal, one token of lookahead. Left-recursive operator levels are
loops that build a left-associative AST. Syntax errors use **panic-mode
recovery** (skip to `;`, `}`, `STOP` or a statement keyword), so several
errors are reported in one run, with specific messages for common mistakes
(`i++`, chained assignment, `ELSE` without `IF`, ...).

### Phase 4 – Syntax-directed translation and semantic analysis (`pypp/semantic.py`)

A tree walk with a **symbol table of nested scopes** implements all 18
semantic checks of the specification: declarations and scopes, type
compatibility (only `INT → FLOAT` is implicit), BOOL conditions, function
calls and returns, missing returns, `BREAK`/`CONTINUE` placement, `SWITCH`
rules, array rules, constants and division by a constant zero. Every
expression receives a type, and explicit `IntToFloat` nodes are inserted for
implicit conversions. Types flow up the tree as synthesized attributes; the
declared type and the context flow down as inherited attributes
(see also `parser_study/sdd_demo.py`).

### Phase 5 – Intermediate code generation (`pypp/tac_generator.py`)

Translates the typed AST into **three-address code**, shown as a listing,
**quadruples**, **triples** or **indirect triples**. Boolean conditions use
**jumping code with short-circuit evaluation**; loops, `SWITCH`, calls
(`param` / `call`), arrays, input/output and conversions each have their
own translation scheme. A TAC interpreter runs the generated code so that its
meaning can be checked against the specification.

### Phase 6 – Code optimization (`pypp/optimizer.py`, `pypp/flowgraph.py`)

The TAC is split into **basic blocks** (leader algorithm) and a **flow
graph**; each block can be shown as a **DAG**. The optimizer repeats these
passes until nothing changes:

- constant folding, constant propagation, copy propagation;
- common sub-expression elimination (value numbering, i.e. the block DAG);
- algebraic simplification and strength reduction (`x * 2 → x + x`, and
  induction variables: `t = i * 4` in a loop becomes `t = t + 4` after each
  `i = i + 1`);
- dead-code elimination using **liveness analysis**, unreachable-code
  elimination, jump optimization, copy coalescing;
- **loop-invariant code motion** using dominators and natural loops.

Operations that can fail at run time are never removed or moved, so runtime
errors are preserved.

### Phase 7 – Target code generation (`pypp/codegen.py`, `pypp/vm.py`)

Generates assembly for a simulated **register machine** with registers
`R0`–`R7`, `SP`, `FP`, a downward-growing stack and byte-addressed memory.
It uses the standard **register and address descriptors** with a `getReg`
function and **spilling**; liveness information avoids storing dead values.
Functions follow a documented calling convention (arguments pushed by the
caller, result in `R0`, `FP`-based stack frames). The simulator executes the
code and detects runtime errors (division by zero, array index out of range,
invalid input, invalid `CHAR` value).

---

## Parsing-technique demonstrations

The assignment also asks for a study of parsing methods. These tools read
grammars G1 and G2 directly from the specification:

| Command | Demonstrates |
|---|---|
| `python parser_study/first_follow.py` | FIRST/FOLLOW sets of G2 and the LL(1) check |
| `python parser_study/ll1_table.py` | LL(1) table and a predictive-parse trace |
| `python parser_study/ll1_table.py --file examples/hello.pypp --trace` | table-driven LL(1) parse of a real program |
| `python parser_study/lr_tables.py` | LR(0)/SLR(1)/CLR(1)/LALR(1) comparison + shift-reduce trace |
| `python parser_study/lr_tables.py --grammar assign --method slr` | a grammar that is LALR(1) but not SLR(1) |
| `python parser_study/lr_tables.py --grammar g1 --summary` | the Python++ grammar under all four LR methods |
| `python parser_study/ply_lalr/ply_parser.py examples/08_functions.pypp --ast` | PLY-generated LALR(1) parser for G1 |
| `python parser_study/ply_lalr/verify.py` | end-to-end verification of the PLY parser (report below) |
| `python parser_study/sdd_demo.py` | S-attributed and L-attributed definitions with annotated parse trees |

Results for grammar G1:

| Method | States | Conflicts |
|---|---|---|
| LR(0) | 232 | 56 shift/reduce (G1 is not LR(0)) |
| SLR(1) | 232 | 0 |
| CLR(1) | 1213 | 0 |
| LALR(1) | 232 | 0 (confirmed by PLY) |

Grammar G2 is LL(1) (no conflicts).

### PLY verification

PLY is an independent, generator-based implementation of grammar G1, so it
is used to cross-check both the grammar and the hand-written front end.
`python parser_study/ply_lalr/verify.py` runs nine checks and prints a report:

| # | Check | Result |
|---|---|---|
| 1 | PLY grammar is **exactly** G1 from the specification, rule for rule | 130 / 130 productions |
| 2 | no conflicts in PLY's LALR(1) and SLR(1) tables | 0 and 0 |
| 3 | PLY's automaton has the same size as `lr_tables.py`'s | 232 states (LALR and SLR) |
| 4 | PLY lexer produces the same tokens as the hand-written lexer | all programs |
| 5 | spec and example programs accepted with an **identical AST** | 37 / 37 |
| 6 | spec syntax-error examples rejected at the **same line and column** | 11 / 11 |
| 7 | hand-picked edge-case errors rejected at the same position | 20 / 20 |
| 8 | random valid programs accepted with an identical AST | 200 / 200 |
| 9 | random programs with one token deleted: same accept/reject and same first-error position | 500 / 500 |

Checks 6, 7 and 9 work because both parsers have the *valid-prefix
property*: they stop at the first token that cannot continue a valid
program. A larger run (`--random 300 --mutations 1500 --seed 77`) also
passes. The verification found one real difference, now fixed: the
recursive-descent parser reported an array parameter (`INT a[]`) at the
name instead of at the `[`.

---

## Testing and verification

```powershell
python -m unittest discover -s tests -v
```

| Test file | Tests | Covers |
|---|---|---|
| `test_lexer.py` | 70 | tokens, keywords, literals, comments, positions, lexical errors |
| `test_parser.py` | 68 | grammar, precedence, AST, error messages and recovery |
| `test_parser_study.py` | 31 | FIRST/FOLLOW, LL(1), LR tables, PLY verification |
| `test_semantic.py` | 44 | scopes, types, all semantic checks, SDD demo |
| `test_tac.py` | 47 | TAC shape, representations, execution, runtime errors |
| `test_optimizer.py` | 27 | blocks, DAG, each optimization, equivalence |
| `test_codegen.py` | 20 | calling convention, frames, registers, spilling, equivalence |
| **total** | **307** | |

The tests use the example programs **from the specification itself**
(sections 26 and 27), so the compiler is always checked against the
documented language. Correctness of the back end is checked by running code,
not only by inspecting it:

- every valid example program produces exactly the output printed in the
  specification;
- each of the documented invalid programs produces the documented error;
- optimized TAC behaves exactly like unoptimized TAC on all examples and on
  **300 random programs**;
- the generated machine code behaves exactly like its TAC — same output,
  same runtime error message and line — on all examples and on **250 random
  programs**, with and without optimization.

---

## Example programs

| File | Shows |
|---|---|
| `examples/hello.pypp` | Hello World |
| `examples/02_data_types.pypp` | the five data types |
| `examples/03_variables.pypp` | declarations, constants, compound assignment |
| `examples/04_arithmetic.pypp` | arithmetic, precedence, casts |
| `examples/05_conditions.pypp` | `IF` / `ELSE IF` / nested `IF`, logical operators |
| `examples/06_switch_case.pypp` | `SWITCH` with `INT` and `CHAR` |
| `examples/07_loops.pypp` | `FOR`, `WHILE`, `DO-WHILE`, `BREAK`, `CONTINUE` |
| `examples/08_functions.pypp` | functions, parameters, recursion |
| `examples/09_arrays.pypp` | arrays and indexing |
| `examples/10_input_output.pypp` | `INPUT` and `PRINT` |
| `examples/11_student_results.pypp` | a combined program using most features |

Example session:

```powershell
python main.py examples/11_student_results.pypp --run
```

```
Enter student name:
Sara Khan
Enter marks for subject 1 (0-100):
90
...
Student : Sara Khan
Total   : 340 / 500
Average : 68.0
Grade   : C
```

---

## Known limitations

These are deliberate simplifications, documented so they are not mistaken
for bugs:

- **Language (by design, v1.1):** no array parameters (functions use global
  arrays), one-dimensional arrays only, no `++`/`--`, `PRINT` always ends the
  line.
- **Optimization:** constant and copy propagation work inside a basic block
  (not across blocks); induction-variable strength reduction handles the
  common pattern `t = i * k` with `i = i ± c`, not more general forms.
- **Register allocation** is per basic block; values are stored to memory at
  block ends.
- **Target machine** is a simulation: registers hold values of any Python++
  type and memory is a mapping from addresses to values, rather than raw
  bytes.
- **Error recovery:** after a syntax error the AST is incomplete, so semantic
  analysis is skipped until the syntax errors are fixed.

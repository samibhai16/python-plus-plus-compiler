"""Command-line driver for the Python++ compiler.

Implemented phases:
    Phase 2 - lexical analysis      (token table)
    Phase 3 - syntax analysis       (recursive-descent parser, AST)
    Phase 4 - semantic analysis     (symbol table, type checking, typed AST)
    Phase 5 - intermediate code     (three-address code)
    Phase 6 - code optimization     (basic blocks, DAG, optimized TAC)
    Phase 7 - target code           (register-machine assembly + simulator)

Usage::

    python main.py examples/hello.pypp              # all phase outputs
    python main.py examples/hello.pypp --tokens     # token table
    python main.py examples/hello.pypp --ast        # typed AST
    python main.py examples/hello.pypp --symbols    # symbol table
    python main.py examples/hello.pypp --tac        # three-address code
    python main.py examples/hello.pypp --quads      # TAC as quadruples
    python main.py examples/hello.pypp --triples    # TAC as triples
    python main.py examples/hello.pypp --indirect   # TAC as indirect triples
    python main.py examples/hello.pypp --blocks     # basic blocks / flow graph
    python main.py examples/hello.pypp --dag        # DAG of every basic block
    python main.py examples/hello.pypp --opt        # optimized TAC + report
    python main.py examples/hello.pypp --asm        # target machine code
    python main.py examples/hello.pypp -o hello.asm # save the target code
    python main.py examples/hello.pypp --run        # run the target code
    python main.py examples/hello.pypp --run-tac    # run the optimized TAC
    python main.py examples/hello.pypp --run --no-opt   # skip optimization
    python main.py prog.pypp --run --input data.txt # INPUT read from a file
    (options can be combined, e.g. --opt --asm --run)

Errors and warnings are always printed.  Each phase runs only when the
previous phases found no errors.  ``--run`` executes the generated target
code on the simulated machine; ``--run-tac`` executes the TAC with the TAC
interpreter instead.  ``--no-opt`` makes both use the unoptimized TAC.
INPUT is read from the keyboard or from ``--input FILE``.

Exit codes: 0 = no errors, 1 = lexical, syntax or semantic errors found,
2 = a file could not be read or written, 3 = runtime error while running.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import List, Optional

from pypp import SPEC_VERSION, Token
from pypp.ast_printer import format_ast
from pypp.codegen import format_target, generate_target
from pypp.flowgraph import format_dags, format_flow_graph
from pypp.optimizer import optimize
from pypp.semantic import check
from pypp.tac import (format_indirect_triples, format_quadruples,
                      format_tac, format_triples)
from pypp.tac_generator import generate_tac
from pypp.tac_interpreter import PyppRuntimeError, TACInterpreter
from pypp.vm import VirtualMachine

VIEWS = ("tokens", "ast", "symbols", "tac", "quads", "triples", "indirect",
         "blocks", "dag", "opt", "asm")


def format_token_table(tokens: List[Token]) -> str:
    """Return the tokens as an aligned, human-readable table."""
    header = f"{'LINE':>4}  {'COL':>4}  {'TOKEN TYPE':<15} {'CATEGORY':<11} LEXEME"
    lines = [header, "-" * len(header) + "-" * 20]
    for tok in tokens:
        lexeme = tok.lexeme if tok.lexeme else "<end of file>"
        lines.append(f"{tok.line:>4}  {tok.column:>4}  {tok.type.value:<15} "
                     f"{tok.type.category.value:<11} {lexeme}")
    return "\n".join(lines)


def read_source(path: Path) -> str:
    """Read a source file as UTF-8 text (spec 3.1)."""
    return path.read_text(encoding="utf-8")


def _read_file(path: Path, what: str) -> Optional[str]:
    try:
        return read_source(path)
    except FileNotFoundError:
        print(f"error: {what} not found: {path}", file=sys.stderr)
    except UnicodeDecodeError:
        print(f"error: {path} is not valid UTF-8/ASCII text", file=sys.stderr)
    except OSError as exc:
        print(f"error: cannot read {path}: {exc}", file=sys.stderr)
    return None


def _parse_args(argv: Optional[List[str]]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Python++ compiler - phases 2 to 7")
    parser.add_argument("source", help="path to a .pypp source file")
    views = {
        "tokens": "show the token table",
        "ast": "show the (typed) abstract syntax tree",
        "symbols": "show the symbol table",
        "tac": "show the three-address code",
        "quads": "show the TAC as quadruples",
        "triples": "show the TAC as triples",
        "indirect": "show the TAC as indirect triples",
        "blocks": "show the basic blocks and flow graph",
        "dag": "show the DAG of every basic block",
        "opt": "show the optimized TAC and the report",
        "asm": "show the target machine code",
    }
    for name, text in views.items():
        parser.add_argument(f"--{name}", action="store_true", help=text)
    parser.add_argument("-o", "--output", metavar="FILE",
                        help="write the target machine code to FILE")
    parser.add_argument("--run", action="store_true",
                        help="run the target code on the simulated machine")
    parser.add_argument("--run-tac", action="store_true",
                        help="run the TAC with the TAC interpreter")
    parser.add_argument("--no-opt", action="store_true",
                        help="use the unoptimized TAC for --asm and --run")
    parser.add_argument("--input", metavar="FILE",
                        help="file with the INPUT data for --run")
    return parser.parse_args(argv)


def run(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)
    running = args.run or args.run_tac
    chosen = {v for v in VIEWS if getattr(args, v)}
    if not chosen and not running and not args.output:
        chosen = {"tokens", "ast", "symbols", "tac", "opt", "asm"}

    path = Path(args.source)
    source = _read_file(path, "file")
    if source is None:
        return 2
    input_text = None
    if args.input:
        input_text = _read_file(Path(args.input), "input file")
        if input_text is None:
            return 2

    print(f"Python++ compiler (spec v{SPEC_VERSION}): {path}")
    if path.suffix != ".pypp":
        print(f"[Warning] '{path.name}' does not use the .pypp extension")
    print()

    result = check(source)
    front = result.parse
    semantic = result.semantic
    tac = optimized = target = None
    if semantic is not None and not semantic.has_errors:
        tac = generate_tac(front.program)
        optimized = optimize(tac)
        target = generate_target(tac if args.no_opt else optimized.program)

    if "tokens" in chosen:
        print("=== Phase 2: Lexical analysis ===")
        print(format_token_table(front.tokens))
        print()
    if "ast" in chosen:
        title = ("Phase 4: Typed AST" if semantic is not None
                 else "Phase 3: Syntax analysis (AST)")
        print(f"=== {title} ===")
        print(format_ast(front.program))
        print()
    if "symbols" in chosen and semantic is not None:
        print("=== Phase 4: Symbol table ===")
        print(semantic.symbols.format())
        print()
    if tac is not None:
        if "tac" in chosen:
            print("=== Phase 5: Three-address code ===")
            print(format_tac(tac))
        if "quads" in chosen:
            print("=== Phase 5: Quadruples ===")
            print(format_quadruples(tac))
        if "triples" in chosen:
            print("=== Phase 5: Triples ===")
            print(format_triples(tac))
        if "indirect" in chosen:
            print("=== Phase 5: Indirect triples ===")
            print(format_indirect_triples(tac))
        if "blocks" in chosen:
            print("=== Phase 6: Basic blocks and flow graph ===")
            for func in tac.functions:
                name = "main" if func.is_main else func.name
                print(format_flow_graph(name, func.code))
                print()
        if "dag" in chosen:
            print("=== Phase 6: DAG of each basic block ===")
            for func in tac.functions:
                name = "main" if func.is_main else func.name
                print(format_dags(name, func.code))
                print()
        if "opt" in chosen:
            print("=== Phase 6: Optimized three-address code ===")
            print(format_tac(optimized.program))
            print(optimized.report.format())
            print()
        if "asm" in chosen:
            title = "unoptimized" if args.no_opt else "optimized"
            print(f"=== Phase 7: Target code (from {title} TAC) ===")
            print(format_target(target))
        if args.output:
            try:
                Path(args.output).write_text(format_target(target),
                                             encoding="utf-8")
            except OSError as exc:
                print(f"error: cannot write {args.output}: {exc}",
                      file=sys.stderr)
                return 2
            print(f"Target code written to {args.output}")
            print()

    messages = [*result.warnings, *front.lexical_errors, *front.syntax_errors]
    if semantic is not None:
        messages += semantic.errors
    for message in messages:
        print(message)
    if messages:
        print()

    semantic_errors = len(semantic.errors) if semantic else 0
    summary = (f"Summary: {len(front.tokens)} tokens, "
               f"{len(front.lexical_errors)} lexical error(s), "
               f"{len(front.syntax_errors)} syntax error(s), "
               f"{semantic_errors} semantic error(s), "
               f"{len(result.warnings)} warning(s)")
    if tac is not None:
        summary += (f", {tac.instruction_count()} TAC instructions "
                    f"({optimized.program.instruction_count()} after "
                    f"optimization), {target.instruction_count()} target "
                    f"instructions")
    print(summary)
    if semantic is None:
        print("Semantic analysis was skipped because of the errors above; "
              "the AST is incomplete.")
    if result.has_errors:
        if running:
            print("The program was not run because of the errors above.")
        return 1

    if running:
        print()
        engine = "target machine" if args.run else "TAC interpreter"
        print(f"=== Program output ({engine}) ===")
        sys.stdout.flush()

        def write(text: str) -> None:
            sys.stdout.write(text)
            sys.stdout.flush()

        source_kwargs = ({"input_text": input_text}
                         if input_text is not None
                         else {"readline": sys.stdin.readline})
        if args.run:
            runner = VirtualMachine(target, write=write, **source_kwargs)
        else:
            runner = TACInterpreter(tac if args.no_opt
                                    else optimized.program,
                                    write=write, **source_kwargs)
        try:
            runner.run()
        except PyppRuntimeError as error:
            sys.stdout.flush()
            print(f"\n{error}")
            return 3
    return 0


def main() -> None:
    # Make sure box-drawing characters and non-ASCII text print on Windows.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    sys.exit(run())


if __name__ == "__main__":
    main()

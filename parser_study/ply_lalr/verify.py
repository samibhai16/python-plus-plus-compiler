"""End-to-end verification of the PLY LALR(1) parser (Phase 3).

PLY is an independent, generator-based implementation of grammar G1.  This
script checks that it agrees with the specification and with the main
(hand-written) compiler front end, and prints a report.  Checks:

1. **Grammar** - the PLY productions are exactly the productions of G1 as
   printed in specification section 21 (rule for rule, after renaming
   ``<for-init>`` -> ``for_init`` and ``';'`` -> ``SEMI``).
2. **Conflicts** - PLY reports no shift/reduce or reduce/reduce conflicts
   for LALR(1) or for SLR(1).
3. **Automaton** - PLY's LALR(1) and SLR(1) tables have the same number of
   states as the tables built by ``parser_study/lr_tables.py``.
4. **Lexer** - the PLY lexer produces the same tokens (type and value) as
   the hand-written lexer.
5. **Valid programs** - PLY accepts every valid program and builds exactly
   the same AST as the recursive-descent parser.
6. **Invalid programs** - PLY rejects every syntax-error example of
   section 27.2 and detects the error at the same line and column as the
   recursive-descent parser.  Both parsers have the *valid-prefix
   property* (they stop at the first token that cannot continue a valid
   program), so they must agree.
7. **Edge cases** - the same for hand-picked errors that random programs
   rarely produce (array parameters, empty INPUT, two DEFAULTs, ...).
8. **Random programs** - checks 4 and 5 on randomly generated programs.
9. **Mutated programs** - one random token is deleted from a valid random
   program; both parsers must agree on accept/reject and on the position
   of the first syntax error.

Usage::

    python parser_study/ply_lalr/verify.py
    python parser_study/ply_lalr/verify.py --random 500 --mutations 1000
"""

from __future__ import annotations

import argparse
import random
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

_ROOT = Path(__file__).resolve().parents[2]
for _path in (_ROOT, _ROOT / "tests"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from parser_study.grammar import load_spec_grammar  # noqa: E402
from parser_study.lr_tables import build_lr_table  # noqa: E402
from parser_study.ply_lalr import ply_parser  # noqa: E402
from parser_study.ply_lalr.ply_lexer import tokenize as ply_tokenize  # noqa
from pypp.lexer import Lexer  # noqa: E402
from pypp.parser import parse as rd_parse  # noqa: E402
from pypp.tokens import ONE_CHAR_TOKENS, TWO_CHAR_OPERATORS  # noqa: E402

_PUNCT = {**ONE_CHAR_TOKENS, **TWO_CHAR_OPERATORS}

#: Hand-picked syntax errors in places random programs rarely reach.
EDGE_CASES = {
    "array parameter": "FUNC INT f(INT a[]) { RETURN 0; }\nSTART STOP",
    "array parameter without name":
        "FUNC INT f(INT [5]) { RETURN 0; }\nSTART STOP",
    "VOID parameter": "FUNC INT f(VOID x) { RETURN 0; }\nSTART STOP",
    "empty statement": "START\n;\nSTOP",
    "missing START": "INT x;\nPRINT(x);\nSTOP",
    "code after STOP": "START\nSTOP\nPRINT(1);",
    "empty file": "",
    "CASE label not a literal": "START\nSWITCH (1) { CASE x: { } }\nSTOP",
    "negative CHAR label": "START\nSWITCH (1) { CASE -'a': { } }\nSTOP",
    "empty INPUT": "START\nINPUT();\nSTOP",
    "CONST without value": "START\nCONST INT X;\nSTOP",
    "FOR declaration without value":
        "START\nFOR (INT i; i < 3; i += 1) { }\nSTOP",
    "array size not a literal": "START\nINT a[n];\nSTOP",
    "NOT after ==": "START\nBOOL b = 1 == NOT TRUE;\nSTOP",
    "++ statement": "START\ni++;\nSTOP",
    "cast without parentheses": "START\nINT x = INT 3;\nSTOP",
    "DO-WHILE without ;": "START\nDO { } WHILE (TRUE)\nSTOP",
    "two DEFAULTs":
        "START\nSWITCH (1) { DEFAULT: { } DEFAULT: { } }\nSTOP",
    "ELSE without braces": "START\nIF (TRUE) { } ELSE PRINT(1);\nSTOP",
    "stray }": "START\n}\nSTOP",
}


@dataclass
class Check:
    name: str
    passed: bool
    detail: str
    failures: List[str] = field(default_factory=list)


@dataclass
class Report:
    checks: List[Check] = field(default_factory=list)

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)

    def format(self) -> str:
        lines = ["PLY LALR(1) verification report", "=" * 31]
        for n, check in enumerate(self.checks, 1):
            mark = "PASS" if check.passed else "FAIL"
            lines.append(f"{n}. [{mark}] {check.name}: {check.detail}")
            for failure in check.failures[:5]:
                lines.append(f"       - {failure}")
        verdict = "ALL CHECKS PASSED" if self.passed else "SOME CHECKS FAILED"
        lines.append("")
        lines.append(verdict)
        return "\n".join(lines)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _ply_symbol(symbol: str) -> str:
    """Spec grammar symbol -> PLY symbol name."""
    if symbol.startswith("<"):
        return symbol[1:-1].replace("-", "_")
    if symbol.startswith("'"):
        return _PUNCT[symbol[1:-1]].value
    return symbol


def spec_productions() -> Counter:
    grammar = load_spec_grammar("G1")
    return Counter((_ply_symbol(p.lhs), tuple(_ply_symbol(s) for s in p.rhs))
                   for p in grammar.productions)


def ply_productions(built) -> Counter:
    result = Counter()
    for prod in built.parser.productions[1:]:          # skip S' -> program
        lhs, rhs = prod.str.split(" -> ")
        symbols = () if rhs.strip() == "<empty>" else tuple(rhs.split())
        result[(lhs, symbols)] += 1
    return result


def first_rd_error(source: str) -> Optional[Tuple[int, int]]:
    errors = rd_parse(source).syntax_errors
    return (errors[0].line, errors[0].column) if errors else None


def first_ply_error(source: str, built) -> Optional[Tuple[int, int]]:
    result = ply_parser.parse(source, built)
    return result.error_positions[0] if result.error_positions else None


def same_tokens(source: str) -> bool:
    ply_tokens, errors = ply_tokenize(source)
    hand = Lexer(source).tokenize()[:-1]
    return not errors and [(t.type, t.value) for t in ply_tokens] == \
        [(t.type.value, t.value if t.value is not None else t.lexeme)
         for t in hand]


def delete_one_token(source: str, rng: random.Random) -> str:
    """Remove the text of one random token (keeps the rest unchanged)."""
    tokens = Lexer(source).tokenize()[:-1]
    tok = rng.choice(tokens)
    lines = source.split("\n")
    line = lines[tok.line - 1]
    start = tok.column - 1
    lines[tok.line - 1] = line[:start] + line[start + len(tok.lexeme):]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# The checks
# ---------------------------------------------------------------------------

def check_grammar(built) -> Check:
    spec, ply = spec_productions(), ply_productions(built)
    missing = spec - ply
    extra = ply - spec
    failures = [f"missing in PLY: {lhs} -> {' '.join(rhs) or 'ε'}"
                for (lhs, rhs) in missing] + \
               [f"not in G1: {lhs} -> {' '.join(rhs) or 'ε'}"
                for (lhs, rhs) in extra]
    return Check("PLY grammar is exactly G1", not failures,
                 f"{sum(spec.values())} productions in G1, "
                 f"{sum(ply.values())} in PLY", failures)


def check_conflicts(lalr, slr) -> Check:
    failures = [f"LALR: {c}" for c in lalr.conflicts] + \
               [f"SLR: {c}" for c in slr.conflicts]
    return Check("no conflicts", not failures,
                 f"LALR(1): {len(lalr.conflicts)}, "
                 f"SLR(1): {len(slr.conflicts)}", failures)


def check_states(lalr, slr) -> Check:
    g1 = load_spec_grammar("G1")
    own_lalr = len(build_lr_table(g1, "lalr").states)
    own_slr = len(build_lr_table(g1, "slr").states)
    ply_lalr, ply_slr = len(lalr.parser.action), len(slr.parser.action)
    ok = own_lalr == ply_lalr and own_slr == ply_slr
    return Check("same automaton size as lr_tables.py", ok,
                 f"LALR(1) {ply_lalr} vs {own_lalr} states, "
                 f"SLR(1) {ply_slr} vs {own_slr} states")


def check_lexer(sources: Dict[str, str]) -> Check:
    failures = [name for name, src in sources.items()
                if not same_tokens(src)]
    return Check("PLY lexer matches hand-written lexer", not failures,
                 f"{len(sources) - len(failures)}/{len(sources)} programs",
                 failures)


def check_valid(sources: Dict[str, str], built, title: str) -> Check:
    failures = []
    for name, source in sources.items():
        result = ply_parser.parse(source, built)
        if not result.ok:
            failures.append(f"{name}: rejected ({result.syntax_errors[:1]})")
        elif result.program != rd_parse(source).program:
            failures.append(f"{name}: different AST")
    return Check(title, not failures,
                 f"{len(sources) - len(failures)}/{len(sources)} accepted "
                 f"with an identical AST", failures)


def check_invalid(sources: Dict[str, str], built,
                  title: str = "syntax errors found at the same token"
                  ) -> Check:
    failures = []
    for name, source in sources.items():
        rd, ply = first_rd_error(source), first_ply_error(source, built)
        if ply is None:
            failures.append(f"{name}: accepted by PLY")
        elif rd != ply:
            failures.append(f"{name}: PLY error at {ply}, "
                            f"recursive descent at {rd}")
    return Check(title, not failures,
                 f"{len(sources) - len(failures)}/{len(sources)} invalid "
                 f"programs", failures)


def check_mutations(count: int, built, seed: int) -> Check:
    from test_optimizer import RandomProgram
    rng = random.Random(seed)
    generator = RandomProgram(random.Random(seed + 1))
    failures, rejected = [], 0
    for n in range(count):
        source = delete_one_token(generator.program(), rng)
        if Lexer(source).tokenize() and Lexer(source).has_errors:
            continue
        rd, ply = first_rd_error(source), first_ply_error(source, built)
        rejected += rd is not None
        if rd != ply:
            failures.append(f"mutation {n}: PLY {ply}, recursive descent {rd}"
                            f"\n{source}")
    return Check("mutated programs: same accept/reject and error position",
                 not failures,
                 f"{count - len(failures)}/{count} agree "
                 f"({rejected} invalid, {count - rejected} still valid)",
                 failures)


def verify(random_programs: int = 200, mutations: int = 500,
           seed: int = 4031,
           progress: Optional[Callable[[str], None]] = None) -> Report:
    from spec_examples import spec_invalid_programs, spec_valid_programs
    from test_optimizer import RandomProgram

    def step(text: str) -> None:
        if progress:
            progress(text)

    report = Report()
    step("building PLY parsers")
    lalr = ply_parser.build_parser("LALR")
    slr = ply_parser.build_parser("SLR")
    report.checks.append(check_grammar(lalr))
    report.checks.append(check_conflicts(lalr, slr))
    step("comparing automata")
    report.checks.append(check_states(lalr, slr))

    examples = {p.name: p.read_text(encoding="utf-8")
                for p in sorted((_ROOT / "examples").glob("*.pypp"))}
    valid = dict(spec_valid_programs())
    valid.update({k: v for k, v in spec_invalid_programs().items()
                  if k.startswith("M")})                 # syntactically OK
    valid.update(examples)
    invalid = {k: v for k, v in spec_invalid_programs().items()
               if k.startswith("S")}
    generator = RandomProgram(random.Random(seed))
    randoms = {f"random {n}": generator.program()
               for n in range(random_programs)}

    step("checking lexers")
    report.checks.append(check_lexer({**valid, **randoms}))
    step("checking valid programs")
    report.checks.append(check_valid(valid, lalr,
                                     "specification and example programs"))
    report.checks.append(check_invalid(
        invalid, lalr, "spec syntax-error examples: same error token"))
    report.checks.append(check_invalid(
        EDGE_CASES, lalr, "edge-case syntax errors: same error token"))
    step("checking random programs")
    report.checks.append(check_valid(randoms, lalr, "random programs"))
    step("checking mutated programs")
    report.checks.append(check_mutations(mutations, lalr, seed))
    return report


def main(argv: Optional[List[str]] = None) -> int:
    from parser_study._cli import setup
    setup()
    ap = argparse.ArgumentParser(description="Verify the PLY LALR(1) parser")
    ap.add_argument("--random", type=int, default=200,
                    help="number of random valid programs (default 200)")
    ap.add_argument("--mutations", type=int, default=500,
                    help="number of mutated programs (default 500)")
    ap.add_argument("--seed", type=int, default=4031)
    args = ap.parse_args(argv)
    report = verify(args.random, args.mutations, args.seed,
                    progress=lambda t: print(f"... {t}", file=sys.stderr))
    print(report.format())
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())

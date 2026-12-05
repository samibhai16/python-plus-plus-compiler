"""LL(1) predictive parsing: table construction and table-driven parsing.

Table construction (spec section 23.5): for every production ``A -> α``

1. for each terminal ``a`` in FIRST(α), put ``A -> α`` in ``M[A, a]``;
2. if ``ε`` is in FIRST(α), put ``A -> α`` in ``M[A, b]`` for each ``b`` in
   FOLLOW(A).

If a cell receives two different productions the grammar is not LL(1)
(a *conflict*).

The table-driven parser keeps a stack (starting with ``$ S``) and repeats:

* top is a terminal  -> it must equal the next input symbol: *match*;
* top is a non-terminal ``A`` -> look up ``M[A, a]`` and replace ``A`` by
  the right-hand side (pushed in reverse): *expand*;
* stack and input both at ``$`` -> *accept*.

Examples::

    python parser_study/ll1_table.py
    python parser_study/ll1_table.py --input "id + id * id"
    python parser_study/ll1_table.py --grammar g2 --file examples/hello.pypp --trace
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve()
                           .parent.parent))

from parser_study._cli import setup, table  # noqa: E402
from parser_study.grammar import (EPSILON, END, Grammar,  # noqa: E402
                                  Production, format_set, get_grammar)

Cell = Tuple[str, str]


@dataclass
class LL1Table:
    grammar: Grammar
    entries: Dict[Cell, Production] = field(default_factory=dict)
    conflicts: Dict[Cell, List[Production]] = field(default_factory=dict)

    @property
    def is_ll1(self) -> bool:
        return not self.conflicts


def build_ll1_table(grammar: Grammar) -> LL1Table:
    result = LL1Table(grammar)

    def put(cell: Cell, prod: Production) -> None:
        existing = result.entries.get(cell)
        if existing is None:
            result.entries[cell] = prod
        elif existing != prod:
            result.conflicts.setdefault(cell, [existing])
            if prod not in result.conflicts[cell]:
                result.conflicts[cell].append(prod)

    for prod in grammar.productions:
        first = grammar.first_of_sequence(prod.rhs)
        for a in first - {EPSILON}:
            put((prod.lhs, a), prod)
        if EPSILON in first:
            for b in grammar.follow[prod.lhs]:
                put((prod.lhs, b), prod)
    return result


@dataclass
class ParseStep:
    stack: List[str]
    remaining: List[str]
    action: str


@dataclass
class LL1Result:
    accepted: bool
    steps: List[ParseStep]
    error: Optional[str] = None
    error_position: int = -1


def ll1_parse(ll1: LL1Table, symbols: Sequence[str],
              record_steps: bool = True,
              max_steps: int = 200_000) -> LL1Result:
    """Run the table-driven LL(1) parser on a list of terminal symbols."""
    grammar = ll1.grammar
    tokens = list(symbols)
    if not tokens or tokens[-1] != END:
        tokens.append(END)
    stack = [END, grammar.start]
    pos = 0
    steps: List[ParseStep] = []

    def log(action: str) -> None:
        if record_steps:
            steps.append(ParseStep(list(stack), tokens[pos:], action))

    for _ in range(max_steps):
        top, lookahead = stack[-1], tokens[pos]
        if top == END and lookahead == END:
            log("accept")
            return LL1Result(True, steps)
        if not grammar.is_nonterminal(top):
            if top == lookahead:
                log(f"match {lookahead}")
                stack.pop()
                pos += 1
                continue
            log("error")
            return LL1Result(False, steps, f"expected {top}, found "
                             f"{lookahead}", pos)
        prod = ll1.entries.get((top, lookahead))
        if prod is None:
            log("error")
            expected = sorted(a for (nt, a) in ll1.entries if nt == top)
            return LL1Result(False, steps,
                             f"no entry M[{top}, {lookahead}]; expected one "
                             f"of {', '.join(expected)}", pos)
        log(f"{prod}")
        stack.pop()
        stack.extend(reversed(prod.rhs))
    return LL1Result(False, steps, "step limit reached", pos)


# ---------------------------------------------------------------------------
# Using real Python++ tokens with grammar G2
# ---------------------------------------------------------------------------

def tokens_to_terminals(source: str) -> Tuple[List[str], List[str]]:
    """Lex Python++ source; return (terminal symbols, lexical errors).

    Keywords, ``ID`` and literal classes keep their token names; operators
    and punctuators become quoted symbols such as ``';'`` - exactly how the
    terminals are written in grammar G2.
    """
    from pypp.lexer import Lexer
    from pypp.tokens import TokenCategory, TokenType

    lexer = Lexer(source)
    terminals = []
    for tok in lexer.tokenize():
        if tok.type is TokenType.EOF:
            terminals.append(END)
        elif tok.type.category in (TokenCategory.OPERATOR,
                                   TokenCategory.PUNCTUATOR):
            terminals.append(f"'{tok.lexeme}'")
        else:
            terminals.append(tok.type.value)
    return terminals, [str(e) for e in lexer.errors]


# ---------------------------------------------------------------------------
# Display
# ---------------------------------------------------------------------------

def format_table_grid(ll1: LL1Table) -> str:
    g = ll1.grammar
    terms = [t for t in g.terminals] + [END]
    rows = []
    for a in g.nonterminals:
        row = [a]
        for t in terms:
            if (a, t) in ll1.conflicts:
                row.append(" / ".join(" ".join(p.rhs) or EPSILON
                                      for p in ll1.conflicts[(a, t)]))
            else:
                p = ll1.entries.get((a, t))
                row.append(("→ " + (" ".join(p.rhs) or EPSILON)) if p else "")
        rows.append(row)
    return table(rows, ["M"] + terms)


def format_table_list(ll1: LL1Table) -> str:
    lines = []
    for a in ll1.grammar.nonterminals:
        cells = sorted((t, p) for (nt, t), p in ll1.entries.items() if nt == a)
        for t, p in cells:
            lines.append(f"M[{a}, {t}] = {p}")
    return "\n".join(lines)


def format_trace(result: LL1Result, limit: Optional[int] = None) -> str:
    steps = result.steps if limit is None else result.steps[:limit]
    rows = [(i + 1, " ".join(s.stack), " ".join(s.remaining), s.action)
            for i, s in enumerate(steps)]
    text = table(rows, ["STEP", "STACK", "INPUT", "ACTION"])
    if limit is not None and len(result.steps) > limit:
        text += f"\n... ({len(result.steps) - limit} more steps)"
    return text


def main(argv: Optional[List[str]] = None) -> int:
    setup()
    ap = argparse.ArgumentParser(description="LL(1) table and parser")
    ap.add_argument("--grammar", default="expr-ll",
                    help="expr-ll (default), g2, or another built-in grammar")
    ap.add_argument("--input", default=None,
                    help="space-separated terminals, e.g. \"id + id * id\"")
    ap.add_argument("--file", default=None,
                    help="a .pypp file to parse with grammar G2")
    ap.add_argument("--trace", action="store_true",
                    help="print every parsing step")
    ap.add_argument("--limit", type=int, default=None,
                    help="print at most this many trace steps")
    args = ap.parse_args(argv)

    if args.file:
        args.grammar = "g2"
    grammar = get_grammar(args.grammar)
    ll1 = build_ll1_table(grammar)
    small = len(grammar.terminals) <= 12

    print(grammar.describe())
    print()
    print("FIRST / FOLLOW")
    print(table([(a, format_set(grammar.first[a]), format_set(grammar.follow[a]))
                 for a in grammar.nonterminals],
                ["NON-TERMINAL", "FIRST", "FOLLOW"]))
    print()
    print("LL(1) PARSING TABLE")
    print(format_table_grid(ll1) if small else format_table_list(ll1))
    print()
    if ll1.is_ll1:
        print(f"Result: grammar {grammar.name} is LL(1) "
              f"({len(ll1.entries)} table entries, no conflicts).")
    else:
        print(f"Result: grammar {grammar.name} is NOT LL(1): "
              f"{len(ll1.conflicts)} conflicting cell(s):")
        for (a, t), prods in ll1.conflicts.items():
            print(f"  M[{a}, {t}]: " + " | ".join(str(p) for p in prods))

    symbols: Optional[List[str]] = None
    if args.file:
        from pathlib import Path
        symbols, lex_errors = tokens_to_terminals(
            Path(args.file).read_text(encoding="utf-8"))
        for err in lex_errors:
            print(err)
        if lex_errors:
            return 1
    elif args.input is not None:
        symbols = args.input.split()
    elif args.grammar == "expr-ll":
        symbols = "id + id * id".split()

    if symbols is None:
        return 0
    print()
    print(f"PARSING: {' '.join(symbols)}")
    result = ll1_parse(ll1, symbols)
    if args.trace or not args.file:
        print(format_trace(result, args.limit))
    print("ACCEPTED" if result.accepted else f"REJECTED: {result.error}")
    return 0 if result.accepted else 1


if __name__ == "__main__":
    sys.exit(main())

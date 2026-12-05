"""LR parsing: LR(0), SLR(1), CLR(1) and LALR(1) automata and tables.

Vocabulary (simple version):

* An **item** is a production with a dot showing how much of it has been
  seen: ``E -> E · + T``.  An LR(1) item also carries a **lookahead**
  terminal: ``[E -> E · + T, $]``.
* **closure(I)**: if the dot is before a non-terminal ``B``, add the items
  ``B -> · γ`` for every production of ``B`` (with lookaheads
  FIRST(β a) for LR(1) items).
* **goto(I, X)**: move the dot over ``X`` in every item that allows it,
  then take the closure.  The sets of items reachable from the start item
  are the **states** of the LR automaton.

The four methods differ only in *when to reduce* by ``A -> α ·``:

==========  =========================================================
LR(0)       on **every** terminal
SLR(1)      on terminals in FOLLOW(A)
CLR(1)      on the item's own lookahead (canonical LR(1) states)
LALR(1)     CLR(1) states with the same core merged, lookaheads united
==========  =========================================================

A table cell with two actions is a **conflict** (shift/reduce or
reduce/reduce).  The parse trace uses the usual stack-of-states algorithm;
if a cell has a conflict the trace prefers *shift*, as Yacc does.

Examples::

    python parser_study/lr_tables.py                         # expr grammar, all methods
    python parser_study/lr_tables.py --grammar assign --method slr
    python parser_study/lr_tables.py --grammar expr --method lalr --input "id + id * id"
    python parser_study/lr_tables.py --grammar g1 --summary  # Python++ grammar G1
    python parser_study/lr_tables.py --grammar g1 --method lalr --file examples/hello.pypp
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Optional, Sequence, Set, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve()
                           .parent.parent))

from parser_study._cli import setup, table  # noqa: E402
from parser_study.grammar import END, EPSILON, Grammar, get_grammar  # noqa: E402

METHODS = ("lr0", "slr", "clr", "lalr")
METHOD_NAMES = {"lr0": "LR(0)", "slr": "SLR(1)", "clr": "CLR(1)",
                "lalr": "LALR(1)"}

Item0 = Tuple[int, int]                 # (production index, dot position)
Item1 = Tuple[int, int, str]            # (production, dot, lookahead)
Action = Tuple[str, int]                # ("s", state) / ("r", prod) / ("acc", 0)


@dataclass
class Conflict:
    state: int
    terminal: str
    actions: List[Action]

    @property
    def kind(self) -> str:
        shifts = sum(a[0] == "s" for a in self.actions)
        return "shift/reduce" if shifts else "reduce/reduce"


@dataclass
class LRTable:
    method: str
    grammar: Grammar                    # augmented grammar (rule 0 = S' -> S)
    states: List[FrozenSet]             # item sets
    transitions: Dict[Tuple[int, str], int]
    action: Dict[Tuple[int, str], List[Action]] = field(default_factory=dict)
    goto: Dict[Tuple[int, str], int] = field(default_factory=dict)

    @property
    def conflicts(self) -> List[Conflict]:
        return [Conflict(s, t, acts) for (s, t), acts in self.action.items()
                if len(acts) > 1]

    @property
    def name(self) -> str:
        return METHOD_NAMES[self.method]


# ---------------------------------------------------------------------------
# LR(0) items
# ---------------------------------------------------------------------------

def _closure0(g: Grammar, items: Set[Item0]) -> FrozenSet[Item0]:
    result = set(items)
    work = list(items)
    while work:
        p, dot = work.pop()
        rhs = g.productions[p].rhs
        if dot < len(rhs) and g.is_nonterminal(rhs[dot]):
            for prod in g.by_lhs[rhs[dot]]:
                item = (prod.index, 0)
                if item not in result:
                    result.add(item)
                    work.append(item)
    return frozenset(result)


def _symbol_after_dot(g: Grammar, p: int, dot: int) -> Optional[str]:
    rhs = g.productions[p].rhs
    return rhs[dot] if dot < len(rhs) else None


def lr0_automaton(g: Grammar) -> Tuple[List[FrozenSet[Item0]],
                                       Dict[Tuple[int, str], int]]:
    """Canonical collection of LR(0) item sets (``g`` must be augmented)."""
    start = _closure0(g, {(0, 0)})
    states = [start]
    index = {start: 0}
    transitions: Dict[Tuple[int, str], int] = {}
    i = 0
    while i < len(states):
        moves: Dict[str, Set[Item0]] = {}
        for p, dot in sorted(states[i]):
            sym = _symbol_after_dot(g, p, dot)
            if sym is not None:
                moves.setdefault(sym, set()).add((p, dot + 1))
        for sym in sorted(moves, key=_symbol_order(g)):
            target = _closure0(g, moves[sym])
            if target not in index:
                index[target] = len(states)
                states.append(target)
            transitions[(i, sym)] = index[target]
        i += 1
    return states, transitions


def _symbol_order(g: Grammar):
    order = {s: n for n, s in enumerate(g.terminals + g.nonterminals)}
    return lambda s: order.get(s, len(order))


# ---------------------------------------------------------------------------
# LR(1) items
# ---------------------------------------------------------------------------

class _LR1Builder:
    def __init__(self, g: Grammar) -> None:
        self.g = g
        # FIRST of every production suffix, cached: (prod, pos) -> (set, nullable)
        self._suffix: Dict[Tuple[int, int], Tuple[FrozenSet[str], bool]] = {}
        for p in g.productions:
            for pos in range(len(p.rhs) + 1):
                first = g.first_of_sequence(p.rhs[pos:])
                self._suffix[(p.index, pos)] = (
                    frozenset(first - {EPSILON}), EPSILON in first)

    def closure(self, items: Set[Item1]) -> FrozenSet[Item1]:
        g = self.g
        result = set(items)
        work = list(items)
        while work:
            p, dot, la = work.pop()
            rhs = g.productions[p].rhs
            if dot >= len(rhs) or not g.is_nonterminal(rhs[dot]):
                continue
            first, nullable = self._suffix[(p, dot + 1)]
            lookaheads = set(first)
            if nullable:
                lookaheads.add(la)
            for prod in g.by_lhs[rhs[dot]]:
                for b in lookaheads:
                    item = (prod.index, 0, b)
                    if item not in result:
                        result.add(item)
                        work.append(item)
        return frozenset(result)

    def automaton(self) -> Tuple[List[FrozenSet[Item1]],
                                 Dict[Tuple[int, str], int]]:
        g = self.g
        start = self.closure({(0, 0, END)})
        states = [start]
        index = {start: 0}
        transitions: Dict[Tuple[int, str], int] = {}
        order = _symbol_order(g)
        i = 0
        while i < len(states):
            moves: Dict[str, Set[Item1]] = {}
            for p, dot, la in states[i]:
                sym = _symbol_after_dot(g, p, dot)
                if sym is not None:
                    moves.setdefault(sym, set()).add((p, dot + 1, la))
            for sym in sorted(moves, key=order):
                target = self.closure(moves[sym])
                if target not in index:
                    index[target] = len(states)
                    states.append(target)
                transitions[(i, sym)] = index[target]
            i += 1
        return states, transitions


def core(state: FrozenSet[Item1]) -> FrozenSet[Item0]:
    return frozenset((p, dot) for p, dot, _ in state)


def merge_lalr(states: List[FrozenSet[Item1]],
               transitions: Dict[Tuple[int, str], int]
               ) -> Tuple[List[FrozenSet[Item1]], Dict[Tuple[int, str], int]]:
    """Merge canonical LR(1) states that have the same core."""
    new_index: Dict[FrozenSet[Item0], int] = {}
    mapping: List[int] = []
    merged: List[Set[Item1]] = []
    for state in states:
        c = core(state)
        if c not in new_index:
            new_index[c] = len(merged)
            merged.append(set())
        mapping.append(new_index[c])
        merged[new_index[c]] |= state
    new_transitions = {(mapping[s], sym): mapping[t]
                       for (s, sym), t in transitions.items()}
    return [frozenset(m) for m in merged], new_transitions


# ---------------------------------------------------------------------------
# Table construction
# ---------------------------------------------------------------------------

def build_lr_table(grammar: Grammar, method: str) -> LRTable:
    """Build the ACTION/GOTO table for ``method`` in lr0/slr/clr/lalr."""
    if method not in METHODS:
        raise ValueError(f"method must be one of {METHODS}")
    g = grammar.augmented()

    if method in ("lr0", "slr"):
        states0, transitions = lr0_automaton(g)
        states: List[FrozenSet] = list(states0)
    else:
        builder = _LR1Builder(g)
        states1, transitions = builder.automaton()
        if method == "lalr":
            states1, transitions = merge_lalr(states1, transitions)
        states = list(states1)

    tbl = LRTable(method, g, states, transitions)

    def add(state: int, terminal: str, act: Action) -> None:
        acts = tbl.action.setdefault((state, terminal), [])
        if act not in acts:
            acts.append(act)

    for (s, sym), t in transitions.items():
        if g.is_nonterminal(sym):
            tbl.goto[(s, sym)] = t
        else:
            add(s, sym, ("s", t))

    terminals = g.terminals + [END]
    for s, state in enumerate(states):
        for item in state:
            p, dot = item[0], item[1]
            prod = g.productions[p]
            if dot != len(prod.rhs):
                continue
            if p == 0:                               # S' -> S ·
                add(s, END, ("acc", 0))
                continue
            if method == "lr0":
                targets = terminals
            elif method == "slr":
                targets = sorted(g.follow[prod.lhs])
            else:
                targets = [item[2]]
            for a in targets:
                add(s, a, ("r", p))
    return tbl


# ---------------------------------------------------------------------------
# Shift-reduce parsing
# ---------------------------------------------------------------------------

@dataclass
class LRStep:
    stack: str
    remaining: str
    action: str


@dataclass
class LRResult:
    accepted: bool
    steps: List[LRStep]
    reductions: List[str]
    error: Optional[str] = None


def lr_parse(tbl: LRTable, symbols: Sequence[str], record_steps: bool = True,
             max_steps: int = 500_000) -> LRResult:
    g = tbl.grammar
    tokens = list(symbols)
    if not tokens or tokens[-1] != END:
        tokens.append(END)
    states = [0]
    syms: List[str] = []
    pos = 0
    steps: List[LRStep] = []
    reductions: List[str] = []

    def stack_text() -> str:
        parts = ["0"]
        for sym, st in zip(syms, states[1:]):
            parts += [sym, str(st)]
        return " ".join(parts)

    for _ in range(max_steps):
        state, a = states[-1], tokens[pos]
        acts = tbl.action.get((state, a))
        if not acts:
            if record_steps:
                steps.append(LRStep(stack_text(), " ".join(tokens[pos:]),
                                    "error"))
            expected = sorted(t for (s, t) in tbl.action if s == state)
            return LRResult(False, steps, reductions,
                            f"unexpected {a} in state {state}; expected one "
                            f"of {', '.join(expected)}")
        act = next((x for x in acts if x[0] == "s"), acts[0])  # prefer shift
        note = " (conflict: shift preferred)" if len(acts) > 1 else ""
        if act[0] == "acc":
            if record_steps:
                steps.append(LRStep(stack_text(), " ".join(tokens[pos:]),
                                    "accept"))
            return LRResult(True, steps, reductions)
        if act[0] == "s":
            if record_steps:
                steps.append(LRStep(stack_text(), " ".join(tokens[pos:]),
                                    f"shift {act[1]}{note}"))
            syms.append(a)
            states.append(act[1])
            pos += 1
            continue
        prod = g.productions[act[1]]
        if record_steps:
            steps.append(LRStep(stack_text(), " ".join(tokens[pos:]),
                                f"reduce {prod}{note}"))
        reductions.append(str(prod))
        if prod.rhs:
            del syms[-len(prod.rhs):]
            del states[-len(prod.rhs):]
        target = tbl.goto.get((states[-1], prod.lhs))
        if target is None:
            return LRResult(False, steps, reductions,
                            f"no GOTO[{states[-1]}, {prod.lhs}]")
        syms.append(prod.lhs)
        states.append(target)
    return LRResult(False, steps, reductions, "step limit reached")


# ---------------------------------------------------------------------------
# Display
# ---------------------------------------------------------------------------

def format_item(g: Grammar, item) -> str:
    prod = g.productions[item[0]]
    rhs = list(prod.rhs)
    rhs.insert(item[1], "·")
    text = f"{prod.lhs} -> {' '.join(rhs)}"
    return text


def format_states(tbl: LRTable) -> str:
    g = tbl.grammar
    out = []
    for i, state in enumerate(tbl.states):
        out.append(f"I{i}:")
        if tbl.method in ("lr0", "slr"):
            for item in sorted(state):
                out.append(f"    {format_item(g, item)}")
        else:
            grouped: Dict[Tuple[int, int], List[str]] = {}
            for p, dot, la in state:
                grouped.setdefault((p, dot), []).append(la)
            for (p, dot), las in sorted(grouped.items()):
                out.append(f"    [{format_item(g, (p, dot))}, "
                           f"{'/'.join(sorted(las))}]")
        moves = [f"{sym}→I{t}" for (s, sym), t in tbl.transitions.items()
                 if s == i]
        if moves:
            out.append("    goto: " + ", ".join(moves))
    return "\n".join(out)


def _action_text(act: Action) -> str:
    if act[0] == "acc":
        return "acc"
    return f"{act[0]}{act[1]}"


def format_table(tbl: LRTable) -> str:
    g = tbl.grammar
    terms = g.terminals + [END]
    nts = [a for a in g.nonterminals if a != g.start]
    rows = []
    for s in range(len(tbl.states)):
        row = [str(s)]
        for t in terms:
            acts = tbl.action.get((s, t), [])
            row.append("/".join(_action_text(a) for a in acts))
        for a in nts:
            target = tbl.goto.get((s, a))
            row.append("" if target is None else str(target))
        rows.append(row)
    return table(rows, ["STATE"] + terms + nts)


def summary_row(grammar: Grammar, method: str) -> Tuple[str, int, int, int]:
    tbl = build_lr_table(grammar, method)
    conflicts = tbl.conflicts
    sr = sum(c.kind == "shift/reduce" for c in conflicts)
    return tbl.name, len(tbl.states), sr, len(conflicts) - sr


def main(argv: Optional[List[str]] = None) -> int:
    setup()
    ap = argparse.ArgumentParser(description="LR(0)/SLR/CLR/LALR tables")
    ap.add_argument("--grammar", default="expr",
                    help="expr (default), assign, lists, dangling-else, g1")
    ap.add_argument("--method", choices=METHODS, default=None,
                    help="show states, table and trace for one method")
    ap.add_argument("--input", default=None,
                    help="space-separated terminals to parse")
    ap.add_argument("--file", default=None,
                    help="a .pypp file to parse with grammar G1")
    ap.add_argument("--summary", action="store_true",
                    help="only compare state and conflict counts")
    ap.add_argument("--trace", action="store_true",
                    help="print the trace even for --file")
    args = ap.parse_args(argv)
    if args.file:
        args.grammar = "g1"
        args.method = args.method or "lalr"

    grammar = get_grammar(args.grammar)
    big = len(grammar.productions) > 20

    if args.method is None or args.summary:
        print(f"Grammar {grammar.name}: {len(grammar.productions)} "
              f"productions")
        rows = [summary_row(grammar, m) for m in METHODS]
        print(table(rows, ["METHOD", "STATES", "S/R CONFLICTS",
                           "R/R CONFLICTS"]))
        if args.summary or args.method is None and args.input is None:
            if args.method is None and not big and not args.summary:
                args.method = "slr"
            else:
                return 0
        if args.method is None:
            args.method = "slr"
        print()

    tbl = build_lr_table(grammar, args.method)
    print(f"{tbl.name} automaton for {grammar.name}: {len(tbl.states)} "
          f"states")
    if not big:
        print(format_states(tbl))
        print()
        print(f"{tbl.name} ACTION / GOTO TABLE")
        print(format_table(tbl))
    conflicts = tbl.conflicts
    print()
    if conflicts:
        print(f"{len(conflicts)} conflict(s):")
        for c in conflicts[:20]:
            acts = ", ".join(
                "accept" if a[0] == "acc" else
                f"shift {a[1]}" if a[0] == "s" else
                f"reduce {tbl.grammar.productions[a[1]]}" for a in c.actions)
            print(f"  state {c.state}, on {c.terminal}: {c.kind} ({acts})")
    else:
        print(f"No conflicts: grammar {grammar.name} is {tbl.name}.")

    symbols: Optional[List[str]] = None
    if args.file:
        from pathlib import Path
        from parser_study.ll1_table import tokens_to_terminals
        symbols, errors = tokens_to_terminals(
            Path(args.file).read_text(encoding="utf-8"))
        if errors:
            print("\n".join(errors))
            return 1
    elif args.input is not None:
        symbols = args.input.split()
    elif grammar.name == "expr":
        symbols = "id + id * id".split()
    elif grammar.name == "assign":
        symbols = "* id = id".split()
    if symbols is None:
        return 0

    print()
    print(f"SHIFT-REDUCE PARSE ({tbl.name}): {' '.join(symbols)}")
    result = lr_parse(tbl, symbols)
    if args.trace or not args.file:
        rows = [(i + 1, s.stack, s.remaining, s.action)
                for i, s in enumerate(result.steps)]
        print(table(rows, ["STEP", "STACK", "INPUT", "ACTION"]))
    print("ACCEPTED" if result.accepted else f"REJECTED: {result.error}")
    return 0 if result.accepted else 1


if __name__ == "__main__":
    sys.exit(main())

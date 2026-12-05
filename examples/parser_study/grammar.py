"""Context-free grammars, FIRST and FOLLOW sets.

A :class:`Grammar` is a list of productions ``A -> X1 X2 ... Xn``.  Any
symbol that appears on a left-hand side is a non-terminal; every other
symbol is a terminal.  ``ε`` (or ``eps``) written alone means an empty
right-hand side.  ``$`` is the end-of-input marker.

Grammars can be written in a small text format::

    E  -> E + T | T
    T  -> T * F | F
    F  -> ( E ) | id

or loaded directly from the Python++ specification with
:func:`load_spec_grammar` (``"G1"`` = section 21, ``"G2"`` = section 22.3),
so these tools always work on the documented grammar.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, FrozenSet, Iterable, List, Optional, Sequence, Set, \
    Tuple

EPSILON = "ε"
END = "$"

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SPEC_PATH = PROJECT_ROOT / "docs" / "Python++_Language_Specification.md"


@dataclass(frozen=True)
class Production:
    """One production ``lhs -> rhs``; ``index`` is its number."""

    index: int
    lhs: str
    rhs: Tuple[str, ...]

    def __str__(self) -> str:
        return f"{self.lhs} -> {' '.join(self.rhs) if self.rhs else EPSILON}"


class Grammar:
    """A context-free grammar with FIRST/FOLLOW computation."""

    def __init__(self, rules: Iterable[Tuple[str, Sequence[str]]],
                 start: Optional[str] = None, name: str = "grammar") -> None:
        self.name = name
        self.productions: List[Production] = [
            Production(i, lhs, tuple(rhs)) for i, (lhs, rhs) in
            enumerate(rules)]
        if not self.productions:
            raise ValueError("a grammar needs at least one production")
        self.start = start or self.productions[0].lhs

        self.nonterminals: List[str] = []
        for p in self.productions:
            if p.lhs not in self.nonterminals:
                self.nonterminals.append(p.lhs)
        nt = set(self.nonterminals)
        self.terminals: List[str] = []
        for p in self.productions:
            for sym in p.rhs:
                if sym not in nt and sym not in self.terminals:
                    self.terminals.append(sym)

        self.by_lhs: Dict[str, List[Production]] = {a: [] for a in
                                                    self.nonterminals}
        for p in self.productions:
            self.by_lhs[p.lhs].append(p)

        self._first: Optional[Dict[str, Set[str]]] = None
        self._follow: Optional[Dict[str, Set[str]]] = None

    # ----- construction helpers ------------------------------------------

    @classmethod
    def from_text(cls, text: str, name: str = "grammar") -> "Grammar":
        """Parse ``A -> x y | z`` lines (``::=`` is accepted too).

        A line starting with ``|`` continues the previous rule.  Text after
        ``#`` is a comment.
        """
        rules: List[Tuple[str, List[str]]] = []
        current: Optional[str] = None
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if not line:
                continue
            match = re.match(r"^(\S+)\s*(?:->|::=|→)\s*(.*)$", line)
            if match:
                current, rest = match.group(1), match.group(2)
            elif line.startswith("|") and current is not None:
                rest = line[1:]
            else:
                raise ValueError(f"cannot read grammar line: {raw!r}")
            rules.extend((current, alt) for alt in _split_alternatives(rest))
        return cls(rules, name=name)

    def is_nonterminal(self, symbol: str) -> bool:
        return symbol in self.by_lhs

    def augmented(self) -> "Grammar":
        """Return the grammar with a new start rule ``S' -> S`` (number 0)."""
        new_start = self.start + "'"
        while new_start in self.by_lhs:
            new_start += "'"
        rules = [(new_start, (self.start,))]
        rules += [(p.lhs, p.rhs) for p in self.productions]
        return Grammar(rules, start=new_start, name=self.name)

    # ----- FIRST ------------------------------------------------------------

    @property
    def first(self) -> Dict[str, Set[str]]:
        """FIRST set of every non-terminal (may contain ``ε``)."""
        if self._first is None:
            self._first = self._compute_first()
        return self._first

    def _compute_first(self) -> Dict[str, Set[str]]:
        first: Dict[str, Set[str]] = {a: set() for a in self.nonterminals}
        changed = True
        while changed:                      # repeat until nothing changes
            changed = False
            for p in self.productions:
                before = len(first[p.lhs])
                first[p.lhs] |= self._first_of(p.rhs, first)
                if len(first[p.lhs]) != before:
                    changed = True
        return first

    def _first_of(self, symbols: Sequence[str],
                  first: Dict[str, Set[str]]) -> Set[str]:
        result: Set[str] = set()
        for sym in symbols:
            if sym not in first:            # terminal
                result.add(sym)
                return result
            result |= first[sym] - {EPSILON}
            if EPSILON not in first[sym]:
                return result
        result.add(EPSILON)                 # every symbol can vanish
        return result

    def first_of_sequence(self, symbols: Sequence[str]) -> Set[str]:
        """FIRST of a string of grammar symbols (``ε`` if it can vanish)."""
        return self._first_of(symbols, self.first)

    # ----- FOLLOW ---------------------------------------------------------

    @property
    def follow(self) -> Dict[str, Set[str]]:
        """FOLLOW set of every non-terminal."""
        if self._follow is None:
            self._follow = self._compute_follow()
        return self._follow

    def _compute_follow(self) -> Dict[str, Set[str]]:
        follow: Dict[str, Set[str]] = {a: set() for a in self.nonterminals}
        follow[self.start].add(END)                          # rule 1
        changed = True
        while changed:
            changed = False
            for p in self.productions:
                for i, sym in enumerate(p.rhs):
                    if sym not in follow:
                        continue
                    rest = self.first_of_sequence(p.rhs[i + 1:])
                    new = rest - {EPSILON}                   # rule 2
                    if EPSILON in rest:
                        new |= follow[p.lhs]                 # rule 3
                    if not new <= follow[sym]:
                        follow[sym] |= new
                        changed = True
        return follow

    # ----- display ----------------------------------------------------------

    def describe(self) -> str:
        lines = [f"Grammar {self.name}: {len(self.productions)} productions, "
                 f"{len(self.nonterminals)} non-terminals, "
                 f"{len(self.terminals)} terminals"]
        lines += [f"  ({p.index}) {p}" for p in self.productions]
        return "\n".join(lines)


def _split_alternatives(rest: str) -> List[List[str]]:
    alternatives: List[List[str]] = [[]]
    for tok in rest.split():
        if tok == "|":
            alternatives.append([])
        elif tok not in (EPSILON, "eps"):
            alternatives[-1].append(tok)
    return alternatives


def format_set(symbols: Iterable[str]) -> str:
    """``{ a, b, c }`` with a stable, readable order."""
    def key(s: str) -> Tuple[int, str]:
        return (0 if s == EPSILON else 2 if s == END else 1, s)
    return "{ " + ", ".join(sorted(symbols, key=key)) + " }"


# ---------------------------------------------------------------------------
# Built-in textbook grammars
# ---------------------------------------------------------------------------

BUILTIN_GRAMMARS: Dict[str, str] = {
    # Left-recursive expression grammar (for LR methods).
    "expr": """
        E -> E + T | T
        T -> T * F | F
        F -> ( E ) | id
    """,
    # The same language after left-recursion elimination (for LL(1)).
    "expr-ll": """
        E  -> T E'
        E' -> + T E' | ε
        T  -> F T'
        T' -> * F T' | ε
        F  -> ( E ) | id
    """,
    # Classic grammar that is LALR(1) but NOT SLR(1).
    "assign": """
        S -> L = R | R
        L -> * R | id
        R -> L
    """,
    # Classic grammar that IS LR(0).
    "lists": """
        S -> ( L ) | x
        L -> S | L , S
    """,
    # Ambiguous dangling-else grammar (conflict in every method).
    "dangling-else": """
        S -> IF S | IF S ELSE S | other
    """,
}


def builtin_grammar(name: str) -> Grammar:
    if name not in BUILTIN_GRAMMARS:
        raise KeyError(f"unknown grammar {name!r}; choose from "
                       f"{', '.join(BUILTIN_GRAMMARS)}")
    return Grammar.from_text(BUILTIN_GRAMMARS[name], name=name)


# ---------------------------------------------------------------------------
# Loading G1 / G2 from the specification
# ---------------------------------------------------------------------------

_RULE = re.compile(r"^(<[\w-]+>)\s*::=\s*(.*)$")


def _rules_from_block(block: str) -> List[Tuple[str, List[str]]]:
    rules: List[Tuple[str, List[str]]] = []
    current: Optional[str] = None
    for raw in block.splitlines():
        line = re.sub(r"^\d+\s+", "", raw.strip())   # drop G1 rule numbers
        if not line or line.startswith("--"):
            continue
        match = _RULE.match(line)
        if match:
            current, rest = match.group(1), match.group(2)
        elif line.startswith("|") and current is not None:
            rest = line[1:]
        else:
            raise ValueError(f"unexpected grammar line in spec: {raw!r}")
        rules.extend((current, alt) for alt in _split_alternatives(rest))
    return rules


def _first_code_block(text: str, heading: str) -> str:
    start = text.index(heading)
    open_fence = text.index("```", start)
    body = text.index("\n", open_fence) + 1
    return text[body:text.index("```", body)]


def load_spec_grammar(which: str, spec_path: Path = SPEC_PATH) -> Grammar:
    """Load grammar ``"G1"`` (natural, LR form) or ``"G2"`` (LL(1) form)."""
    text = spec_path.read_text(encoding="utf-8")
    which = which.upper()
    if which == "G1":
        headings = [f"### 21.{n} Grammar G1" for n in range(2, 9)]
        rules: List[Tuple[str, List[str]]] = []
        for heading in headings:
            rules += _rules_from_block(_first_code_block(text, heading))
        return Grammar(rules, start="<program>", name="G1")
    if which == "G2":
        block = _first_code_block(text, "### 22.3 Grammar G2")
        return Grammar(_rules_from_block(block), start="<program>",
                       name="G2")
    raise KeyError("which must be 'G1' or 'G2'")


def get_grammar(name: str) -> Grammar:
    """Built-in grammar by name, or ``g1`` / ``g2`` from the spec."""
    if name.lower() in ("g1", "g2"):
        return load_spec_grammar(name)
    return builtin_grammar(name)


ALL_GRAMMAR_NAMES: FrozenSet[str] = frozenset(BUILTIN_GRAMMARS) | {"g1", "g2"}

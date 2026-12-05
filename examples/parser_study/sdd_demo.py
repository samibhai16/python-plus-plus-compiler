"""Syntax-directed definitions (SDD) and translation (SDT) - Phase 4 demo.

Three small, self-contained demonstrations of the attribute grammars in
specification section 28.3.  The main compiler (``pypp/semantic.py``) uses
the same ideas on the full language; these examples make each step
visible.

1. **S-attributed SDD, evaluated bottom-up.**  Only *synthesized*
   attributes (``val``, ``type``) - each node's attributes are computed
   from its children.  They are evaluated during an SLR(1) shift-reduce
   parse: every *reduce* runs the rule of that production (a postfix SDT,
   the action sits at the end of the production).

2. **L-attributed SDD, evaluated top-down (declarations).**  The type
   written at the start of ``FLOAT a, b, c`` is an *inherited* attribute
   ``L.in`` passed down to every name (classic ``D -> T L`` example).

3. **L-attributed SDD for left associativity.**  The LL grammar
   ``E -> T E'`` is right-recursive, but the inherited attribute ``E'.inh``
   carries "the tree so far", so ``a - b - c`` still becomes
   ``((a - b) - c)`` - exactly how ``pypp/parser.py`` builds its AST.

Usage::

    python parser_study/sdd_demo.py
    python parser_study/sdd_demo.py --expr "(2 + 3) * 4.5 - 7 / 2"
    python parser_study/sdd_demo.py --decl "INT x, y, z"
    python parser_study/sdd_demo.py --tail "a - b - c - d"
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

if __package__ in (None, ""):
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve()
                           .parent.parent))

from parser_study._cli import setup  # noqa: E402
from parser_study.grammar import END, Grammar  # noqa: E402
from parser_study.lr_tables import build_lr_table  # noqa: E402

# ---------------------------------------------------------------------------
# Annotated parse tree
# ---------------------------------------------------------------------------


@dataclass
class TreeNode:
    symbol: str
    attrs: Dict[str, Any] = field(default_factory=dict)
    children: List["TreeNode"] = field(default_factory=list)

    def label(self) -> str:
        if not self.attrs:
            return self.symbol
        shown = ", ".join(f"{k}={v!r}" if isinstance(v, str) else f"{k}={v}"
                          for k, v in self.attrs.items())
        return f"{self.symbol} [{shown}]"


def format_tree(node: TreeNode, prefix: str = "", last: bool = True,
                root: bool = True) -> str:
    lines = [node.label() if root else
             f"{prefix}{'└─ ' if last else '├─ '}{node.label()}"]
    child_prefix = "" if root else prefix + ("   " if last else "│  ")
    for i, child in enumerate(node.children):
        lines.append(format_tree(child, child_prefix,
                                 i == len(node.children) - 1, False))
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 1. S-attributed definition, bottom-up evaluation
# ---------------------------------------------------------------------------

EXPR_GRAMMAR = Grammar.from_text("""
    E -> E + T | E - T | T
    T -> T * F | T / F | F
    F -> ( E ) | num
""", name="S-attributed expression grammar")

#: The semantic rules, printed for the report.
S_RULES = {
    "E -> E + T": "E.type = numeric(E1.type, T.type); E.val = E1.val + T.val",
    "E -> E - T": "E.type = numeric(E1.type, T.type); E.val = E1.val - T.val",
    "E -> T": "E.type = T.type; E.val = T.val",
    "T -> T * F": "T.type = numeric(T1.type, F.type); T.val = T1.val * F.val",
    "T -> T / F": "T.type = numeric(T1.type, F.type); T.val = T1.val / F.val",
    "T -> F": "T.type = F.type; T.val = F.val",
    "F -> ( E )": "F.type = E.type; F.val = E.val",
    "F -> num": "F.type = num.type; F.val = num.lexval",
}


def _lex_numbers(text: str) -> List[Tuple[str, Any]]:
    """Split ``2 + 3.5 * (4)`` into (terminal, value) pairs."""
    tokens, i = [], 0
    while i < len(text):
        ch = text[i]
        if ch.isspace():
            i += 1
        elif ch.isdigit():
            j = i
            while j < len(text) and (text[j].isdigit() or text[j] == "."):
                j += 1
            lexeme = text[i:j]
            tokens.append(("num", float(lexeme) if "." in lexeme
                           else int(lexeme)))
            i = j
        elif ch in "+-*/()":
            tokens.append((ch, ch))
            i += 1
        else:
            raise ValueError(f"unexpected character {ch!r} in expression")
    return tokens


def _apply_rule(prod: str, kids: List[TreeNode]) -> Dict[str, Any]:
    from pypp.semantic import fold_binary
    if prod == "F -> num":
        value = kids[0].attrs["lexval"]
        return {"type": "FLOAT" if isinstance(value, float) else "INT",
                "val": value}
    if prod == "F -> ( E )":
        return dict(kids[1].attrs)
    if len(kids) == 1:
        return dict(kids[0].attrs)
    left, op, right = kids[0].attrs, kids[1].symbol, kids[2].attrs
    result_type = "INT" if left["type"] == right["type"] == "INT" \
        else "FLOAT"
    value = fold_binary(op, left["val"], right["val"])
    if value is None:
        raise ZeroDivisionError("division by zero in the expression")
    if result_type == "FLOAT":
        value = float(value)
    return {"type": result_type, "val": value}


def s_attributed_eval(text: str) -> Tuple[TreeNode, List[str]]:
    """Parse ``text`` with SLR(1) and evaluate the S-attributed SDD."""
    table = build_lr_table(EXPR_GRAMMAR, "slr")
    g = table.grammar
    tokens = _lex_numbers(text) + [(END, None)]
    states, nodes, pos, trace = [0], [], 0, []
    while True:
        terminal, value = tokens[pos]
        actions = table.action.get((states[-1], terminal))
        if not actions:
            raise SyntaxError(f"unexpected {terminal!r} in expression")
        kind, arg = actions[0]
        if kind == "acc":
            return nodes[-1], trace
        if kind == "s":
            leaf = TreeNode(terminal, {"lexval": value}
                            if terminal == "num" else {})
            nodes.append(leaf)
            states.append(arg)
            trace.append(f"shift {terminal}"
                         + (f" (lexval = {value})" if terminal == "num"
                            else ""))
            pos += 1
            continue
        prod = g.productions[arg]
        n = len(prod.rhs)
        kids = nodes[-n:]
        del nodes[-n:]
        del states[-n:]
        node = TreeNode(prod.lhs, _apply_rule(str(prod), kids), kids)
        nodes.append(node)
        states.append(table.goto[(states[-1], prod.lhs)])
        trace.append(f"reduce {str(prod):<12}  {S_RULES[str(prod)]}  =>  "
                     f"{prod.lhs}.type = {node.attrs['type']}, "
                     f"{prod.lhs}.val = {node.attrs['val']}")


# ---------------------------------------------------------------------------
# 2. L-attributed definition: inherited type in declarations
# ---------------------------------------------------------------------------

L_DECL_RULES = """\
D  -> T L ;          L.in = T.type
T  -> INT | FLOAT | CHAR | STRING | BOOL     T.type = keyword
L  -> id L'          addtype(id.name, L.in); L'.in = L.in
L' -> , id L'1       addtype(id.name, L'.in); L'1.in = L'.in
L' -> ε              (nothing)"""


class _TokenStream:
    def __init__(self, text: str) -> None:
        from pypp.lexer import Lexer
        lexer = Lexer(text)
        self.tokens = lexer.tokenize()
        if lexer.errors:
            raise SyntaxError(str(lexer.errors[0]))
        self.pos = 0

    @property
    def current(self):
        return self.tokens[self.pos]

    def take(self, *types: str):
        tok = self.current
        if tok.type.value not in types:
            raise SyntaxError(f"expected {' or '.join(types)}, found "
                              f"{tok.lexeme or 'end of input'!r}")
        self.pos += 1
        return tok


def l_attributed_declaration(text: str) -> Tuple[TreeNode, List[str],
                                                 Dict[str, str]]:
    """Recursive descent with the inherited attribute ``in``."""
    ts = _TokenStream(text)
    trace: List[str] = []
    symbols: Dict[str, str] = {}

    def parse_T() -> TreeNode:
        tok = ts.take("INT", "FLOAT", "CHAR", "STRING", "BOOL")
        trace.append(f"T.type = {tok.lexeme}            (synthesized)")
        return TreeNode("T", {"type": tok.lexeme}, [TreeNode(tok.lexeme)])

    def add_type(name: str, typ: str) -> None:
        symbols[name] = typ
        trace.append(f"addtype({name}, {typ})")

    def parse_L(inherited: str) -> TreeNode:
        trace.append(f"L.in = {inherited}              (inherited)")
        tok = ts.take("ID")
        add_type(tok.lexeme, inherited)
        tail = parse_L_tail(inherited)
        return TreeNode("L", {"in": inherited},
                        [TreeNode(f"id {tok.lexeme}"), tail])

    def parse_L_tail(inherited: str) -> TreeNode:
        trace.append(f"L'.in = {inherited}             (inherited)")
        if ts.current.type.value != "COMMA":
            return TreeNode("L'", {"in": inherited}, [TreeNode("ε")])
        ts.take("COMMA")
        tok = ts.take("ID")
        add_type(tok.lexeme, inherited)
        rest = parse_L_tail(inherited)
        return TreeNode("L'", {"in": inherited},
                        [TreeNode(","), TreeNode(f"id {tok.lexeme}"), rest])

    t_node = parse_T()
    l_node = parse_L(t_node.attrs["type"])
    if ts.current.type.value == "SEMI":
        ts.take("SEMI")
    ts.take("EOF")
    return TreeNode("D", {}, [t_node, l_node]), trace, symbols


# ---------------------------------------------------------------------------
# 3. L-attributed definition: left associativity from a right-recursive
#    LL grammar
# ---------------------------------------------------------------------------

L_TAIL_RULES = """\
E  -> T E'           E'.inh = T.node;  E.node = E'.syn
E' -> op T E'1       E'1.inh = new BinOp(op, E'.inh, T.node);  E'.syn = E'1.syn
E' -> ε              E'.syn = E'.inh
T  -> id             T.node = new Leaf(id)"""


def l_attributed_tail(text: str) -> Tuple[str, List[str]]:
    """Build a left-associative tree for ``a - b + c`` (ops + and -)."""
    ts = _TokenStream(text)
    trace: List[str] = []

    def parse_T() -> str:
        tok = ts.take("ID")
        trace.append(f"T.node = {tok.lexeme}")
        return tok.lexeme

    def parse_E_tail(inherited: str) -> str:
        trace.append(f"E'.inh = {inherited}")
        if ts.current.type.value not in ("PLUS", "MINUS"):
            trace.append(f"E' -> ε : E'.syn = E'.inh = {inherited}")
            return inherited
        op = ts.take("PLUS", "MINUS").lexeme
        right = parse_T()
        combined = f"({inherited} {op} {right})"
        return parse_E_tail(combined)

    first = parse_T()
    result = parse_E_tail(first)
    ts.take("EOF")
    trace.append(f"E.node = {result}")
    return result, trace


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None) -> int:
    setup()
    ap = argparse.ArgumentParser(description="SDD / SDT demonstrations")
    ap.add_argument("--expr", default="(2 + 3) * 4 - 7 / 2.0",
                    help="arithmetic expression for the S-attributed demo")
    ap.add_argument("--decl", default="FLOAT a, b, c",
                    help="declaration for the L-attributed demo")
    ap.add_argument("--tail", default="a - b - c",
                    help="expression for the left-associativity demo")
    args = ap.parse_args(argv)

    print("1) S-ATTRIBUTED SDD (synthesized attributes, bottom-up, "
          "evaluated at each SLR reduction)")
    print("   Rules:")
    for prod, rule in S_RULES.items():
        print(f"     {prod:<12} {rule}")
    tree, trace = s_attributed_eval(args.expr)
    print(f"\n   Input: {args.expr}")
    for i, step in enumerate(trace, 1):
        print(f"   {i:>2}. {step}")
    print("\n   Annotated parse tree:")
    print("   " + format_tree(tree).replace("\n", "\n   "))
    print(f"\n   Result: {tree.attrs['val']} ({tree.attrs['type']})")

    print("\n2) L-ATTRIBUTED SDD (inherited type in a declaration, "
          "top-down)")
    print("   " + L_DECL_RULES.replace("\n", "\n   "))
    tree, trace, symbols = l_attributed_declaration(args.decl)
    print(f"\n   Input: {args.decl}")
    for i, step in enumerate(trace, 1):
        print(f"   {i:>2}. {step}")
    print("\n   Annotated parse tree:")
    print("   " + format_tree(tree).replace("\n", "\n   "))
    print(f"\n   Symbol table: {symbols}")

    print("\n3) L-ATTRIBUTED SDD (left associativity in the LL grammar)")
    print("   " + L_TAIL_RULES.replace("\n", "\n   "))
    result, trace = l_attributed_tail(args.tail)
    print(f"\n   Input: {args.tail}")
    for i, step in enumerate(trace, 1):
        print(f"   {i:>2}. {step}")
    print(f"\n   Result tree: {result}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

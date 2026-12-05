"""Print FIRST and FOLLOW sets and check the LL(1) conditions.

By default this reads grammar G2 directly from the specification, so it
re-checks section 23 ("FIRST and FOLLOW Sets and LL(1) Verification").

Examples::

    python parser_study/first_follow.py              # grammar G2
    python parser_study/first_follow.py --grammar g1 # G1 (left-recursive)
    python parser_study/first_follow.py --grammar expr-ll
"""

from __future__ import annotations

import argparse
import sys
from typing import List, Optional

if __package__ in (None, ""):
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve()
                           .parent.parent))

from parser_study._cli import setup, table  # noqa: E402
from parser_study.grammar import format_set, get_grammar  # noqa: E402
from parser_study.ll1_table import build_ll1_table  # noqa: E402


def main(argv: Optional[List[str]] = None) -> int:
    setup()
    ap = argparse.ArgumentParser(description="FIRST/FOLLOW sets")
    ap.add_argument("--grammar", default="g2",
                    help="g2 (default), g1, expr, expr-ll, assign, ...")
    args = ap.parse_args(argv)

    grammar = get_grammar(args.grammar)
    print(grammar.describe())
    print()
    print(table([(a, format_set(grammar.first[a]),
                  format_set(grammar.follow[a]))
                 for a in grammar.nonterminals],
                ["NON-TERMINAL", "FIRST", "FOLLOW"]))
    print()
    ll1 = build_ll1_table(grammar)
    if ll1.is_ll1:
        print(f"LL(1) check: grammar {grammar.name} satisfies the LL(1) "
              f"conditions (no conflicts).")
        return 0
    print(f"LL(1) check: grammar {grammar.name} is NOT LL(1) - "
          f"{len(ll1.conflicts)} conflicting table cell(s), for example:")
    for (a, t), prods in list(ll1.conflicts.items())[:10]:
        print(f"  M[{a}, {t}]: " + " | ".join(str(p) for p in prods))
    if grammar.name == "G1":
        print("(Expected: G1 is left-recursive and not left-factored; it is "
              "meant for LR parsers. Use G2 for LL(1).)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

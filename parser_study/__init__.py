"""Parsing-technique demonstrations for the Python++ project (Phase 3).

These tools are for studying and demonstrating parsing methods.  The main
compiler (``pypp``) does not use them; it uses the hand-written
recursive-descent parser in ``pypp/parser.py``.

* ``grammar.py``      - grammar representation, FIRST/FOLLOW, loads G1/G2
                        directly from the specification
* ``first_follow.py`` - prints FIRST/FOLLOW sets and the LL(1) check
* ``ll1_table.py``    - LL(1) predictive parsing table + parse traces
* ``lr_tables.py``    - LR(0), SLR(1), CLR(1), LALR(1) automata and tables
                        + shift-reduce parse traces
* ``ply_lalr/``       - PLY (Python Lex-Yacc) LALR(1) parser for grammar G1;
                        ``ply_lalr/verify.py`` cross-checks it against the
                        specification and the hand-written front end
* ``sdd_demo.py``     - Phase 4: S-attributed and L-attributed definitions
                        (annotated parse trees, evaluation order)
"""

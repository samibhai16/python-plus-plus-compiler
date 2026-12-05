"""Python++ compiler package (CS 4031 - Compiler Construction).

Implemented so far:
    Phase 2 - Lexical analysis  (``pypp.tokens``, ``pypp.lexer``)
    Phase 3 - Syntax analysis   (``pypp.parser``, ``pypp.ast_nodes``,
                                 ``pypp.ast_printer``)
    Phase 4 - Semantic analysis (``pypp.symbol_table``, ``pypp.semantic``)
    Phase 5 - Intermediate code (``pypp.tac``, ``pypp.tac_generator``;
                                 ``pypp.tac_interpreter`` runs the TAC)
    Phase 6 - Optimization      (``pypp.flowgraph``: basic blocks, flow
                                 graph, DAG; ``pypp.optimizer``)
    Phase 7 - Target code       (``pypp.codegen``: register-machine code;
                                 ``pypp.vm``: the machine simulator)

Language reference: ``docs/Python++_Language_Specification.md`` (v1.1).
"""

from .lexer import Lexer, LexicalError, LexicalWarning, tokenize
from .tokens import KEYWORDS, Token, TokenCategory, TokenType

__version__ = "1.0.0"
SPEC_VERSION = "1.1"

__all__ = [
    "KEYWORDS",
    "Lexer",
    "LexicalError",
    "LexicalWarning",
    "SPEC_VERSION",
    "Token",
    "TokenCategory",
    "TokenType",
    "tokenize",
]

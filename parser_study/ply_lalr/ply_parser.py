"""LALR(1) parser for Python++ grammar G1, generated with PLY ``yacc``.

Each ``p_...`` function below holds productions of grammar **G1**
(specification section 21) in its docstring - PLY reads these docstrings,
builds the LALR(1) automaton (or SLR(1) with ``method="SLR"``) and reports
every shift/reduce or reduce/reduce conflict.  The action code of each
function builds the **same AST classes** (``pypp.ast_nodes``) as the main
recursive-descent parser, so the two parsers can be compared tree by tree.

Empty (``ε``) alternatives are written as an empty right-hand side
(a ``|`` with nothing after it), exactly as in G1.  This matters: the
common PLY habit of a shared ``empty :`` rule merges the FOLLOW sets of
every place where ``ε`` is used, and that alone produces 13 shift/reduce
conflicts under SLR(1) (LALR(1) is unaffected).  See
``tests/test_parser_study.py`` for the demonstration.  G1 is already split
into one non-terminal per precedence level, so no PLY ``precedence`` table
is needed.

Usage::

    python parser_study/ply_lalr/ply_parser.py examples/08_functions.pypp
    python parser_study/ply_lalr/ply_parser.py examples/hello.pypp --method SLR
    python parser_study/ply_lalr/ply_parser.py examples/hello.pypp --debug
        (--debug writes all LALR states to parser_study/ply_lalr/parser.out)
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Optional

import ply.yacc as yacc

_HERE = Path(__file__).resolve().parent
_ROOT = _HERE.parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from parser_study.ply_lalr import ply_lexer  # noqa: E402
from parser_study.ply_lalr.ply_lexer import tokens  # noqa: E402,F401
from pypp import ast_nodes as ast  # noqa: E402

start = "program"


# ---------------------------------------------------------------------------
# Programs and declarations (G1 rules 1-14)
# ---------------------------------------------------------------------------

def p_program(p):
    "program : global_list START stmt_list STOP"
    p[0] = ast.Program(p[1], p[3], line=1, column=1)


def p_global_list(p):
    """global_list : global_list global_decl
                   |"""
    p[0] = p[1] + [p[2]] if len(p) == 3 else []


def p_global_decl(p):
    """global_decl : func_decl
                   | var_decl"""
    p[0] = p[1]


def p_var_decl(p):
    "var_decl : type declarator_list SEMI"
    p[0] = ast.Declaration(p[1], p[2], line=p.lineno(3))


def p_var_decl_const(p):
    "var_decl : CONST type ID ASSIGN expr SEMI"
    p[0] = ast.Declaration(p[2], [ast.Declarator(p[3], p[5])], is_const=True,
                           line=p.lineno(1))


def p_declarator_list(p):
    """declarator_list : declarator_list COMMA declarator
                       | declarator"""
    p[0] = p[1] + [p[3]] if len(p) == 4 else [p[1]]


def p_declarator(p):
    """declarator : ID
                  | ID ASSIGN expr
                  | ID LBRACKET INT_LIT RBRACKET
                  | ID LBRACKET INT_LIT RBRACKET ASSIGN LBRACE expr_list RBRACE"""
    node = ast.Declarator(p[1], line=p.lineno(1))
    if len(p) == 4:
        node.init = p[3]
    elif len(p) >= 5:
        node.array_size = p[3]
        if len(p) == 9:
            node.array_init = p[7]
    p[0] = node


def p_type(p):
    """type : INT
            | FLOAT
            | CHAR
            | STRING
            | BOOL"""
    p[0] = p[1]


# ---------------------------------------------------------------------------
# Functions (G1 rules 15-24)
# ---------------------------------------------------------------------------

def p_func_decl(p):
    """func_decl : FUNC ret_type ID LPAREN param_list RPAREN block
                 | FUNC ret_type ID LPAREN RPAREN block"""
    params = p[5] if len(p) == 8 else []
    p[0] = ast.FuncDecl(p[2], p[3], params, p[len(p) - 1], line=p.lineno(1))


def p_ret_type(p):
    """ret_type : type
                | VOID"""
    p[0] = p[1]


def p_param_list(p):
    """param_list : param_list COMMA param
                  | param"""
    p[0] = p[1] + [p[3]] if len(p) == 4 else [p[1]]


def p_param(p):
    "param : type ID"
    p[0] = ast.Param(p[1], p[2], line=p.lineno(2))


def p_func_call(p):
    """func_call : ID LPAREN expr_list RPAREN
                 | ID LPAREN RPAREN"""
    p[0] = ast.Call(p[1], p[3] if len(p) == 5 else [], line=p.lineno(1))


def p_expr_list(p):
    """expr_list : expr_list COMMA expr
                 | expr"""
    p[0] = p[1] + [p[3]] if len(p) == 4 else [p[1]]


# ---------------------------------------------------------------------------
# Statements (G1 rules 25-50)
# ---------------------------------------------------------------------------

def p_stmt_list(p):
    """stmt_list : stmt_list stmt
                 |"""
    p[0] = p[1] + [p[2]] if len(p) == 3 else []


def p_stmt(p):
    """stmt : var_decl
            | assign_stmt
            | call_stmt
            | if_stmt
            | switch_stmt
            | for_stmt
            | while_stmt
            | do_while_stmt
            | input_stmt
            | print_stmt
            | return_stmt
            | break_stmt
            | continue_stmt
            | block"""
    p[0] = p[1]


def p_block(p):
    "block : LBRACE stmt_list RBRACE"
    p[0] = ast.Block(p[2], line=p.lineno(1))


def p_assign_stmt(p):
    "assign_stmt : simple_assign SEMI"
    p[0] = p[1]


def p_lvalue(p):
    """lvalue : ID
              | ID LBRACKET expr RBRACKET"""
    if len(p) == 2:
        p[0] = ast.Identifier(p[1], line=p.lineno(1))
    else:
        p[0] = ast.Index(p[1], p[3], line=p.lineno(1))


def p_assign_op(p):
    """assign_op : ASSIGN
                 | PLUS_ASSIGN
                 | MINUS_ASSIGN
                 | STAR_ASSIGN
                 | SLASH_ASSIGN
                 | PERCENT_ASSIGN"""
    p[0] = p[1]


def p_call_stmt(p):
    "call_stmt : func_call SEMI"
    p[0] = ast.CallStmt(p[1], line=p[1].line)


def p_return_stmt(p):
    """return_stmt : RETURN expr SEMI
                   | RETURN SEMI"""
    p[0] = ast.Return(p[2] if len(p) == 4 else None, line=p.lineno(1))


def p_break_stmt(p):
    "break_stmt : BREAK SEMI"
    p[0] = ast.Break(line=p.lineno(1))


def p_continue_stmt(p):
    "continue_stmt : CONTINUE SEMI"
    p[0] = ast.Continue(line=p.lineno(1))


# ---------------------------------------------------------------------------
# Conditionals and SWITCH (G1 rules 51-60)
# ---------------------------------------------------------------------------

def p_if_stmt(p):
    """if_stmt : IF LPAREN expr RPAREN block
               | IF LPAREN expr RPAREN block ELSE block
               | IF LPAREN expr RPAREN block ELSE if_stmt"""
    p[0] = ast.If(p[3], p[5], p[7] if len(p) == 8 else None,
                  line=p.lineno(1))


def p_switch_stmt(p):
    "switch_stmt : SWITCH LPAREN expr RPAREN LBRACE case_list default_part RBRACE"
    p[0] = ast.Switch(p[3], p[6], p[7], line=p.lineno(1))


def p_case_list(p):
    """case_list : case_list case_clause
                 |"""
    p[0] = p[1] + [p[2]] if len(p) == 3 else []


def p_case_clause(p):
    "case_clause : CASE case_label COLON block"
    p[0] = ast.Case(p[2], p[4], line=p.lineno(1))


def p_case_label(p):
    """case_label : INT_LIT
                  | MINUS INT_LIT
                  | CHAR_LIT"""
    if len(p) == 3:
        p[0] = ast.Literal(-p[2], "INT", line=p.lineno(1))
    elif isinstance(p[1], int):
        p[0] = ast.Literal(p[1], "INT", line=p.lineno(1))
    else:
        p[0] = ast.Literal(p[1], "CHAR", line=p.lineno(1))


def p_default_part(p):
    """default_part : DEFAULT COLON block
                    |"""
    p[0] = p[3] if len(p) == 4 else None


# ---------------------------------------------------------------------------
# Loops (G1 rules 61-71)
# ---------------------------------------------------------------------------

def p_for_stmt(p):
    "for_stmt : FOR LPAREN for_init SEMI for_cond SEMI for_update RPAREN block"
    p[0] = ast.For(p[3], p[5], p[7], p[9], line=p.lineno(1))


def p_for_init_decl(p):
    "for_init : type ID ASSIGN expr"
    p[0] = ast.Declaration(p[1], [ast.Declarator(p[2], p[4])],
                           line=p.lineno(2))


def p_for_init_other(p):
    """for_init : simple_assign
                |"""
    p[0] = p[1] if len(p) == 2 else None


def p_for_cond(p):
    """for_cond : expr
                |"""
    p[0] = p[1] if len(p) == 2 else None


def p_for_update(p):
    """for_update : simple_assign
                  |"""
    p[0] = p[1] if len(p) == 2 else None


def p_simple_assign(p):
    "simple_assign : lvalue assign_op expr"
    p[0] = ast.Assign(p[1], p[2], p[3], line=p[1].line)


def p_while_stmt(p):
    "while_stmt : WHILE LPAREN expr RPAREN block"
    p[0] = ast.While(p[3], p[5], line=p.lineno(1))


def p_do_while_stmt(p):
    "do_while_stmt : DO block WHILE LPAREN expr RPAREN SEMI"
    p[0] = ast.DoWhile(p[2], p[5], line=p.lineno(1))


# ---------------------------------------------------------------------------
# Input / output (G1 rules 72-76)
# ---------------------------------------------------------------------------

def p_input_stmt(p):
    "input_stmt : INPUT LPAREN lvalue_list RPAREN SEMI"
    p[0] = ast.Input(p[3], line=p.lineno(1))


def p_lvalue_list(p):
    """lvalue_list : lvalue_list COMMA lvalue
                   | lvalue"""
    p[0] = p[1] + [p[3]] if len(p) == 4 else [p[1]]


def p_print_stmt(p):
    """print_stmt : PRINT LPAREN expr_list RPAREN SEMI
                  | PRINT LPAREN RPAREN SEMI"""
    p[0] = ast.Print(p[3] if len(p) == 6 else [], line=p.lineno(1))


# ---------------------------------------------------------------------------
# Expressions (G1 rules 77-104)
# ---------------------------------------------------------------------------

def _binary(p):
    p[0] = ast.BinaryOp(p[2], p[1], p[3], line=p.lineno(2))


def p_expr(p):
    """expr : expr OR and_expr
            | and_expr"""
    if len(p) == 4:
        _binary(p)
    else:
        p[0] = p[1]


def p_and_expr(p):
    """and_expr : and_expr AND not_expr
                | not_expr"""
    if len(p) == 4:
        _binary(p)
    else:
        p[0] = p[1]


def p_not_expr(p):
    """not_expr : NOT not_expr
                | eq_expr"""
    if len(p) == 3:
        p[0] = ast.UnaryOp("NOT", p[2], line=p.lineno(1))
    else:
        p[0] = p[1]


def p_eq_expr(p):
    """eq_expr : rel_expr eq_op rel_expr
               | rel_expr"""
    if len(p) == 4:
        _binary(p)
    else:
        p[0] = p[1]


def p_rel_expr(p):
    """rel_expr : add_expr rel_op add_expr
                | add_expr"""
    if len(p) == 4:
        _binary(p)
    else:
        p[0] = p[1]


def p_add_expr(p):
    """add_expr : add_expr add_op mul_expr
                | mul_expr"""
    if len(p) == 4:
        _binary(p)
    else:
        p[0] = p[1]


def p_mul_expr(p):
    """mul_expr : mul_expr mul_op unary_expr
                | unary_expr"""
    if len(p) == 4:
        _binary(p)
    else:
        p[0] = p[1]


def p_unary_expr(p):
    """unary_expr : MINUS unary_expr
                  | PLUS unary_expr
                  | primary"""
    if len(p) == 3:
        p[0] = ast.UnaryOp(p[1], p[2], line=p.lineno(1))
    else:
        p[0] = p[1]


def p_primary_literal(p):
    """primary : INT_LIT
               | FLOAT_LIT
               | CHAR_LIT
               | STRING_LIT
               | TRUE
               | FALSE"""
    kind = p.slice[1].type
    type_name = {"INT_LIT": "INT", "FLOAT_LIT": "FLOAT", "CHAR_LIT": "CHAR",
                 "STRING_LIT": "STRING"}.get(kind, "BOOL")
    p[0] = ast.Literal(p[1], type_name, line=p.lineno(1))


def p_primary_id(p):
    """primary : ID
               | ID LBRACKET expr RBRACKET"""
    if len(p) == 2:
        p[0] = ast.Identifier(p[1], line=p.lineno(1))
    else:
        p[0] = ast.Index(p[1], p[3], line=p.lineno(1))


def p_primary_call(p):
    "primary : func_call"
    p[0] = p[1]


def p_primary_paren(p):
    "primary : LPAREN expr RPAREN"
    p[0] = p[2]


def p_primary_cast(p):
    "primary : cast_type LPAREN expr RPAREN"
    p[0] = ast.Cast(p[1], p[3], line=p.lineno(2))


def p_cast_type(p):
    """cast_type : INT
                 | FLOAT
                 | CHAR"""
    p[0] = p[1]


def p_operators(p):
    """eq_op : EQ
             | NE
       rel_op : LT
              | LE
              | GT
              | GE
       add_op : PLUS
              | MINUS
       mul_op : STAR
              | SLASH
              | PERCENT"""
    p[0] = p[1]


def p_error(tok):
    """Record where the LALR(1) parser detected the (first) error."""
    source = _STATE.source
    if tok is None:
        newline = chr(10)
        line = source.count(newline) + 1
        column = len(source) - (source.rfind(newline) + 1) + 1
        what = "end of file"
    else:
        line = tok.lineno
        column = ply_lexer.column_of(source, tok.lexpos)
        what = f"{tok.type} {tok.value!r}"
    _STATE.positions.append((line, column))
    _STATE.errors.append(f"[Syntax Error] line {line}, col {column}: "
                         f"unexpected {what}")


# ---------------------------------------------------------------------------
# Building and running the parser
# ---------------------------------------------------------------------------

class _State:
    errors: List[str] = []
    positions: List[tuple] = []
    source: str = ""


_STATE = _State()


class _ConflictLog:
    """Collects PLY's warnings so conflicts can be counted and reported."""

    def __init__(self) -> None:
        self.messages: List[str] = []

    def warning(self, msg, *args, **kwargs):
        self.messages.append(msg % args if args else msg)

    error = warning
    info = debug = critical = warning

    @property
    def conflicts(self) -> List[str]:
        return [m for m in self.messages if "conflict" in m]


@dataclass
class BuiltParser:
    method: str
    parser: object
    log: _ConflictLog                    # PLY's summary warnings
    details: List[str] = field(default_factory=list)  # per-state conflicts

    @property
    def conflicts(self) -> List[str]:
        """Summary lines such as '2 shift/reduce conflicts' (empty = none)."""
        return self.log.conflicts


@dataclass
class PlyResult:
    program: Optional[ast.Program]
    lexical_errors: List[str] = field(default_factory=list)
    syntax_errors: List[str] = field(default_factory=list)
    #: (line, column) of each syntax error, in the order found
    error_positions: List[tuple] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.lexical_errors and not self.syntax_errors


def build_parser(method: str = "LALR", debug: bool = False) -> BuiltParser:
    """Generate the parser tables with PLY (``method`` is LALR or SLR).

    PLY only counts and reports conflicts when its ``debug`` option is on,
    so debug mode is always enabled.  The detailed automaton goes to an
    in-memory log, or to ``parser.out`` when ``debug=True``.
    """
    log = _ConflictLog()
    if debug:
        handle = open(_HERE / "parser.out", "w", encoding="utf-8")
        debuglog = yacc.PlyLogger(handle)
    else:
        handle = None
        debuglog = _ConflictLog()
    try:
        parser = yacc.yacc(module=sys.modules[__name__], method=method,
                           write_tables=False, debug=True,
                           debuglog=debuglog, errorlog=log)
    finally:
        if handle is not None:
            handle.close()
    details = (debuglog.conflicts if isinstance(debuglog, _ConflictLog)
               else [])
    return BuiltParser(method, parser, log, details)


def parse(source: str, built: Optional[BuiltParser] = None) -> PlyResult:
    """Lex and parse ``source`` with the PLY lexer and parser."""
    built = built or build_parser()
    lexer = ply_lexer.build_lexer()
    _STATE.errors, _STATE.positions, _STATE.source = [], [], source
    program = built.parser.parse(source, lexer=lexer)
    return PlyResult(program, list(lexer.errors), list(_STATE.errors),
                     list(_STATE.positions))


def main(argv: Optional[List[str]] = None) -> int:
    from parser_study._cli import setup
    from pypp.ast_printer import format_ast

    setup()
    ap = argparse.ArgumentParser(description="PLY LALR(1) parser for G1")
    ap.add_argument("source", help=".pypp file")
    ap.add_argument("--method", choices=["LALR", "SLR"], default="LALR")
    ap.add_argument("--debug", action="store_true",
                    help="write the automaton to parser_study/ply_lalr/"
                         "parser.out")
    ap.add_argument("--ast", action="store_true", help="print the AST")
    args = ap.parse_args(argv)

    built = build_parser(args.method, args.debug)
    print(f"PLY {args.method} parser for grammar G1 built: "
          f"{len(built.conflicts)} conflict(s)")
    for c in built.conflicts:
        print("  " + c)
    if args.debug:
        print(f"Automaton written to {_HERE / 'parser.out'}")

    source = Path(args.source).read_text(encoding="utf-8")
    result = parse(source, built)
    for msg in result.lexical_errors + result.syntax_errors:
        print(msg)
    if args.ast and result.program is not None:
        print(format_ast(result.program))
    print("ACCEPTED" if result.ok else "REJECTED")
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())

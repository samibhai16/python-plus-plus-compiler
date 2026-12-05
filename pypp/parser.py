"""Hand-written recursive-descent parser for Python++ (Phase 3).

The parser follows the LL(1) grammar **G2** of the language specification
v1.1 (section 22.3).  The idea of recursive descent is simple:

* every non-terminal of the grammar becomes one method
  (``<if-stmt>`` -> ``_if_stmt``, ``<add-expr>`` -> ``_add_expr`` ...);
* a method looks at the **current token** (one token of lookahead) and,
  using the FIRST and FOLLOW sets of section 23, decides which alternative
  of the rule to follow;
* terminals are matched with ``_expect``; non-terminals are handled by
  calling the matching method.

G2 removed left recursion by turning ``E ::= E + T | T`` into
``E ::= T E'`` and ``E' ::= + T E' | e``.  In code the tail rule ``E'`` is a
``while`` loop, and each loop iteration wraps the tree built so far as the
*left* child, so the AST is left-associative exactly as the specification
requires (``10 - 4 - 3`` -> ``(10 - 4) - 3``).

Error handling - panic mode (spec 20.4)
---------------------------------------
On a syntax error the parser records a message, then skips tokens until a
*synchronising token*: ``;`` (consumed), ``}``, ``STOP``, or the start of a
statement (``IF``, ``WHILE``, ``FOR``, ``DO``, ``SWITCH``, ``PRINT``,
``INPUT``, ``RETURN``, ``BREAK``, ``CONTINUE``, ``CONST`` or a type
keyword).  A ``{ ... }`` block met while skipping is skipped as a whole, so
one error does not cause a cascade of follow-on errors.  Parsing then
continues, so several syntax errors are reported in one run.  After 25
errors the parser stops with "too many errors".
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, List, NoReturn, Optional, Set, Union

from . import ast_nodes as ast
from .lexer import Lexer, LexicalError, LexicalWarning
from .tokens import Token, TokenCategory, TokenType

T = TokenType

DEFAULT_MAX_ERRORS = 25

#: TY in the specification: the five data-type keywords.
TYPE_TOKENS = frozenset({T.INT, T.FLOAT, T.CHAR, T.STRING, T.BOOL})

#: Type keywords that can also be used as casts: INT(x), FLOAT(x), CHAR(x).
CAST_TOKENS = frozenset({T.INT, T.FLOAT, T.CHAR})

ASSIGN_OPS = frozenset({T.ASSIGN, T.PLUS_ASSIGN, T.MINUS_ASSIGN,
                        T.STAR_ASSIGN, T.SLASH_ASSIGN, T.PERCENT_ASSIGN})
EQUALITY_OPS = frozenset({T.EQ, T.NE})
RELATIONAL_OPS = frozenset({T.LT, T.LE, T.GT, T.GE})
ADD_OPS = frozenset({T.PLUS, T.MINUS})
MUL_OPS = frozenset({T.STAR, T.SLASH, T.PERCENT})

#: FS in the specification: tokens that can begin a statement.
STATEMENT_FIRST = frozenset({
    T.CONST, *TYPE_TOKENS, T.ID, T.IF, T.SWITCH, T.FOR, T.WHILE, T.DO,
    T.INPUT, T.PRINT, T.RETURN, T.BREAK, T.CONTINUE, T.LBRACE,
})

#: Statement keywords where panic-mode recovery may restart (spec 20.4).
SYNC_STATEMENT_START = frozenset({
    T.CONST, *TYPE_TOKENS, T.IF, T.SWITCH, T.FOR, T.WHILE, T.DO,
    T.INPUT, T.PRINT, T.RETURN, T.BREAK, T.CONTINUE,
})

#: Tokens that can begin a global declaration (before START).
GLOBAL_FIRST = frozenset({T.FUNC, T.CONST, *TYPE_TOKENS})


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SyntaxErrorInfo:
    """A syntax error in the format of spec section 20.2."""

    message: str
    line: int
    column: int

    def __str__(self) -> str:
        return (f"[Syntax Error] line {self.line}, col {self.column}: "
                f"{self.message}")


class _PanicMode(Exception):
    """Raised after an error is recorded; caught where recovery happens."""


class _TooManyErrors(Exception):
    """Raised to stop parsing completely once the error limit is hit."""


def describe(token: Token) -> str:
    """Describe a token for an error message (``found ...``)."""
    if token.type is T.EOF:
        return "end of file"
    if token.type is T.ID:
        return f"identifier '{token.lexeme}'"
    if token.type.category is TokenCategory.LITERAL:
        return f"literal {token.lexeme}"
    return f"'{token.lexeme}'"


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

class Parser:
    """Builds an AST from a token list (normally produced by the Lexer).

    Usage::

        parser = Parser(tokens)
        program = parser.parse_program()
        for error in parser.errors:
            print(error)
    """

    def __init__(self, tokens: List[Token],
                 max_errors: int = DEFAULT_MAX_ERRORS) -> None:
        if not tokens or tokens[-1].type is not T.EOF:
            line = tokens[-1].line if tokens else 1
            tokens = list(tokens) + [Token(T.EOF, "", line, 1)]
        self.tokens = tokens
        self.max_errors = max_errors
        self.errors: List[SyntaxErrorInfo] = []
        self._pos = 0
        self._last_error_pos = -1

    # ===== token helpers ==================================================

    def _peek(self, offset: int = 0) -> Token:
        index = min(self._pos + offset, len(self.tokens) - 1)
        return self.tokens[index]

    @property
    def _current(self) -> Token:
        return self._peek()

    def _check(self, *types: TokenType) -> bool:
        return self._current.type in types

    def _check_set(self, types: Union[Set[TokenType],
                                      frozenset]) -> bool:
        return self._current.type in types

    def _advance(self) -> Token:
        token = self._current
        if token.type is not T.EOF:
            self._pos += 1
        return token

    def _match(self, *types: TokenType) -> Optional[Token]:
        if self._check(*types):
            return self._advance()
        return None

    def _expect(self, token_type: TokenType, what: str) -> Token:
        """Consume a token of ``token_type`` or report ``expected <what>``."""
        if self._check(token_type):
            return self._advance()
        self._fail(f"expected {what}, found {describe(self._current)}")

    # ===== error handling ==================================================

    def _record(self, message: str, token: Optional[Token] = None) -> None:
        """Store an error message (only one error per token position)."""
        token = token or self._current
        if self._pos == self._last_error_pos:
            return
        self._last_error_pos = self._pos
        self.errors.append(SyntaxErrorInfo(message, token.line, token.column))
        if len(self.errors) >= self.max_errors:
            self.errors.append(SyntaxErrorInfo(
                f"too many errors ({self.max_errors}); parsing stopped",
                token.line, token.column))
            raise _TooManyErrors

    def _fail(self, message: str, token: Optional[Token] = None) -> NoReturn:
        """Record an error and enter panic mode."""
        self._record(message, token)
        raise _PanicMode

    def _skip_balanced_block(self) -> None:
        """Skip a ``{ ... }`` group including nested braces."""
        depth = 0
        while not self._check(T.EOF):
            token = self._advance()
            if token.type is T.LBRACE:
                depth += 1
            elif token.type is T.RBRACE:
                depth -= 1
                if depth == 0:
                    return

    def _skip_to_closing_paren(self) -> None:
        """Skip to the ``)`` that closes an already-opened ``(``.

        Stops early (without consuming) at ``{``, ``;``-free statement
        boundaries such as ``}`` or ``STOP`` so a following block can still
        be parsed.
        """
        depth = 0
        while not self._check(T.EOF, T.LBRACE, T.RBRACE, T.STOP):
            token = self._advance()
            if token.type is T.LPAREN:
                depth += 1
            elif token.type is T.RPAREN:
                if depth == 0:
                    return
                depth -= 1

    def _synchronize(self, start_pos: int) -> None:
        """Panic-mode recovery inside statement lists."""
        if self._pos == start_pos and not self._check(T.EOF):
            # Always make progress, otherwise the same error repeats forever.
            if self._current.type is T.LBRACE:
                self._skip_balanced_block()
                return
            if self._advance().type is T.SEMI:
                return
        while not self._check(T.EOF):
            if self._check(T.SEMI):
                self._advance()
                return
            if self._check(T.RBRACE, T.STOP, T.START) or \
                    self._check_set(SYNC_STATEMENT_START):
                return
            if self._check(T.LBRACE):
                self._skip_balanced_block()
                continue
            self._advance()

    def _synchronize_global(self, start_pos: int) -> None:
        """Panic-mode recovery before START (skip to the next declaration)."""
        if self._pos == start_pos and not self._check(T.EOF):
            if self._current.type is T.LBRACE:
                self._skip_balanced_block()
            elif self._advance().type is T.SEMI:
                return
        while not self._check(T.EOF):
            if self._check(T.SEMI):
                self._advance()
                return
            if self._check_set(GLOBAL_FIRST) or self._check(T.START, T.STOP):
                return
            if self._check(T.LBRACE):
                self._skip_balanced_block()
                continue
            self._advance()

    # ===== public entry points ============================================

    def parse_program(self) -> ast.Program:
        """``<program> ::= <global-list> START <stmt-list> STOP``"""
        first = self._current
        program = ast.Program([], [], line=first.line, column=first.column)
        try:
            self._global_part(program.declarations)
            self._main_part(program.main)
        except _TooManyErrors:
            pass
        return program

    def parse_expression(self) -> Optional[ast.Expr]:
        """Parse a single expression followed by end of input (for tests)."""
        try:
            expr = self._expr()
            if not self._check(T.EOF):
                self._fail(f"unexpected {describe(self._current)} after "
                           f"the expression")
            return expr
        except (_PanicMode, _TooManyErrors):
            return None

    # ===== program structure ===============================================

    def _global_part(self, declarations: List) -> None:
        """``<global-list> ::= <global-decl> <global-list> | e``"""
        while True:
            while self._check_set(GLOBAL_FIRST):
                start = self._pos
                try:
                    if self._check(T.FUNC):
                        declarations.append(self._func_decl())
                    else:
                        declarations.append(self._var_decl())
                except _PanicMode:
                    self._synchronize_global(start)
            # FOLLOW(<global-list>) = {START}.  A statement or STOP here
            # most likely means START was forgotten: let _main_part say so.
            if self._check(T.START, T.STOP, T.EOF) or \
                    self._check_set(STATEMENT_FIRST):
                return
            start = self._pos
            self._record(f"expected a function, a global variable "
                         f"declaration or START, found "
                         f"{describe(self._current)}")
            self._synchronize_global(start)

    def _main_part(self, main: List) -> None:
        """``START <stmt-list> STOP`` followed by end of file."""
        if not self._match(T.START):
            if self._check(T.EOF):
                self._record("expected START (the main program is missing), "
                             "found end of file")
                return
            self._record(f"expected START before the main program, found "
                         f"{describe(self._current)}")
        main.extend(self._stmt_list({T.STOP}))
        if not self._match(T.STOP):
            self._record(f"expected STOP at the end of the program, found "
                         f"{describe(self._current)}")
            return
        if not self._check(T.EOF):
            self._record(f"unexpected {describe(self._current)} after STOP "
                         f"(nothing may follow STOP)")

    # ===== declarations ====================================================

    def _type(self, what: str = "a type (INT, FLOAT, CHAR, STRING or "
                                "BOOL)") -> Token:
        """``<type> ::= INT | FLOAT | CHAR | STRING | BOOL``"""
        if self._check_set(TYPE_TOKENS):
            return self._advance()
        self._fail(f"expected {what}, found {describe(self._current)}")

    def _var_decl(self) -> ast.Declaration:
        """``<var-decl> ::= CONST <type> ID '=' <expr> ';'
                          | <type> <declarator> <more-declarators> ';'``"""
        start = self._current
        if self._match(T.CONST):
            type_tok = self._type()
            name = self._expect(T.ID, "a constant name after the type")
            if not self._check(T.ASSIGN):
                self._fail(f"a CONST declaration needs an initial value: "
                           f"expected '=' after '{name.lexeme}', found "
                           f"{describe(self._current)}")
            self._advance()
            init = self._expr()
            self._expect(T.SEMI, "';' after the constant declaration")
            declarator = ast.Declarator(name.lexeme, init, line=name.line,
                                        column=name.column)
            return ast.Declaration(type_tok.lexeme, [declarator],
                                   is_const=True, line=start.line,
                                   column=start.column)

        type_tok = self._type()
        declarators = [self._declarator()]
        while self._match(T.COMMA):              # <more-declarators>
            declarators.append(self._declarator())
        self._expect(T.SEMI, "';' or ',' after declaration")
        return ast.Declaration(type_tok.lexeme, declarators,
                               line=start.line, column=start.column)

    def _declarator(self) -> ast.Declarator:
        """``<declarator> ::= ID <decl-tail>``
        ``<decl-tail> ::= '=' <expr> | '[' INT_LIT ']' <array-init-opt> | e``
        """
        name = self._expect(T.ID, "a variable name")
        node = ast.Declarator(name.lexeme, line=name.line, column=name.column)
        if self._match(T.ASSIGN):
            node.init = self._expr()
        elif self._match(T.LBRACKET):
            if not self._check(T.INT_LIT):
                self._fail(f"array size must be an integer literal such as "
                           f"[5], found {describe(self._current)}")
            node.array_size = self._advance().value
            self._expect(T.RBRACKET, "']' after the array size")
            if self._match(T.ASSIGN):            # <array-init-opt>
                self._expect(T.LBRACE, "'{' to start the array initialiser "
                                       "list")
                node.array_init = self._expr_list()
                self._expect(T.RBRACE, "'}' or ',' in the array initialiser "
                                       "list")
        return node

    def _func_decl(self) -> ast.FuncDecl:
        """``FUNC <ret-type> ID '(' <param-list-opt> ')' <block>``"""
        func = self._expect(T.FUNC, "FUNC")
        if self._check(T.VOID):                  # <ret-type>
            ret = self._advance()
        else:
            ret = self._type("a return type (INT, FLOAT, CHAR, STRING, BOOL "
                             "or VOID)")
        name = self._expect(T.ID, "a function name")
        self._expect(T.LPAREN, f"'(' after function name '{name.lexeme}'")
        params: List[ast.Param] = []
        if not self._check(T.RPAREN):            # <param-list-opt>
            params.append(self._param())
            while self._match(T.COMMA):
                params.append(self._param())
        self._expect(T.RPAREN, "')' or ',' in the parameter list")
        body = self._block("'{' to start the function body")
        return ast.FuncDecl(ret.lexeme, name.lexeme, params, body,
                            line=func.line, column=func.column)

    def _param(self) -> ast.Param:
        """``<param> ::= <type> ID``"""
        type_tok = self._type("a parameter type (INT, FLOAT, CHAR, STRING "
                              "or BOOL)")
        bracket = None
        if self._check(T.LBRACKET):
            bracket = self._current
        elif self._check(T.ID) and self._peek(1).type is T.LBRACKET:
            bracket = self._peek(1)
        if bracket is not None:
            # Reported at the '[' - the first token that cannot continue a
            # valid program (the same token an LR parser stops at).
            self._fail("array parameters are not supported in Python++ v1.1 "
                       "(use a global array instead)", bracket)
        name = self._expect(T.ID, "a parameter name")
        return ast.Param(type_tok.lexeme, name.lexeme, line=type_tok.line,
                         column=type_tok.column)

    # ===== statements ======================================================

    def _stmt_list(self, terminators: Set[TokenType]) -> List[ast.Stmt]:
        """``<stmt-list> ::= <stmt> <stmt-list> | e`` with error recovery."""
        statements: List[ast.Stmt] = []
        while not self._check(T.EOF, *terminators):
            start = self._pos
            try:
                statement = self._statement()
                if statement is not None:
                    statements.append(statement)
            except _PanicMode:
                self._synchronize(start)
        return statements

    def _block(self, what: str = "'{' to start a block") -> ast.Block:
        """``<block> ::= '{' <stmt-list> '}'``"""
        lbrace = self._expect(T.LBRACE, what)
        statements = self._stmt_list({T.RBRACE, T.STOP, T.START})
        self._expect(T.RBRACE, f"'}}' to close the block opened at line "
                               f"{lbrace.line}")
        return ast.Block(statements, line=lbrace.line, column=lbrace.column)

    def _statement(self) -> Optional[ast.Stmt]:
        """``<stmt>``: choose the alternative from the current token (23.6)."""
        tt = self._current.type
        dispatch: dict[TokenType, Callable[[], ast.Stmt]] = {
            T.ID: self._id_stmt,
            T.IF: self._if_stmt,
            T.SWITCH: self._switch_stmt,
            T.FOR: self._for_stmt,
            T.WHILE: self._while_stmt,
            T.DO: self._do_while_stmt,
            T.INPUT: self._input_stmt,
            T.PRINT: self._print_stmt,
            T.RETURN: self._return_stmt,
            T.BREAK: self._break_stmt,
            T.CONTINUE: self._continue_stmt,
            T.LBRACE: self._block,
        }
        if tt is T.CONST or tt in TYPE_TOKENS:
            return self._var_decl()
        if tt in dispatch:
            return dispatch[tt]()
        return self._bad_statement()

    def _bad_statement(self) -> None:
        """Give a helpful message for tokens that cannot start a statement."""
        token = self._current
        if token.type is T.FUNC:
            self._record("functions must be declared before START, not "
                         "inside a block or the main program")
            self._func_decl()      # parse it anyway so recovery is clean
            return None
        if token.type is T.ELSE:
            self._record("ELSE without a matching IF")
            self._advance()
            if self._check(T.LBRACE):
                self._block()
            elif self._check(T.IF):
                self._if_stmt()
            return None
        if token.type in (T.CASE, T.DEFAULT):
            self._fail(f"{token.lexeme} can only appear inside a SWITCH")
        if token.type in (T.START, T.STOP):
            self._fail(f"unexpected {token.lexeme}")
        self._fail(f"expected a statement, found {describe(token)}")

    def _assign_op(self, target_text: str) -> Token:
        """``<assign-op>``; ``target_text`` is e.g. ``x`` or ``a[...]``."""
        if self._check_set(ASSIGN_OPS):
            return self._advance()
        if self._check(T.PLUS, T.MINUS) and \
                self._peek(1).type is self._current.type:
            op = self._current.lexeme * 2
            self._fail(f"'{op}' is not supported in Python++; write "
                       f"{target_text} {op[0]}= 1")
        self._fail(f"expected an assignment operator (=, +=, -=, *=, /=, "
                   f"%=) after '{target_text}', found "
                   f"{describe(self._current)}")

    def _end_of_assignment(self) -> None:
        """The ``;`` after an assignment statement."""
        if self._check(T.ASSIGN):
            self._fail("chained assignment such as 'a = b = 0' is not "
                       "allowed: assignment is a statement, not an "
                       "expression")
        self._expect(T.SEMI, "';' after the assignment")

    def _id_stmt(self) -> ast.Stmt:
        """``<id-stmt> ::= ID <id-tail> ';'``
        ``<id-tail> ::= <assign-op> <expr> | '[' <expr> ']' <assign-op> <expr>
                     | '(' <arg-list-opt> ')'``
        """
        name = self._advance()
        if self._check(T.LPAREN):                       # call statement
            call = self._call_rest(name)
            self._expect(T.SEMI, "';' after the function call")
            return ast.CallStmt(call, line=name.line, column=name.column)

        if self._check(T.LBRACKET):                     # indexed target
            target: ast.LValue = self._index_rest(name)
            text = f"{name.lexeme}[...]"
        elif self._check_set(ASSIGN_OPS) or self._check(T.PLUS, T.MINUS):
            target = ast.Identifier(name.lexeme, line=name.line,
                                    column=name.column)
            text = name.lexeme
        else:
            self._fail(f"expected '=', '[' or '(' after identifier "
                       f"'{name.lexeme}', found {describe(self._current)} "
                       f"(an expression alone is not a statement)")
        op = self._assign_op(text)
        value = self._expr()
        self._end_of_assignment()
        return ast.Assign(target, op.lexeme, value, line=name.line,
                          column=name.column)

    def _simple_assign(self) -> ast.Assign:
        """``<simple-assign> ::= <lvalue> <assign-op> <expr>`` (FOR header)"""
        target = self._lvalue()
        text = (target.name if isinstance(target, ast.Identifier)
                else f"{target.name}[...]")
        op = self._assign_op(text)
        value = self._expr()
        return ast.Assign(target, op.lexeme, value, line=target.line,
                          column=target.column)

    def _lvalue(self) -> ast.LValue:
        """``<lvalue> ::= ID <index-opt>``"""
        name = self._expect(T.ID, "a variable name")
        if self._check(T.LBRACKET):
            return self._index_rest(name)
        return ast.Identifier(name.lexeme, line=name.line, column=name.column)

    def _if_stmt(self) -> ast.If:
        """``<if-stmt> ::= IF '(' <expr> ')' <block> <else-part>``
        ``<else-part> ::= ELSE <else-tail> | e``;
        ``<else-tail> ::= <block> | <if-stmt>``
        """
        tok = self._expect(T.IF, "IF")
        self._expect(T.LPAREN, "'(' after IF")
        condition = self._expr()
        self._expect(T.RPAREN, "')' after the IF condition")
        then_block = self._block("'{' after the IF condition (braces are "
                                 "required)")
        node = ast.If(condition, then_block, line=tok.line, column=tok.column)
        if self._match(T.ELSE):
            if self._check(T.IF):
                node.else_branch = self._if_stmt()
            else:
                node.else_branch = self._block("'{' or IF after ELSE (braces "
                                               "are required)")
        return node

    def _switch_stmt(self) -> ast.Switch:
        """``SWITCH '(' <expr> ')' '{' <case-list> <default-opt> '}'``"""
        tok = self._expect(T.SWITCH, "SWITCH")
        self._expect(T.LPAREN, "'(' after SWITCH")
        subject = self._expr()
        self._expect(T.RPAREN, "')' after the SWITCH expression")
        self._expect(T.LBRACE, "'{' to start the SWITCH body")
        node = ast.Switch(subject, [], line=tok.line, column=tok.column)
        while self._check(T.CASE):                    # <case-list>
            node.cases.append(self._case_clause())
        if self._check(T.DEFAULT):                    # <default-opt>
            self._advance()
            self._expect(T.COLON, "':' after DEFAULT")
            node.default = self._block("'{' after 'DEFAULT:'")
            # Local recovery: report misplaced clauses, parse and drop them,
            # so the rest of the SWITCH does not cause follow-on errors.
            while self._check(T.CASE, T.DEFAULT):
                if self._check(T.CASE):
                    self._record("DEFAULT must be the last clause of a "
                                 "SWITCH (found CASE after DEFAULT)")
                    self._case_clause()
                else:
                    self._record("a SWITCH can have only one DEFAULT")
                    self._advance()
                    self._expect(T.COLON, "':' after DEFAULT")
                    self._block("'{' after 'DEFAULT:'")
        self._expect(T.RBRACE, "CASE, DEFAULT or '}' in the SWITCH body")
        return node

    def _case_clause(self) -> ast.Case:
        """``<case-clause> ::= CASE <case-label> ':' <block>``"""
        tok = self._expect(T.CASE, "CASE")
        label = self._case_label()
        self._expect(T.COLON, "':' after the CASE label")
        body = self._block("'{' after the CASE label (braces are required)")
        return ast.Case(label, body, line=tok.line, column=tok.column)

    def _case_label(self) -> ast.Literal:
        """``<case-label> ::= INT_LIT | '-' INT_LIT | CHAR_LIT``"""
        tok = self._current
        if self._match(T.INT_LIT):
            return ast.Literal(tok.value, "INT", line=tok.line,
                               column=tok.column)
        if self._match(T.CHAR_LIT):
            return ast.Literal(tok.value, "CHAR", line=tok.line,
                               column=tok.column)
        if self._match(T.MINUS):
            number = self._current
            if self._match(T.INT_LIT):
                return ast.Literal(-number.value, "INT", line=tok.line,
                                   column=tok.column)
        self._fail(f"a CASE label must be an INT or CHAR literal, found "
                   f"{describe(self._current)}")

    def _for_stmt(self) -> ast.For:
        """``FOR '(' <for-init> ';' <for-cond> ';' <for-update> ')' <block>``"""
        tok = self._expect(T.FOR, "FOR")
        self._expect(T.LPAREN, "'(' after FOR")
        init = condition = update = None
        try:
            init = self._for_init()
            self._expect(T.SEMI, "';' after the FOR initialization")
            condition = None if self._check(T.SEMI) else self._expr()
            self._expect(T.SEMI, "';' after the FOR condition")
            update = self._for_update()
            self._expect(T.RPAREN, "')' after the FOR update")
        except _PanicMode:
            # Local recovery: skip the rest of the broken header and still
            # parse the loop body, so the body does not produce extra errors.
            self._skip_to_closing_paren()
        body = self._block("'{' after the FOR header (braces are required)")
        return ast.For(init, condition, update, body, line=tok.line,
                       column=tok.column)

    def _for_init(self) -> Optional[Union[ast.Declaration, ast.Assign]]:
        """``<for-init> ::= <type> ID '=' <expr> | <simple-assign> | e``"""
        if self._check(T.SEMI):
            return None
        if self._check_set(TYPE_TOKENS):
            type_tok = self._advance()
            name = self._expect(T.ID, "a variable name in the FOR "
                                      "initialization")
            if not self._check(T.ASSIGN):
                self._fail(f"a variable declared in a FOR header must be "
                           f"initialised: expected '=' after "
                           f"'{name.lexeme}', found {describe(self._current)}")
            self._advance()
            init = self._expr()
            declarator = ast.Declarator(name.lexeme, init, line=name.line,
                                        column=name.column)
            return ast.Declaration(type_tok.lexeme, [declarator],
                                   line=type_tok.line, column=type_tok.column)
        if self._check(T.ID):
            return self._simple_assign()
        self._fail(f"expected a declaration, an assignment or ';' in the FOR "
                   f"initialization, found {describe(self._current)}")

    def _for_update(self) -> Optional[ast.Assign]:
        """``<for-update> ::= <simple-assign> | e``"""
        if self._check(T.RPAREN):
            return None
        if self._check(T.ID):
            return self._simple_assign()
        self._fail(f"the FOR update must be an assignment such as i += 1, "
                   f"found {describe(self._current)}")

    def _while_stmt(self) -> ast.While:
        """``<while-stmt> ::= WHILE '(' <expr> ')' <block>``"""
        tok = self._expect(T.WHILE, "WHILE")
        self._expect(T.LPAREN, "'(' after WHILE")
        condition = self._expr()
        self._expect(T.RPAREN, "')' after the WHILE condition")
        body = self._block("'{' after the WHILE condition (braces are "
                           "required)")
        return ast.While(condition, body, line=tok.line, column=tok.column)

    def _do_while_stmt(self) -> ast.DoWhile:
        """``<do-while-stmt> ::= DO <block> WHILE '(' <expr> ')' ';'``"""
        tok = self._expect(T.DO, "DO")
        body = self._block("'{' after DO (braces are required)")
        self._expect(T.WHILE, "WHILE after the DO block")
        self._expect(T.LPAREN, "'(' after WHILE")
        condition = self._expr()
        self._expect(T.RPAREN, "')' after the DO-WHILE condition")
        self._expect(T.SEMI, "';' after the DO-WHILE statement")
        return ast.DoWhile(body, condition, line=tok.line, column=tok.column)

    def _input_stmt(self) -> ast.Input:
        """``INPUT '(' <lvalue> <more-lvalues> ')' ';'``"""
        tok = self._expect(T.INPUT, "INPUT")
        self._expect(T.LPAREN, "'(' after INPUT")
        if self._check(T.RPAREN):
            self._fail("INPUT needs at least one variable")
        targets = [self._lvalue()]
        while self._match(T.COMMA):
            targets.append(self._lvalue())
        self._expect(T.RPAREN, "')' or ',' in the INPUT list")
        self._expect(T.SEMI, "';' after INPUT(...)")
        return ast.Input(targets, line=tok.line, column=tok.column)

    def _print_stmt(self) -> ast.Print:
        """``<print-stmt> ::= PRINT '(' <arg-list-opt> ')' ';'``"""
        tok = self._expect(T.PRINT, "PRINT")
        self._expect(T.LPAREN, "'(' after PRINT")
        args = self._arg_list_opt()
        self._expect(T.RPAREN, "')' or ',' in the PRINT arguments")
        self._expect(T.SEMI, "';' after PRINT(...)")
        return ast.Print(args, line=tok.line, column=tok.column)

    def _return_stmt(self) -> ast.Return:
        """``<return-stmt> ::= RETURN <return-value> ';'``"""
        tok = self._expect(T.RETURN, "RETURN")
        value = None if self._check(T.SEMI) else self._expr()
        self._expect(T.SEMI, "';' after RETURN")
        return ast.Return(value, line=tok.line, column=tok.column)

    def _break_stmt(self) -> ast.Break:
        tok = self._expect(T.BREAK, "BREAK")
        self._expect(T.SEMI, "';' after BREAK")
        return ast.Break(line=tok.line, column=tok.column)

    def _continue_stmt(self) -> ast.Continue:
        tok = self._expect(T.CONTINUE, "CONTINUE")
        self._expect(T.SEMI, "';' after CONTINUE")
        return ast.Continue(line=tok.line, column=tok.column)

    # ===== expressions (one method per precedence level, spec 8) ==========

    def _expr(self) -> ast.Expr:
        """``<expr> ::= <and-expr> <or-tail>`` (lowest precedence: OR)"""
        left = self._and_expr()
        while self._check(T.OR):                     # <or-tail> as a loop
            op = self._advance()
            right = self._and_expr()
            left = ast.BinaryOp("OR", left, right, line=op.line,
                                column=op.column)
        return left

    def _and_expr(self) -> ast.Expr:
        """``<and-expr> ::= <not-expr> <and-tail>``"""
        left = self._not_expr()
        while self._check(T.AND):
            op = self._advance()
            right = self._not_expr()
            left = ast.BinaryOp("AND", left, right, line=op.line,
                                column=op.column)
        return left

    def _not_expr(self) -> ast.Expr:
        """``<not-expr> ::= NOT <not-expr> | <eq-expr>`` (right-assoc)"""
        if self._check(T.NOT):
            op = self._advance()
            operand = self._not_expr()
            return ast.UnaryOp("NOT", operand, line=op.line, column=op.column)
        return self._eq_expr()

    def _eq_expr(self) -> ast.Expr:
        """``<eq-expr> ::= <rel-expr> <eq-tail>`` - non-associative."""
        left = self._rel_expr()
        if self._check_set(EQUALITY_OPS):
            op = self._advance()
            right = self._rel_expr()
            left = ast.BinaryOp(op.lexeme, left, right, line=op.line,
                                column=op.column)
            if self._check_set(EQUALITY_OPS):
                self._fail("equality operators cannot be chained "
                           "(== and != are non-associative); use AND or "
                           "parentheses")
        return left

    def _rel_expr(self) -> ast.Expr:
        """``<rel-expr> ::= <add-expr> <rel-tail>`` - non-associative."""
        left = self._add_expr()
        if self._check_set(RELATIONAL_OPS):
            op = self._advance()
            right = self._add_expr()
            left = ast.BinaryOp(op.lexeme, left, right, line=op.line,
                                column=op.column)
            if self._check_set(RELATIONAL_OPS):
                self._fail("relational operators cannot be chained: write "
                           "'a < b AND b < c' instead of 'a < b < c'")
        return left

    def _add_expr(self) -> ast.Expr:
        """``<add-expr> ::= <mul-expr> <add-tail>`` (left-assoc)"""
        left = self._mul_expr()
        while self._check_set(ADD_OPS):
            op = self._advance()
            right = self._mul_expr()
            left = ast.BinaryOp(op.lexeme, left, right, line=op.line,
                                column=op.column)
        return left

    def _mul_expr(self) -> ast.Expr:
        """``<mul-expr> ::= <unary-expr> <mul-tail>`` (left-assoc)"""
        left = self._unary_expr()
        while self._check_set(MUL_OPS):
            op = self._advance()
            right = self._unary_expr()
            left = ast.BinaryOp(op.lexeme, left, right, line=op.line,
                                column=op.column)
        return left

    def _unary_expr(self) -> ast.Expr:
        """``<unary-expr> ::= '-' <unary-expr> | '+' <unary-expr> | <primary>``"""
        if self._check(T.MINUS, T.PLUS):
            op = self._advance()
            operand = self._unary_expr()
            return ast.UnaryOp(op.lexeme, operand, line=op.line,
                               column=op.column)
        return self._primary()

    _LITERAL_TYPES = {
        T.INT_LIT: "INT", T.FLOAT_LIT: "FLOAT", T.CHAR_LIT: "CHAR",
        T.STRING_LIT: "STRING", T.TRUE: "BOOL", T.FALSE: "BOOL",
    }

    def _primary(self) -> ast.Expr:
        """``<primary>``: literal, ``ID <id-suffix>``, ``( expr )``, cast."""
        tok = self._current
        if tok.type in self._LITERAL_TYPES:
            self._advance()
            return ast.Literal(tok.value, self._LITERAL_TYPES[tok.type],
                               line=tok.line, column=tok.column)
        if tok.type is T.ID:
            self._advance()
            if self._check(T.LBRACKET):
                return self._index_rest(tok)
            if self._check(T.LPAREN):
                return self._call_rest(tok)
            return ast.Identifier(tok.lexeme, line=tok.line, column=tok.column)
        if tok.type is T.LPAREN:
            self._advance()
            expr = self._expr()
            self._expect(T.RPAREN, "')' to close the parenthesis")
            return expr
        if tok.type in CAST_TOKENS:
            self._advance()
            self._expect(T.LPAREN, f"'(' after {tok.lexeme} in a cast such "
                                   f"as {tok.lexeme}(x)")
            expr = self._expr()
            self._expect(T.RPAREN, "')' to close the cast")
            return ast.Cast(tok.lexeme, expr, line=tok.line, column=tok.column)
        if tok.type is T.NOT:
            self._fail("NOT cannot be used directly here; put it in "
                       "parentheses, e.g. x == (NOT y)")
        if tok.type is T.ASSIGN:
            self._fail("unexpected '=': assignment is a statement, not an "
                       "expression (use == to compare)")
        self._fail(f"expected an expression, found {describe(tok)}")

    def _index_rest(self, name: Token) -> ast.Index:
        """``'[' <expr> ']'`` after an identifier."""
        self._expect(T.LBRACKET, "'['")
        index = self._expr()
        self._expect(T.RBRACKET, "']' after the array index")
        return ast.Index(name.lexeme, index, line=name.line,
                         column=name.column)

    def _call_rest(self, name: Token) -> ast.Call:
        """``'(' <arg-list-opt> ')'`` after an identifier."""
        self._expect(T.LPAREN, "'('")
        args = self._arg_list_opt()
        self._expect(T.RPAREN, f"')' or ',' in the call to '{name.lexeme}'")
        return ast.Call(name.lexeme, args, line=name.line, column=name.column)

    def _arg_list_opt(self) -> List[ast.Expr]:
        """``<arg-list-opt> ::= <expr> <more-args> | e``"""
        if self._check(T.RPAREN):
            return []
        return self._expr_list()

    def _expr_list(self) -> List[ast.Expr]:
        """``<expr-list> ::= <expr> <more-args>``"""
        items = [self._expr()]
        while self._match(T.COMMA):
            items.append(self._expr())
        return items


# ---------------------------------------------------------------------------
# Convenience: lex + parse in one call
# ---------------------------------------------------------------------------

@dataclass
class ParseResult:
    """Everything produced by the front end for one source file."""

    program: ast.Program
    tokens: List[Token]
    lexical_errors: List[LexicalError] = field(default_factory=list)
    warnings: List[LexicalWarning] = field(default_factory=list)
    syntax_errors: List[SyntaxErrorInfo] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return bool(self.lexical_errors or self.syntax_errors)


def parse(source: str) -> ParseResult:
    """Run the lexer and the parser on ``source``."""
    lexer = Lexer(source)
    tokens = lexer.tokenize()
    parser = Parser(tokens)
    program = parser.parse_program()
    return ParseResult(program, tokens, lexer.errors, lexer.warnings,
                       parser.errors)

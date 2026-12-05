"""Semantic analysis for Python++ (Phase 4).

The parser only checks the *shape* of a program.  This phase checks its
*meaning*, using the rules in sections 14-20 of the specification v1.1:

* **Scopes and names** - every name is declared before use, not declared
  twice in one scope, visible only in its scope (symbol table, spec 18).
* **Types** - every expression gets a type (``inferred_type`` on the AST
  node); operators, assignments, conditions, calls and returns must use
  compatible types (spec 19).  Where an INT is silently widened to FLOAT
  an explicit :class:`~pypp.ast_nodes.IntToFloat` node is inserted, so the
  later phases see every conversion (spec 19.4).
* **Control flow** - BREAK/CONTINUE placement, RETURN rules, "missing
  return" (spec 13.5, 14.3).
* **Constants** - CONST values are tracked so that constant array indices
  and division by a constant zero can be checked at compile time.

All 18 checks listed in spec section 20.3 are implemented; their numbers
appear in comments as ``[rule N]``.

How it works - a syntax-directed tree walk
------------------------------------------
The analyser visits the AST once, top-down, left to right.  Information
flows in two directions, exactly like the attribute grammars of spec 28.3:

* **synthesized** (bottom-up): the type of an expression is computed from
  the types of its children (``_expr`` returns it) - an S-attributed rule;
* **inherited** (top-down): the declared type of a ``Declaration`` is
  passed down to each declarator, and the current function's return type
  and the "inside a loop?" context are passed down to the statements -
  L-attributed rules.

Errors never stop the analysis.  An expression with an error gets the
special type ``ERROR``, which is compatible with everything, so one
mistake does not produce a cascade of follow-on errors (spec 20.4).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List, Optional

from . import ast_nodes as ast
from .parser import ParseResult, parse
from .symbol_table import (ARRAY, CONST, FUNC, PARAM, VAR, Symbol,
                           SymbolTable)

INT, FLOAT, CHAR, STRING, BOOL = "INT", "FLOAT", "CHAR", "STRING", "BOOL"
VOID, ERROR = "VOID", "ERROR"
NUMERIC = frozenset({INT, FLOAT})
ARITHMETIC_OPS = frozenset({"+", "-", "*", "/"})
RELATIONAL_OPS = frozenset({"<", "<=", ">", ">="})
EQUALITY_OPS = frozenset({"==", "!="})
LOGICAL_OPS = frozenset({"AND", "OR"})

#: Allowed explicit casts: target -> source types (spec 19.3).
CASTS = {
    INT: frozenset({INT, FLOAT, CHAR, BOOL}),
    FLOAT: frozenset({INT, FLOAT}),
    CHAR: frozenset({INT, CHAR}),
}

DEFAULT_MAX_ERRORS = 25


# ---------------------------------------------------------------------------
# Diagnostics
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SemanticError:
    message: str
    line: int
    column: int

    def __str__(self) -> str:
        return (f"[Semantic Error] line {self.line}, col {self.column}: "
                f"{self.message}")


@dataclass(frozen=True)
class SemanticWarning:
    message: str
    line: int
    column: int

    def __str__(self) -> str:
        return f"[Warning] line {self.line}, col {self.column}: {self.message}"


class _TooManyErrors(Exception):
    pass


@dataclass
class SemanticResult:
    program: ast.Program
    symbols: SymbolTable
    errors: List[SemanticError] = field(default_factory=list)
    warnings: List[SemanticWarning] = field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return bool(self.errors)


# ---------------------------------------------------------------------------
# Type rules (spec 19.2), shared with later phases
# ---------------------------------------------------------------------------

def binary_result_type(op: str, left: str, right: str) -> Optional[str]:
    """Result type of ``left op right``, or ``None`` if not allowed."""
    if op in ARITHMETIC_OPS:
        if left in NUMERIC and right in NUMERIC:
            return INT if left == right == INT else FLOAT
        if op == "+" and left == right == STRING:
            return STRING
        return None
    if op == "%":
        return INT if left == right == INT else None
    if op in RELATIONAL_OPS:
        if left in NUMERIC and right in NUMERIC:
            return BOOL
        return BOOL if left == right == CHAR else None
    if op in EQUALITY_OPS:
        if left in NUMERIC and right in NUMERIC:
            return BOOL
        return BOOL if left == right else None
    if op in LOGICAL_OPS:
        return BOOL if left == right == BOOL else None
    return None


def is_assignable(target: str, value: str) -> bool:
    """Assignment compatibility (spec 19.1)."""
    return target == value or (target == FLOAT and value == INT)


# ---------------------------------------------------------------------------
# The analyser
# ---------------------------------------------------------------------------

class SemanticAnalyzer:
    """Checks an AST and builds the symbol table.

    Usage::

        result = SemanticAnalyzer().analyze(program)
        for error in result.errors:
            print(error)
    """

    def __init__(self, max_errors: int = DEFAULT_MAX_ERRORS) -> None:
        self.max_errors = max_errors
        self.table = SymbolTable()
        self.errors: List[SemanticError] = []
        self.warnings: List[SemanticWarning] = []
        # Inherited context passed down the tree:
        self._func_name: Optional[str] = None
        self._return_type: Optional[str] = None
        self._breakable: List[str] = []          # "loop" / "switch"

    # ----- diagnostics ---------------------------------------------------

    def _error(self, message: str, node: ast.Node) -> None:
        self.errors.append(SemanticError(message, node.line, node.column))
        if len(self.errors) >= self.max_errors:
            self.errors.append(SemanticError(
                f"too many errors ({self.max_errors}); semantic analysis "
                f"stopped", node.line, node.column))
            raise _TooManyErrors

    def _warning(self, message: str, line: int, column: int) -> None:
        self.warnings.append(SemanticWarning(message, line, column))

    # ----- entry point -----------------------------------------------------

    def analyze(self, program: ast.Program) -> SemanticResult:
        try:
            # Pass 1: collect every function signature, so functions can be
            # called before their definition and recursively (spec 14.2).
            for decl in program.declarations:
                if isinstance(decl, ast.FuncDecl):
                    self._declare_function(decl)
            # Pass 2: globals in order, then function bodies.
            for decl in program.declarations:
                if isinstance(decl, ast.FuncDecl):
                    self._function_body(decl)
                else:
                    self._declaration(decl)
            # Main program: its own scope and frame (spec 18.1).
            self.table.enter_scope("main", frame="main")
            self._statements(program.main)
            self._leave_scope()
            self._report_unused(self.table.global_scope)
        except _TooManyErrors:
            pass
        return SemanticResult(program, self.table, self.errors, self.warnings)

    # ----- scopes and declarations ---------------------------------------

    def _leave_scope(self) -> None:
        self._report_unused(self.table.current)
        self.table.exit_scope()

    def _report_unused(self, scope) -> None:
        for sym in scope.symbols.values():
            if sym.kind in (VAR, CONST, ARRAY) and not sym.used:
                self._warning(f"'{sym.name}' is declared but never used",
                              sym.line, sym.column)

    def _declare(self, symbol: Symbol, node: ast.Node) -> None:
        outer = self.table.lookup_outer(symbol.name)
        existing = self.table.declare(symbol)
        if existing is not None:
            if existing.kind == FUNC or symbol.kind == FUNC:     # [rule 3]
                self._error(f"'{symbol.name}' is already declared as a "
                            f"{'function' if existing.kind == FUNC else 'variable'}"
                            f" (line {existing.line}); functions and global "
                            f"variables share one namespace", node)
            else:                                                # [rule 2]
                self._error(f"'{symbol.name}' is already declared in this "
                            f"scope (line {existing.line})", node)
        elif outer is not None and symbol.kind != FUNC:
            self._warning(f"'{symbol.name}' shadows the declaration at line "
                          f"{outer.line}", symbol.line, symbol.column)

    def _declare_function(self, func: ast.FuncDecl) -> None:
        symbol = Symbol(func.name, FUNC, func.return_type, func.line,
                        func.column,
                        param_types=[p.type_name for p in func.params],
                        param_names=[p.name for p in func.params])
        existing = self.table.declare(symbol)
        if existing is not None:
            self._error(f"function '{func.name}' is already declared (line "
                        f"{existing.line}); overloading is not supported",
                        func)

    def _function_body(self, func: ast.FuncDecl) -> None:
        self.table.enter_scope(f"function {func.name}", frame=func.name)
        for param in func.params:
            symbol = Symbol(param.name, PARAM, param.type_name, param.line,
                            param.column, assigned=True, used=True)
            if self.table.declare(symbol) is not None:          # [rule 2]
                self._error(f"parameter '{param.name}' is declared twice",
                            param)
        self._func_name, self._return_type = func.name, func.return_type
        # The body's top-level block shares the parameters' scope (14.2).
        self._statements(func.body.statements)
        if func.return_type != VOID and \
                not always_returns(func.body.statements):        # [rule 13]
            self._error(f"function '{func.name}' may not return a value on "
                        f"every path (add a RETURN at the end)", func)
        self._func_name = self._return_type = None
        self._leave_scope()

    def _declaration(self, decl: ast.Declaration) -> None:
        """``<type> d1, d2, ...``: the type is inherited by each declarator."""
        for d in decl.declarators:
            if d.is_array:
                size = d.array_size
                if size <= 0:                                    # [rule 8]
                    self._error(f"array size must be a positive integer "
                                f"(found {size})", d)
                if d.array_init is not None:
                    if 0 < size < len(d.array_init):            # [rule 8]
                        self._error(f"too many initialisers for array "
                                    f"'{d.name}' (size {size}, got "
                                    f"{len(d.array_init)})", d)
                    for i, element in enumerate(d.array_init):
                        d.array_init[i] = self._assign_value(
                            decl.type_name, element,
                            f"element {i} of array '{d.name}'")
                symbol = Symbol(d.name, ARRAY, decl.type_name, d.line,
                                d.column, array_size=max(size, 0),
                                assigned=True)
            else:
                if d.init is not None:
                    # The initialiser is checked before the name is
                    # declared, so 'INT x = x;' refers to an outer x.
                    d.init = self._assign_value(decl.type_name, d.init,
                                                f"initialiser of '{d.name}'")
                symbol = Symbol(d.name, CONST if decl.is_const else VAR,
                                decl.type_name, d.line, d.column,
                                assigned=d.init is not None)
                if decl.is_const:
                    symbol.const_value = self._const_value(d.init)
            self._declare(symbol, d)

    # ----- statements ------------------------------------------------------

    def _statements(self, statements: List[ast.Node]) -> None:
        for statement in statements:
            self._statement(statement)

    def _block(self, block: ast.Block, name: str = "block") -> None:
        self.table.enter_scope(name)
        self._statements(block.statements)
        self._leave_scope()

    def _statement(self, node: ast.Node) -> None:
        if isinstance(node, ast.Declaration):
            self._declaration(node)
        elif isinstance(node, ast.Assign):
            self._assign(node)
        elif isinstance(node, ast.CallStmt):
            self._call(node.call)            # VOID allowed as a statement
        elif isinstance(node, ast.If):
            self._if(node)
        elif isinstance(node, ast.Switch):
            self._switch(node)
        elif isinstance(node, ast.For):
            self._for(node)
        elif isinstance(node, ast.While):
            self._condition(node.condition, "WHILE condition")
            self._loop_body(node.body)
        elif isinstance(node, ast.DoWhile):
            self._loop_body(node.body)
            self._condition(node.condition, "DO-WHILE condition")
        elif isinstance(node, ast.Break):
            if not self._breakable:                              # [rule 14]
                self._error("BREAK must be inside a loop or a SWITCH", node)
        elif isinstance(node, ast.Continue):
            if "loop" not in self._breakable:                    # [rule 14]
                self._error("CONTINUE must be inside a loop", node)
        elif isinstance(node, ast.Return):
            self._return(node)
        elif isinstance(node, ast.Input):
            for target in node.targets:
                self._lvalue(target, "INPUT")
        elif isinstance(node, ast.Print):
            for arg in node.args:
                self._expr(arg)
        elif isinstance(node, ast.Block):
            self._block(node)
        else:                                    # pragma: no cover
            raise TypeError(f"unknown statement {type(node).__name__}")

    def _loop_body(self, body: ast.Block) -> None:
        self._breakable.append("loop")
        self._block(body, "loop body")
        self._breakable.pop()

    def _if(self, node: ast.If) -> None:
        self._condition(node.condition, "IF condition")
        self._block(node.then_block, "if")
        if isinstance(node.else_branch, ast.If):
            self._if(node.else_branch)
        elif node.else_branch is not None:
            self._block(node.else_branch, "else")

    def _condition(self, expr: ast.Node, what: str) -> None:
        t = self._expr(expr)
        if t not in (BOOL, ERROR):                               # [rule 6]
            hint = " (write a comparison such as x != 0)" \
                if t in NUMERIC else ""
            self._error(f"{what} must be BOOL, found {t}{hint}", expr)

    def _switch(self, node: ast.Switch) -> None:
        t = self._expr(node.subject)
        valid = t in (INT, CHAR)
        if t not in (INT, CHAR, ERROR):                          # [rule 15]
            self._error(f"SWITCH expression must be INT or CHAR, found {t}",
                        node.subject)
        seen = {}
        for case in node.cases:
            label = case.label
            label.inferred_type = label.type_name
            if valid and label.type_name != t:                   # [rule 15]
                self._error(f"CASE label {_show(label)} is {label.type_name} "
                            f"but the SWITCH expression is {t}", label)
            key = (label.type_name, label.value)
            if key in seen:                                      # [rule 15]
                self._error(f"duplicate CASE label {_show(label)} (first "
                            f"used at line {seen[key]})", label)
            else:
                seen[key] = label.line
            self._breakable.append("switch")
            self._block(case.body, "case")
            self._breakable.pop()
        if node.default is not None:
            self._breakable.append("switch")
            self._block(node.default, "default")
            self._breakable.pop()
        if not node.cases and node.default is None:
            self._warning("empty SWITCH statement", node.line, node.column)

    def _for(self, node: ast.For) -> None:
        # The header variable lives in a loop scope that also holds the
        # body's top-level statements (like function parameters).
        self.table.enter_scope("for")
        if isinstance(node.init, ast.Declaration):
            self._declaration(node.init)
        elif isinstance(node.init, ast.Assign):
            self._assign(node.init)
        if node.condition is not None:
            self._condition(node.condition, "FOR condition")    # [rule 16]
        if node.update is not None:
            self._assign(node.update)
        self._breakable.append("loop")
        self._statements(node.body.statements)
        self._breakable.pop()
        self._leave_scope()

    def _return(self, node: ast.Return) -> None:
        if self._func_name is None:                              # [rule 12]
            self._error("RETURN is not allowed in the main program (the "
                        "program ends at STOP)", node)
            if node.value is not None:
                self._expr(node.value)
            return
        if self._return_type == VOID:
            if node.value is not None:                           # [rule 12]
                self._error(f"VOID function '{self._func_name}' cannot "
                            f"return a value", node)
                self._expr(node.value)
            return
        if node.value is None:                                   # [rule 12]
            self._error(f"function '{self._func_name}' must return a "
                        f"{self._return_type} value", node)
            return
        node.value = self._assign_value(                          # [rule 4]
            self._return_type, node.value,
            f"return value of '{self._func_name}'")

    def _assign(self, node: ast.Assign) -> None:
        target_type = self._lvalue(node.target, "assignment")
        name = _lvalue_text(node.target)
        if node.op == "=":
            node.value = self._assign_value(target_type, node.value,
                                            f"assignment to '{name}'")
            return
        # x op= e is valid only if x = x op e is valid (spec 7.4, 19.1).
        # It also *reads* x, so x counts as used.
        symbol = self.table.lookup(node.target.name)
        if symbol is not None:
            symbol.used = True
        op = node.op[0]
        value_type = self._expr(node.value)
        if ERROR in (target_type, value_type):
            return
        result = binary_result_type(op, target_type, value_type)
        if result is None:                                       # [rule 5]
            self._error(f"operator '{node.op}' cannot be applied to "
                        f"{target_type} and {value_type}", node)
            return
        if not is_assignable(target_type, result):               # [rule 4]
            self._error(f"'{name} {node.op} ...' produces {result}, which "
                        f"cannot be stored in {target_type} '{name}'", node)
            return
        if target_type == FLOAT and value_type == INT:
            node.value = _widen(node.value)
        self._check_division(op, node.value, node)

    def _lvalue(self, target: ast.Node, purpose: str) -> str:
        """Check an assignment / INPUT target and return its type."""
        name = target.name
        symbol = self.table.lookup(name)
        if symbol is None:                                       # [rule 1]
            self._error(f"variable '{name}' is not declared", target)
            if isinstance(target, ast.Index):
                self._expr(target.index)
            target.inferred_type = ERROR
            return ERROR
        if isinstance(target, ast.Index):
            t = self._index(target, symbol)
            symbol.assigned = True
            return t
        if symbol.kind == FUNC:
            self._error(f"'{name}' is a function, not a variable", target)
            t = ERROR
        elif symbol.kind == ARRAY:                               # [rule 9]
            self._error(f"cannot use the whole array '{name}' in "
                        f"{purpose}; use an element such as {name}[0]",
                        target)
            t = ERROR
        elif symbol.kind == CONST:                               # [rule 7]
            self._error(f"cannot assign to constant '{name}'", target)
            t = ERROR
        else:
            symbol.assigned = True
            t = symbol.type
        target.inferred_type = t
        return t

    # ----- expressions -----------------------------------------------------

    def _assign_value(self, target: str, expr: ast.Node, what: str
                      ) -> ast.Node:
        """Check ``expr`` against ``target`` type; may wrap in IntToFloat."""
        value = self._expr(expr)
        if ERROR in (value, target) or value == target:
            return expr
        if target == FLOAT and value == INT:
            return _widen(expr)
        hint = " (use INT(...) to convert explicitly)" \
            if (target, value) == (INT, FLOAT) else ""
        self._error(f"{what}: cannot convert {value} to {target}{hint}",
                    expr)                                        # [rule 4]
        return expr

    def _expr(self, node: ast.Node) -> str:
        """Type-check an expression used as a value; return its type."""
        t = self._expr_type(node)
        if t == VOID:                                            # [rule 11]
            self._error(f"VOID function '{node.name}' does not return a "
                        f"value and cannot be used here", node)
            t = ERROR
        node.inferred_type = t
        return t

    def _expr_type(self, node: ast.Node) -> str:
        if isinstance(node, ast.Literal):
            return node.type_name
        if isinstance(node, ast.Identifier):
            return self._identifier(node)
        if isinstance(node, ast.Index):
            symbol = self.table.lookup(node.name)
            if symbol is None:                                   # [rule 1]
                self._error(f"array '{node.name}' is not declared", node)
                self._expr(node.index)
                return ERROR
            symbol.used = True
            return self._index(node, symbol)
        if isinstance(node, ast.Call):
            return self._call(node)
        if isinstance(node, ast.Cast):
            return self._cast(node)
        if isinstance(node, ast.UnaryOp):
            return self._unary(node)
        if isinstance(node, ast.BinaryOp):
            return self._binary(node)
        if isinstance(node, ast.IntToFloat):
            self._expr(node.expr)
            return FLOAT
        raise TypeError(f"unknown expression {type(node).__name__}")

    def _identifier(self, node: ast.Identifier) -> str:
        symbol = self.table.lookup(node.name)
        if symbol is None:                                       # [rule 1]
            self._error(f"'{node.name}' is not declared", node)
            return ERROR
        if symbol.kind == FUNC:                                  # [rule 10]
            self._error(f"'{node.name}' is a function; call it with "
                        f"{node.name}(...)", node)
            return ERROR
        if symbol.kind == ARRAY:                                 # [rule 9]
            self._error(f"array '{node.name}' must be used with an index, "
                        f"e.g. {node.name}[0]", node)
            return ERROR
        symbol.used = True
        return symbol.type

    def _index(self, node: ast.Index, symbol: Symbol) -> str:
        index_type = self._expr(node.index)
        if symbol.kind != ARRAY:                                 # [rule 9]
            self._error(f"'{node.name}' is not an array", node)
            node.inferred_type = ERROR
            return ERROR
        if index_type not in (INT, ERROR):                       # [rule 9]
            self._error(f"array index must be INT, found {index_type}",
                        node.index)
        else:
            value = self._const_value(node.index)
            if isinstance(value, int) and not isinstance(value, bool) and \
                    symbol.array_size and \
                    not 0 <= value < symbol.array_size:          # [rule 9]
                self._error(f"index {value} is out of range for array "
                            f"'{node.name}' (valid indices 0.."
                            f"{symbol.array_size - 1})", node.index)
        node.inferred_type = symbol.type
        return symbol.type

    def _call(self, node: ast.Call) -> str:
        symbol = self.table.lookup(node.name)
        if symbol is None or symbol.kind != FUNC:                # [rule 10]
            if symbol is None:
                self._error(f"function '{node.name}' is not declared", node)
            else:
                self._error(f"'{node.name}' is not a function", node)
            for arg in node.args:
                self._expr(arg)
            node.inferred_type = ERROR
            return ERROR
        symbol.used = True
        expected = len(symbol.param_types)
        if len(node.args) != expected:                           # [rule 10]
            plural = "s" if expected != 1 else ""
            self._error(f"'{node.name}' expects {expected} argument{plural} "
                        f"but {len(node.args)} given", node)
            for arg in node.args:
                self._expr(arg)
        else:
            for i, (arg, ptype) in enumerate(zip(node.args,
                                                 symbol.param_types)):
                node.args[i] = self._assign_value(
                    ptype, arg, f"argument {i + 1} of '{node.name}'")
        node.inferred_type = symbol.type
        return symbol.type

    def _cast(self, node: ast.Cast) -> str:
        source = self._expr(node.expr)
        if source != ERROR and source not in CASTS[node.target_type]:
            self._error(f"invalid cast {node.target_type}({source}): "  # [17]
                        f"{source} cannot be converted to "
                        f"{node.target_type}", node)
        return node.target_type

    def _unary(self, node: ast.UnaryOp) -> str:
        t = self._expr(node.operand)
        if t == ERROR:
            return ERROR
        if node.op == "NOT":
            if t != BOOL:                                        # [rule 5]
                self._error(f"NOT needs a BOOL operand, found {t}", node)
                return ERROR
            return BOOL
        if t not in NUMERIC:                                     # [rule 5]
            self._error(f"unary '{node.op}' needs an INT or FLOAT operand, "
                        f"found {t}", node)
            return ERROR
        return t

    def _binary(self, node: ast.BinaryOp) -> str:
        left = self._expr(node.left)
        right = self._expr(node.right)
        if ERROR in (left, right):
            return ERROR
        result = binary_result_type(node.op, left, right)
        if result is None:                                       # [rule 5]
            self._error(_operator_message(node.op, left, right), node)
            return ERROR
        # Insert explicit INT -> FLOAT conversions for mixed operands.
        if left in NUMERIC and right in NUMERIC and left != right:
            if left == INT:
                node.left = _widen(node.left)
            else:
                node.right = _widen(node.right)
        self._check_division(node.op, node.right, node)
        return result

    def _check_division(self, op: str, divisor: ast.Node,
                        node: ast.Node) -> None:
        if op not in ("/", "%"):
            return
        value = self._const_value(divisor)
        if isinstance(value, (int, float)) and not isinstance(value, bool) \
                and value == 0:                                  # [rule 18]
            what = "division" if op == "/" else "modulus"
            self._error(f"{what} by the constant zero", node)

    # ----- compile-time constant values -----------------------------------

    def _const_value(self, node: Optional[ast.Node]) -> Any:
        """Value of a constant expression, or ``None`` if not constant."""
        if node is None:
            return None
        if isinstance(node, ast.Literal):
            return node.value
        if isinstance(node, ast.Identifier):
            symbol = self.table.lookup(node.name)
            if symbol is not None and symbol.kind == CONST:
                return symbol.const_value
            return None
        if isinstance(node, ast.IntToFloat):
            value = self._const_value(node.expr)
            return None if value is None else float(value)
        if isinstance(node, ast.UnaryOp):
            value = self._const_value(node.operand)
            if value is None:
                return None
            if node.op == "NOT":
                return (not value) if isinstance(value, bool) else None
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return None
            return -value if node.op == "-" else value
        if isinstance(node, ast.BinaryOp):
            return fold_binary(node.op, self._const_value(node.left),
                               self._const_value(node.right))
        return None


def fold_binary(op: str, a: Any, b: Any) -> Any:
    """Evaluate ``a op b`` on constants with Python++ semantics, or None."""
    numbers = (int, float)
    if a is None or b is None or isinstance(a, bool) or isinstance(b, bool):
        return None
    if not (isinstance(a, numbers) and isinstance(b, numbers)):
        return None
    if op == "+":
        return a + b
    if op == "-":
        return a - b
    if op == "*":
        return a * b
    if op in ("/", "%") and b == 0:
        return None
    if op == "/":
        if isinstance(a, int) and isinstance(b, int):
            q = abs(a) // abs(b)                  # truncate toward zero
            return q if (a >= 0) == (b >= 0) else -q
        return a / b
    if op == "%" and isinstance(a, int) and isinstance(b, int):
        r = abs(a) % abs(b)                       # sign follows left operand
        return r if a >= 0 else -r
    return None


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def always_returns(statements: List[ast.Node]) -> bool:
    """Conservative "every path returns" check of spec 14.3."""
    if not statements:
        return False
    last = statements[-1]
    if isinstance(last, ast.Return):
        return True
    if isinstance(last, ast.Block):
        return always_returns(last.statements)
    if isinstance(last, ast.If):
        if last.else_branch is None:
            return False
        else_ok = (always_returns([last.else_branch])
                   if isinstance(last.else_branch, ast.If)
                   else always_returns(last.else_branch.statements))
        return always_returns(last.then_block.statements) and else_ok
    if isinstance(last, ast.Switch):
        return (last.default is not None
                and always_returns(last.default.statements)
                and all(always_returns(c.body.statements)
                        for c in last.cases))
    return False


def _widen(expr: ast.Node) -> ast.IntToFloat:
    node = ast.IntToFloat(expr, line=expr.line, column=expr.column)
    node.inferred_type = FLOAT
    return node


def _lvalue_text(target: ast.Node) -> str:
    return target.name if isinstance(target, ast.Identifier) \
        else f"{target.name}[...]"


def _show(label: ast.Literal) -> str:
    return repr(label.value) if label.type_name == CHAR else str(label.value)


def _operator_message(op: str, left: str, right: str) -> str:
    if op == "%":
        return f"operator '%' needs INT operands, found {left} and {right}"
    if op in LOGICAL_OPS:
        return f"operator '{op}' needs BOOL operands, found {left} and {right}"
    if op in RELATIONAL_OPS and STRING in (left, right) and left == right:
        return (f"operator '{op}' cannot compare STRING values (STRING "
                f"supports only == and !=)")
    if op in EQUALITY_OPS:
        return f"cannot compare {left} with {right} using '{op}'"
    return f"operator '{op}' cannot be applied to {left} and {right}"


# ---------------------------------------------------------------------------
# Front end: lexer + parser + semantic analysis
# ---------------------------------------------------------------------------

@dataclass
class FrontEndResult:
    parse: ParseResult
    semantic: Optional[SemanticResult]     # None if lexing/parsing failed

    @property
    def has_errors(self) -> bool:
        return self.parse.has_errors or (
            self.semantic is not None and self.semantic.has_errors)

    @property
    def warnings(self) -> list:
        extra = self.semantic.warnings if self.semantic else []
        return [*self.parse.warnings, *extra]


def analyze(program: ast.Program) -> SemanticResult:
    """Run semantic analysis on an AST."""
    return SemanticAnalyzer().analyze(program)


def check(source: str) -> FrontEndResult:
    """Lex, parse and (if there were no syntax errors) analyse ``source``.

    Semantic analysis is skipped when lexical or syntax errors exist,
    because a partial AST would only produce misleading errors.
    """
    result = parse(source)
    semantic = None if result.has_errors else analyze(result.program)
    return FrontEndResult(result, semantic)

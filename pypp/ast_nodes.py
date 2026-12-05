"""Abstract Syntax Tree (AST) node classes for Python++.

The parser (``pypp.parser``) turns the token list into a tree of these
nodes.  An AST keeps only what later phases need (types, names, operators,
structure) and drops pure punctuation such as ``;`` and ``(``.

Every node records the ``line`` and ``column`` where it starts, so the
semantic analyser (Phase 4) can report errors at the right place.  These
two fields are ignored when two nodes are compared with ``==``, which makes
it easy to compare trees in tests.

Node kinds follow section 28.3 of the language specification v1.1.
``IntToFloat`` conversion nodes are not created by the parser; the
semantic analyser (Phase 4) inserts them wherever an INT value is
implicitly widened to FLOAT.  The semantic analyser also fills in
``inferred_type`` on every expression node (``"INT"``, ``"FLOAT"``,
``"CHAR"``, ``"STRING"``, ``"BOOL"``, ``"VOID"`` or ``"ERROR"``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Union


@dataclass
class Node:
    """Base class of all AST nodes."""

    line: int = field(default=0, kw_only=True, compare=False)
    column: int = field(default=0, kw_only=True, compare=False)
    #: Type computed by the semantic analyser (expressions only).
    inferred_type: Optional[str] = field(default=None, kw_only=True,
                                         compare=False, repr=False)


# ---------------------------------------------------------------------------
# Expressions
# ---------------------------------------------------------------------------

@dataclass
class Literal(Node):
    """A constant: ``42``, ``3.14``, ``'A'``, ``"Hi"``, ``TRUE``.

    ``type_name`` is one of ``INT``, ``FLOAT``, ``CHAR``, ``STRING``,
    ``BOOL``; ``value`` is the matching Python value.
    """

    value: Union[int, float, str, bool]
    type_name: str


@dataclass
class Identifier(Node):
    """Use of a variable or constant name: ``total``."""

    name: str


@dataclass
class Index(Node):
    """Array element: ``marks[i + 1]``."""

    name: str
    index: "Expr"


@dataclass
class Call(Node):
    """Function call: ``add(2, 3)``."""

    name: str
    args: List["Expr"]


@dataclass
class Cast(Node):
    """Explicit conversion: ``INT(x)``, ``FLOAT(x)``, ``CHAR(x)``."""

    target_type: str
    expr: "Expr"


@dataclass
class UnaryOp(Node):
    """``-x``, ``+x`` or ``NOT x`` (``op`` is ``'-'``, ``'+'`` or ``'NOT'``)."""

    op: str
    operand: "Expr"


@dataclass
class BinaryOp(Node):
    """``left op right``.

    ``op`` is one of ``+ - * / %``, ``< <= > >= == !=``, ``AND``, ``OR``.
    """

    op: str
    left: "Expr"
    right: "Expr"


@dataclass
class IntToFloat(Node):
    """Implicit INT -> FLOAT widening, inserted by the semantic analyser
    (spec 19.4).  Later phases translate it to ``t = (float) x``."""

    expr: "Expr"


Expr = Union[Literal, Identifier, Index, Call, Cast, UnaryOp, BinaryOp,
             IntToFloat]
LValue = Union[Identifier, Index]


# ---------------------------------------------------------------------------
# Declarations
# ---------------------------------------------------------------------------

@dataclass
class Declarator(Node):
    """One name inside a declaration.

    ``x``                     -> name only
    ``x = 5``                 -> ``init`` is the expression
    ``a[5]``                  -> ``array_size`` is 5
    ``a[3] = {1, 2, 3}``      -> ``array_size`` 3 and ``array_init`` list
    """

    name: str
    init: Optional[Expr] = None
    array_size: Optional[int] = None
    array_init: Optional[List[Expr]] = None

    @property
    def is_array(self) -> bool:
        return self.array_size is not None


@dataclass
class Declaration(Node):
    """``INT a = 1, b[3];`` or ``CONST FLOAT PI = 3.14;``.

    All declarators share the same ``type_name`` (this is the inherited
    attribute of the L-attributed definition in spec 28.3).
    """

    type_name: str
    declarators: List[Declarator]
    is_const: bool = False


@dataclass
class Param(Node):
    """Function parameter: ``INT a``."""

    type_name: str
    name: str


@dataclass
class Block(Node):
    """``{ statements }`` - also opens a new scope."""

    statements: List["Stmt"]


@dataclass
class FuncDecl(Node):
    """``FUNC INT add(INT a, INT b) { ... }``."""

    return_type: str
    name: str
    params: List[Param]
    body: Block


# ---------------------------------------------------------------------------
# Statements
# ---------------------------------------------------------------------------

@dataclass
class Assign(Node):
    """``target op value;`` where ``op`` is ``= += -= *= /= %=``."""

    target: LValue
    op: str
    value: Expr


@dataclass
class CallStmt(Node):
    """A function call used as a statement: ``greet();``."""

    call: Call


@dataclass
class If(Node):
    """``IF (condition) {..} ELSE ..``.

    ``else_branch`` is ``None``, a :class:`Block` (plain ELSE) or another
    :class:`If` (an ``ELSE IF`` chain).
    """

    condition: Expr
    then_block: Block
    else_branch: Optional[Union[Block, "If"]] = None


@dataclass
class Case(Node):
    """``CASE label: { ... }`` - ``label`` is an INT or CHAR literal."""

    label: Literal
    body: Block


@dataclass
class Switch(Node):
    """``SWITCH (subject) { CASE ... DEFAULT: {...} }``."""

    subject: Expr
    cases: List[Case]
    default: Optional[Block] = None


@dataclass
class For(Node):
    """``FOR (init; condition; update) { body }`` - every part optional.

    ``init`` is a one-declarator :class:`Declaration`, an :class:`Assign`
    or ``None``; ``update`` is an :class:`Assign` or ``None``.
    """

    init: Optional[Union[Declaration, Assign]]
    condition: Optional[Expr]
    update: Optional[Assign]
    body: Block


@dataclass
class While(Node):
    condition: Expr
    body: Block


@dataclass
class DoWhile(Node):
    body: Block
    condition: Expr


@dataclass
class Break(Node):
    pass


@dataclass
class Continue(Node):
    pass


@dataclass
class Return(Node):
    """``RETURN;`` (``value`` is ``None``) or ``RETURN expr;``."""

    value: Optional[Expr] = None


@dataclass
class Input(Node):
    """``INPUT(a, b[2]);``."""

    targets: List[LValue]


@dataclass
class Print(Node):
    """``PRINT(a, " text ", b);`` - ``PRINT();`` has no arguments."""

    args: List[Expr]


Stmt = Union[Declaration, Assign, CallStmt, If, Switch, For, While, DoWhile,
             Break, Continue, Return, Input, Print, Block]


@dataclass
class Program(Node):
    """A whole ``.pypp`` file.

    ``declarations`` holds global variables/constants and functions (the
    part before ``START``); ``main`` holds the statements between
    ``START`` and ``STOP``.
    """

    declarations: List[Union[Declaration, FuncDecl]]
    main: List[Stmt]

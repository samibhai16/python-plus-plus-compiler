"""Symbol table with nested scopes (spec sections 18 and 28.3).

A *symbol* is everything the compiler must remember about a declared
name: what kind of thing it is (variable, constant, array, parameter,
function), its type, where it was declared, and where it will be stored.

Scopes nest exactly like the blocks of the program:

    global (level 0)
    ├── function add       (parameters + top-level body)
    │   └── block          (each { } inside the body)
    └── main               (START ... STOP)
        └── for            (FOR header variable + loop body)

The table works as a **stack of scopes**: entering a block pushes a new
scope, leaving it pops the scope.  Lookup searches the current scope, then
each enclosing scope outward to global (static / lexical scoping).
Every scope ever created is also kept in :attr:`SymbolTable.all_scopes` so
the whole table can be printed after analysis.

Storage: each variable gets an ``offset`` (in bytes) inside its *frame*.
Globals use the global data area; locals of a function or of the main
program use that function's / main's frame.  Sizes follow spec 6.1
(STRING is stored as an 8-byte reference).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

#: Storage size in bytes of each type (spec 6.1).
TYPE_SIZES = {"INT": 4, "FLOAT": 8, "CHAR": 1, "BOOL": 1, "STRING": 8}

VAR, CONST, ARRAY, PARAM, FUNC = "var", "const", "array", "param", "func"


@dataclass
class Symbol:
    """One entry of the symbol table."""

    name: str
    kind: str                       # var | const | array | param | func
    type: str                       # value type / element type / return type
    line: int = 0
    column: int = 0
    scope_level: int = 0
    scope_name: str = ""
    array_size: Optional[int] = None
    param_types: List[str] = field(default_factory=list)
    param_names: List[str] = field(default_factory=list)
    offset: Optional[int] = None    # byte offset inside its frame
    const_value: Any = None         # known value of a CONST (for folding)
    used: bool = False              # read somewhere
    assigned: bool = False          # given a value somewhere

    @property
    def size(self) -> int:
        """Bytes of storage needed (0 for functions)."""
        if self.kind == FUNC:
            return 0
        unit = TYPE_SIZES.get(self.type, 0)
        return unit * self.array_size if self.kind == ARRAY else unit

    def describe_type(self) -> str:
        if self.kind == ARRAY:
            return f"{self.type}[{self.array_size}]"
        if self.kind == FUNC:
            return f"{self.type}({', '.join(self.param_types)})"
        return self.type


@dataclass
class Scope:
    name: str
    level: int
    parent: Optional["Scope"]
    frame: str                       # "global", "main" or a function name
    symbols: Dict[str, Symbol] = field(default_factory=dict)

    def lookup_local(self, name: str) -> Optional[Symbol]:
        return self.symbols.get(name)


class SymbolTable:
    """Stack of scopes plus storage allocation."""

    def __init__(self) -> None:
        self.global_scope = Scope("global", 0, None, "global")
        self.current = self.global_scope
        self.all_scopes: List[Scope] = [self.global_scope]
        self._frame_sizes: Dict[str, int] = {"global": 0}

    # ----- scopes ------------------------------------------------------

    def enter_scope(self, name: str, frame: Optional[str] = None) -> Scope:
        """Push a new scope.  ``frame`` starts a new storage frame."""
        scope = Scope(name, self.current.level + 1, self.current,
                      frame or self.current.frame)
        if frame is not None:
            self._frame_sizes.setdefault(frame, 0)
        self.current = scope
        self.all_scopes.append(scope)
        return scope

    def exit_scope(self) -> Scope:
        """Pop the current scope and return it."""
        scope = self.current
        if scope.parent is None:
            raise RuntimeError("cannot leave the global scope")
        self.current = scope.parent
        return scope

    # ----- symbols ---------------------------------------------------------

    def declare(self, symbol: Symbol) -> Optional[Symbol]:
        """Add ``symbol`` to the current scope.

        Returns the existing symbol (and adds nothing) if the name is
        already declared in this same scope.
        """
        existing = self.current.lookup_local(symbol.name)
        if existing is not None:
            return existing
        symbol.scope_level = self.current.level
        symbol.scope_name = self.current.name
        if symbol.kind != FUNC:
            frame = self.current.frame
            symbol.offset = self._frame_sizes[frame]
            self._frame_sizes[frame] += symbol.size
        self.current.symbols[symbol.name] = symbol
        return None

    def lookup(self, name: str) -> Optional[Symbol]:
        """Find ``name`` in the current scope or any enclosing scope."""
        scope: Optional[Scope] = self.current
        while scope is not None:
            symbol = scope.lookup_local(name)
            if symbol is not None:
                return symbol
            scope = scope.parent
        return None

    def lookup_outer(self, name: str) -> Optional[Symbol]:
        """Find ``name`` in an enclosing scope (not the current one)."""
        scope = self.current.parent
        while scope is not None:
            symbol = scope.lookup_local(name)
            if symbol is not None:
                return symbol
            scope = scope.parent
        return None

    def frame_size(self, frame: str) -> int:
        return self._frame_sizes.get(frame, 0)

    # ----- display -------------------------------------------------------

    def format(self) -> str:
        """All scopes and their symbols as readable tables."""
        lines: List[str] = []
        for scope in self.all_scopes:
            indent = "  " * scope.level
            lines.append(f"{indent}Scope '{scope.name}' (level {scope.level}, "
                         f"frame {scope.frame})")
            if not scope.symbols:
                lines.append(f"{indent}  (no symbols)")
                continue
            header = (f"{'NAME':<14}{'KIND':<7}{'TYPE':<24}{'OFFSET':>6}"
                      f"{'SIZE':>6}  LINE")
            lines.append(indent + "  " + header)
            for sym in scope.symbols.values():
                offset = "-" if sym.offset is None else str(sym.offset)
                lines.append(
                    f"{indent}  {sym.name:<14}{sym.kind:<7}"
                    f"{sym.describe_type():<24}{offset:>6}{sym.size:>6}  "
                    f"{sym.line}")
        frames = ", ".join(f"{name}={size} bytes"
                           for name, size in self._frame_sizes.items())
        lines.append(f"Frame sizes: {frames}")
        return "\n".join(lines)

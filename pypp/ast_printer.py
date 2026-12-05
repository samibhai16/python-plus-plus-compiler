"""Readable text output for ASTs.

* :func:`format_ast` draws the whole tree with box-drawing lines, for
  example::

      Program
      └─ main
         └─ Print @3:5
            └─ args
               └─ Literal STRING "Hello, World!" @3:11

* :func:`format_expr` prints an expression with **every** operation in
  parentheses, e.g. ``a + b * c`` -> ``(a + (b * c))``.  This shows exactly
  how precedence and associativity were applied, and the tests use it.
"""

from __future__ import annotations

from dataclasses import fields
from typing import Any, List

from . import ast_nodes as ast

#: Node fields that are bookkeeping, not tree content.
_META_FIELDS = frozenset({"line", "column", "inferred_type"})

_REVERSE_ESCAPES = {
    "\n": "\\n", "\t": "\\t", "\r": "\\r", "\0": "\\0", "\\": "\\\\",
}


def _quote(text: str, quote: str) -> str:
    out = []
    for ch in text:
        if ch in _REVERSE_ESCAPES:
            out.append(_REVERSE_ESCAPES[ch])
        elif ch == quote:
            out.append("\\" + ch)
        else:
            out.append(ch)
    return quote + "".join(out) + quote


def format_literal(node: ast.Literal) -> str:
    """Write a literal back in Python++ source form."""
    if node.type_name == "BOOL":
        return "TRUE" if node.value else "FALSE"
    if node.type_name == "CHAR":
        return _quote(str(node.value), "'")
    if node.type_name == "STRING":
        return _quote(str(node.value), '"')
    return repr(node.value)


def format_expr(node: ast.Node) -> str:
    """Fully parenthesised text of an expression."""
    if isinstance(node, ast.Literal):
        return format_literal(node)
    if isinstance(node, ast.Identifier):
        return node.name
    if isinstance(node, ast.Index):
        return f"{node.name}[{format_expr(node.index)}]"
    if isinstance(node, ast.Call):
        return f"{node.name}({', '.join(format_expr(a) for a in node.args)})"
    if isinstance(node, ast.Cast):
        return f"{node.target_type}({format_expr(node.expr)})"
    if isinstance(node, ast.UnaryOp):
        if node.op == "NOT":
            return f"(NOT {format_expr(node.operand)})"
        return f"({node.op}{format_expr(node.operand)})"
    if isinstance(node, ast.BinaryOp):
        return (f"({format_expr(node.left)} {node.op} "
                f"{format_expr(node.right)})")
    if isinstance(node, ast.IntToFloat):
        return f"IntToFloat({format_expr(node.expr)})"
    raise TypeError(f"not an expression node: {type(node).__name__}")


def _is_child(value: Any) -> bool:
    if isinstance(value, ast.Node):
        return True
    return isinstance(value, list) and any(isinstance(v, ast.Node)
                                           for v in value)


def _label(node: ast.Node) -> str:
    name = type(node).__name__
    if isinstance(node, ast.Literal):
        text = f"Literal {node.type_name} {format_literal(node)}"
    elif isinstance(node, ast.Identifier):
        text = f"Identifier {node.name}"
    else:
        parts = [name]
        for f in fields(node):
            if f.name in _META_FIELDS:
                continue
            value = getattr(node, f.name)
            if _is_child(value) or value is None or value is False:
                continue
            if isinstance(value, list):        # e.g. empty list
                continue
            parts.append(f"{f.name}={value!r}" if isinstance(value, str)
                         else f"{f.name}={value}")
        text = " ".join(parts)
    if node.inferred_type is not None:          # filled in by Phase 4
        text += f" : {node.inferred_type}"
    return f"{text} @{node.line}:{node.column}"


def format_ast(node: ast.Node) -> str:
    """Draw the AST rooted at ``node`` as an indented tree."""
    lines: List[str] = [_label(node)]
    _add_children(node, "", lines)
    return "\n".join(lines)


def _add_children(node: ast.Node, prefix: str, lines: List[str]) -> None:
    children = []
    for f in fields(node):
        if f.name in _META_FIELDS:
            continue
        value = getattr(node, f.name)
        if _is_child(value):
            children.append((f.name, value))
    for i, (field_name, value) in enumerate(children):
        last = i == len(children) - 1
        branch = "└─ " if last else "├─ "
        extension = "   " if last else "│  "
        if isinstance(value, ast.Node):
            lines.append(f"{prefix}{branch}{field_name}: {_label(value)}")
            _add_children(value, prefix + extension, lines)
        else:
            lines.append(f"{prefix}{branch}{field_name}")
            items = [v for v in value if isinstance(v, ast.Node)]
            for j, item in enumerate(items):
                item_last = j == len(items) - 1
                item_branch = "└─ " if item_last else "├─ "
                item_ext = "   " if item_last else "│  "
                lines.append(f"{prefix}{extension}{item_branch}"
                             f"{_label(item)}")
                _add_children(item, prefix + extension + item_ext, lines)

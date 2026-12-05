"""Translate the typed AST into three-address code (Phase 5).

The generator is a syntax-directed translation (SDT) over the AST produced
by Phases 3-4.  Every AST node kind has a translation scheme; the most
important ones (spec 28.4) are:

Expressions - a fresh temporary holds each intermediate result::

    a + b * c      =>   t1 = b * c
                        t2 = a + t1

Boolean conditions - *jumping code* with short-circuit evaluation.  A
condition is translated together with two labels (where to go when it is
TRUE / FALSE); ``FALL`` means "just continue with the next instruction"::

    IF (a < b AND c) {..}   =>   if a >= b goto Lelse
                                 ifFalse c goto Lelse
                                 ...then part...
                            Lelse:

Loops - FOR (spec 13.1)::

        init
    Ltest:   if NOT cond goto Lexit
        body                       (CONTINUE -> Lupdate, BREAK -> Lexit)
    Lupdate: update
        goto Ltest
    Lexit:

Other details:

* Every variable gets a unique TAC name inside its function: a local that
  shadows a global or another local of the same function is renamed
  (``x``, ``x_1``, ``x_2`` ...), so later phases never confuse them.
* Declarations always assign a value (the initialiser or the type's
  default), so every variable has a defined value (spec 10.1, rule 4).
* Global variables are initialised at the start of the main program.
* Array indices are element numbers; the target-code generator scales
  them by the element size.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Set

from . import ast_nodes as ast
from .tac import (MAIN, NEGATED_RELOP, RELOP_OF_SYMBOL, Const, Instr,
                  Operand, TACFunction, TACProgram, Var, VarInfo,
                  default_const)

FALL = None          # "fall through" label for jumping code

_ARITH = {"+": "add", "-": "sub", "*": "mul", "/": "div", "%": "mod"}


class TACGenerator:
    """Generates a :class:`TACProgram` from a semantically checked AST."""

    def __init__(self) -> None:
        self.program = TACProgram()
        self._label_count = 0
        self._func: Optional[TACFunction] = None
        self._temp_count = 0
        self._scopes: List[Dict[str, Var]] = []
        self._used_names: Set[str] = set()
        self._loops: List[tuple] = []            # (continue_label, break)
        self._globals: Dict[str, Var] = {}
        self._functions: Dict[str, ast.FuncDecl] = {}
        self._line = 0

    # ===== entry point ==================================================

    def generate(self, program: ast.Program) -> TACProgram:
        for decl in program.declarations:
            if isinstance(decl, ast.FuncDecl):
                self._functions[decl.name] = decl
            else:
                for d in decl.declarators:
                    var = Var(d.name, decl.type_name)
                    self._globals[d.name] = var
                    self.program.globals[d.name] = VarInfo(
                        decl.type_name, d.array_size if d.is_array else None)
        # Functions first (in source order), then the main program.
        global_scope = dict(self._globals)
        for decl in program.declarations:
            if isinstance(decl, ast.FuncDecl):
                self._function(decl, global_scope)
        self._main(program)
        return self.program

    def _start_function(self, func: TACFunction) -> None:
        self._func = func
        self._temp_count = 0
        self._used_names = set(self._globals) | set(self._functions)
        self._loops = []
        self.program.functions.append(func)

    def _function(self, decl: ast.FuncDecl, global_scope) -> None:
        func = TACFunction(decl.name, decl.return_type)
        self._start_function(func)
        # The semantic analyser already rejected uses of globals declared
        # after the function, so exposing all globals here is safe.
        self._scopes = [dict(global_scope), {}]
        for p in decl.params:
            var = self._new_variable(p.name, p.type_name)
            func.params.append(var)
            del func.locals[var.name]          # params are not locals
        self._statements(decl.body.statements)
        if not func.code or func.code[-1].op != "return":
            self._emit("return", line=decl.line)
        self._scopes = []

    def _main(self, program: ast.Program) -> None:
        func = TACFunction(MAIN, "VOID")
        self._start_function(func)
        self._scopes = [dict(self._globals), {}]
        # Global initialisation runs first, in declaration order.
        for decl in program.declarations:
            if isinstance(decl, ast.Declaration):
                for d in decl.declarators:
                    self._init_declarator(self._globals[d.name], d,
                                          decl.type_name)
        self._statements(program.main)

    # ===== helpers =======================================================

    def _emit(self, op: str, arg1=None, arg2=None, result=None, type=None,
              relop=None, line: Optional[int] = None) -> Instr:
        instr = Instr(op, arg1, arg2, result, type, relop,
                      self._line if line is None else line)
        self._func.code.append(instr)
        return instr

    def _new_temp(self, type_name: str) -> Var:
        self._temp_count += 1
        return Var(f"t{self._temp_count}", type_name, temp=True)

    def _new_label(self) -> str:
        self._label_count += 1
        return f"L{self._label_count}"

    def _label(self, name: str) -> None:
        self._emit("label", result=name)

    def _new_variable(self, name: str, type_name: str,
                      size: Optional[int] = None) -> Var:
        """Declare a source variable in the current scope (unique name)."""
        unique, n = name, 0
        while unique in self._used_names:
            n += 1
            unique = f"{name}_{n}"
        self._used_names.add(unique)
        var = Var(unique, type_name)
        self._scopes[-1][name] = var
        self._func.locals[unique] = VarInfo(type_name, size)
        return var

    def _lookup(self, name: str) -> Var:
        for scope in reversed(self._scopes):
            if name in scope:
                return scope[name]
        raise KeyError(f"internal error: '{name}' not found")

    def _push_scope(self) -> None:
        self._scopes.append({})

    def _pop_scope(self) -> None:
        self._scopes.pop()

    # ===== statements ===================================================

    def _statements(self, statements: List[ast.Node]) -> None:
        for statement in statements:
            self._statement(statement)

    def _block(self, block: ast.Block) -> None:
        self._push_scope()
        self._statements(block.statements)
        self._pop_scope()

    def _statement(self, node: ast.Node) -> None:
        self._line = node.line
        method = getattr(self, f"_stmt_{type(node).__name__}")
        method(node)

    def _stmt_Declaration(self, node: ast.Declaration) -> None:
        for d in node.declarators:
            self._line = d.line
            # Evaluate the initialiser BEFORE declaring the name, so
            # 'INT x = x;' uses the outer x (as in the semantic analyser).
            init = None
            if not d.is_array and d.init is not None:
                init = self._expr(d.init)
            var = self._new_variable(d.name, node.type_name,
                                     d.array_size if d.is_array else None)
            self._init_declarator(var, d, node.type_name, init)

    def _init_declarator(self, var: Var, d: ast.Declarator, type_name: str,
                         init: Optional[Operand] = None) -> None:
        self._line = d.line
        if d.is_array:
            values = [self._expr(e) for e in (d.array_init or [])]
            for i in range(d.array_size):
                value = values[i] if i < len(values) \
                    else default_const(type_name)
                self._emit("store", Const(i, "INT"), value, var,
                           type=type_name)
            return
        if init is None:
            init = self._expr(d.init) if d.init is not None \
                else default_const(type_name)
        self._emit("copy", init, result=var, type=type_name)

    def _stmt_Assign(self, node: ast.Assign) -> None:
        target = node.target
        if isinstance(target, ast.Index):
            array = self._lookup(target.name)
            index = self._expr(target.index)
            if node.op == "=":
                value = self._expr(node.value)
            else:
                old = self._new_temp(array.type)
                self._emit("load", array, index, old, type=array.type)
                value = self._combine(node.op[0], old, node.value,
                                      array.type)
            self._emit("store", index, value, array, type=array.type)
            return
        var = self._lookup(target.name)
        if node.op == "=":
            value = self._expr(node.value)
        else:
            value = self._combine(node.op[0], var, node.value, var.type)
        self._emit("copy", value, result=var, type=var.type)

    def _combine(self, op: str, left: Operand, right_expr: ast.Node,
                 type_name: str) -> Var:
        """``left op right`` for compound assignment (x op= e)."""
        right = self._expr(right_expr)
        result = self._new_temp(type_name)
        if op == "+" and type_name == "STRING":
            self._emit("concat", left, right, result, type="STRING")
        else:
            self._emit(_ARITH[op], left, right, result, type=type_name)
        return result

    def _stmt_CallStmt(self, node: ast.CallStmt) -> None:
        self._call(node.call, want_result=False)

    def _stmt_If(self, node: ast.If) -> None:
        after_then = self._new_label()
        self._cond(node.condition, FALL, after_then)
        self._block(node.then_block)
        if node.else_branch is None:
            self._label(after_then)
            return
        end = self._new_label()
        self._emit("goto", result=end)
        self._label(after_then)
        if isinstance(node.else_branch, ast.If):
            self._statement(node.else_branch)
        else:
            self._block(node.else_branch)
        self._label(end)

    def _stmt_While(self, node: ast.While) -> None:
        test, exit_ = self._new_label(), self._new_label()
        self._label(test)
        self._cond(node.condition, FALL, exit_)
        self._loops.append((test, exit_))
        self._block(node.body)
        self._loops.pop()
        self._emit("goto", result=test)
        self._label(exit_)

    def _stmt_DoWhile(self, node: ast.DoWhile) -> None:
        body, test, exit_ = (self._new_label(), self._new_label(),
                             self._new_label())
        self._label(body)
        self._loops.append((test, exit_))
        self._block(node.body)
        self._loops.pop()
        self._label(test)
        self._line = node.condition.line
        self._cond(node.condition, body, FALL)
        self._label(exit_)

    def _stmt_For(self, node: ast.For) -> None:
        test, update, exit_ = (self._new_label(), self._new_label(),
                               self._new_label())
        self._push_scope()                         # FOR header scope
        if node.init is not None:
            self._statement(node.init)
        self._label(test)
        if node.condition is not None:
            self._line = node.condition.line
            self._cond(node.condition, FALL, exit_)
        self._loops.append((update, exit_))
        self._statements(node.body.statements)     # same scope as header
        self._loops.pop()
        self._label(update)
        if node.update is not None:
            self._statement(node.update)
        self._emit("goto", result=test)
        self._label(exit_)
        self._pop_scope()

    def _stmt_Switch(self, node: ast.Switch) -> None:
        subject = self._expr(node.subject)
        if isinstance(subject, Var) and not subject.temp:
            # Copy so that the case bodies cannot change the tested value.
            copy = self._new_temp(subject.type)
            self._emit("copy", subject, result=copy, type=subject.type)
            subject = copy
        end = self._new_label()
        case_labels = [self._new_label() for _ in node.cases]
        default = self._new_label() if node.default is not None else end
        for case, label in zip(node.cases, case_labels):
            self._emit("ifrel", subject,
                       Const(case.label.value, case.label.type_name), label,
                       relop="eq", line=case.line)
        self._emit("goto", result=default)
        self._loops.append((self._continue_label(), end))  # BREAK -> end
        for case, label in zip(node.cases, case_labels):
            self._label(label)
            self._block(case.body)
            self._emit("goto", result=end)           # no fall-through
        if node.default is not None:
            self._label(default)
            self._block(node.default)
        self._loops.pop()
        self._label(end)

    def _continue_label(self) -> Optional[str]:
        """CONTINUE inside a SWITCH goes to the enclosing loop."""
        for cont, _ in reversed(self._loops):
            if cont is not None:
                return cont
        return None

    def _stmt_Break(self, node: ast.Break) -> None:
        self._emit("goto", result=self._loops[-1][1])

    def _stmt_Continue(self, node: ast.Continue) -> None:
        self._emit("goto", result=self._continue_label())

    def _stmt_Return(self, node: ast.Return) -> None:
        value = self._expr(node.value) if node.value is not None else None
        self._emit("return", value,
                   type=self._func.return_type if value is not None else None)

    def _stmt_Input(self, node: ast.Input) -> None:
        for target in node.targets:
            if isinstance(target, ast.Identifier):
                var = self._lookup(target.name)
                self._emit("read", result=var, type=var.type)
            else:
                array = self._lookup(target.name)
                index = self._expr(target.index)
                temp = self._new_temp(array.type)
                self._emit("read", result=temp, type=array.type)
                self._emit("store", index, temp, array, type=array.type)

    def _stmt_Print(self, node: ast.Print) -> None:
        for arg in node.args:
            value = self._expr(arg)
            self._emit("print", value, type=arg.inferred_type)
        self._emit("println")

    def _stmt_Block(self, node: ast.Block) -> None:
        self._block(node)

    # ===== expressions ==================================================

    def _expr(self, node: ast.Node) -> Operand:
        """Generate code for an expression; return where its value is."""
        if isinstance(node, ast.Literal):
            return Const(node.value, node.type_name)
        if isinstance(node, ast.Identifier):
            return self._lookup(node.name)
        if isinstance(node, ast.Index):
            array = self._lookup(node.name)
            index = self._expr(node.index)
            temp = self._new_temp(array.type)
            self._emit("load", array, index, temp, type=array.type)
            return temp
        if isinstance(node, ast.Call):
            return self._call(node, want_result=True)
        if isinstance(node, ast.IntToFloat):
            value = self._expr(node.expr)
            temp = self._new_temp("FLOAT")
            self._emit("itof", value, result=temp, type="FLOAT")
            return temp
        if isinstance(node, ast.Cast):
            return self._cast(node)
        if isinstance(node, ast.UnaryOp):
            return self._unary(node)
        if isinstance(node, ast.BinaryOp):
            return self._binary(node)
        raise TypeError(f"cannot translate {type(node).__name__}")

    def _call(self, node: ast.Call, want_result: bool) -> Optional[Var]:
        # Evaluate all arguments first (left to right), then pass them.
        args = [self._expr(arg) for arg in node.args]
        for arg in args:
            self._emit("param", arg, type=arg.type)
        return_type = self._functions[node.name].return_type
        result = None
        if want_result and return_type != "VOID":
            result = self._new_temp(return_type)
        self._emit("call", node.name, len(args), result, type=return_type)
        return result

    def _cast(self, node: ast.Cast) -> Operand:
        value = self._expr(node.expr)
        source, target = node.expr.inferred_type, node.target_type
        if source == target:
            return value
        op = {("FLOAT", "INT"): "ftoi", ("CHAR", "INT"): "ctoi",
              ("BOOL", "INT"): "btoi", ("INT", "FLOAT"): "itof",
              ("INT", "CHAR"): "itoc"}[(source, target)]
        temp = self._new_temp(target)
        self._emit(op, value, result=temp, type=target)
        return temp

    def _unary(self, node: ast.UnaryOp) -> Operand:
        if node.op == "+":
            return self._expr(node.operand)
        value = self._expr(node.operand)
        temp = self._new_temp(node.inferred_type)
        self._emit("neg" if node.op == "-" else "not", value, result=temp,
                   type=node.inferred_type)
        return temp

    def _binary(self, node: ast.BinaryOp) -> Operand:
        if node.op in ("AND", "OR"):
            return self._bool_value(node)
        left = self._expr(node.left)
        right = self._expr(node.right)
        temp = self._new_temp(node.inferred_type)
        if node.op in _ARITH:
            op = "concat" if node.inferred_type == "STRING" \
                else _ARITH[node.op]
            self._emit(op, left, right, temp, type=node.inferred_type)
        else:
            self._emit(RELOP_OF_SYMBOL[node.op], left, right, temp,
                       type=node.left.inferred_type)
        return temp

    def _bool_value(self, node: ast.Node) -> Var:
        """Value of AND / OR via jumping code (short-circuit)."""
        temp = self._new_temp("BOOL")
        false_label, end = self._new_label(), self._new_label()
        self._cond(node, FALL, false_label)
        self._emit("copy", Const(True, "BOOL"), result=temp, type="BOOL")
        self._emit("goto", result=end)
        self._label(false_label)
        self._emit("copy", Const(False, "BOOL"), result=temp, type="BOOL")
        self._label(end)
        return temp

    # ===== jumping code for conditions =================================

    def _cond(self, node: ast.Node, true: Optional[str],
              false: Optional[str]) -> None:
        """Jump to ``true`` if ``node`` is TRUE, to ``false`` otherwise.

        One of the two labels may be ``FALL`` (continue in sequence).
        """
        if isinstance(node, ast.BinaryOp) and node.op == "AND":
            if false is FALL:
                skip = self._new_label()
                self._cond(node.left, FALL, skip)
                self._cond(node.right, true, FALL)
                self._label(skip)
            else:
                self._cond(node.left, FALL, false)
                self._cond(node.right, true, false)
            return
        if isinstance(node, ast.BinaryOp) and node.op == "OR":
            if true is FALL:
                skip = self._new_label()
                self._cond(node.left, skip, FALL)
                self._cond(node.right, FALL, false)
                self._label(skip)
            else:
                self._cond(node.left, true, FALL)
                self._cond(node.right, true, false)
            return
        if isinstance(node, ast.UnaryOp) and node.op == "NOT":
            self._cond(node.operand, false, true)
            return
        if isinstance(node, ast.Literal):            # TRUE / FALSE
            target = true if node.value else false
            if target is not FALL:
                self._emit("goto", result=target)
            return
        if isinstance(node, ast.BinaryOp) and node.op in RELOP_OF_SYMBOL:
            left = self._expr(node.left)
            right = self._expr(node.right)
            relop = RELOP_OF_SYMBOL[node.op]
            if true is not FALL:
                self._emit("ifrel", left, right, true, relop=relop)
                if false is not FALL:
                    self._emit("goto", result=false)
            elif false is not FALL:
                self._emit("ifrel", left, right, false,
                           relop=NEGATED_RELOP[relop])
            return
        # Any other BOOL value: variable, array element, call ...
        value = self._expr(node)
        if true is not FALL:
            self._emit("iftrue", value, result=true)
            if false is not FALL:
                self._emit("goto", result=false)
        elif false is not FALL:
            self._emit("iffalse", value, result=false)


def generate_tac(program: ast.Program) -> TACProgram:
    """Translate a semantically valid AST into TAC."""
    return TACGenerator().generate(program)

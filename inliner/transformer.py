from enum import Flag, auto
from typing import Type, Callable
from itertools import chain
from copy import deepcopy, copy
from collections import deque
from dataclasses import dataclass, field
import ast


class FuncFlags(Flag):
    SINGLE_STMT = auto()
    CONSTANT = auto()
    """All execution paths of the function return a literal"""
    PARAMS = auto()
    """Present if the function has any parameters"""
    SINGLE_RETURN = auto()
    GENERATOR = auto()
    BRANCH_RETURNS = auto()
    """Present if returns exist on multiple execution paths (e.g. `return` in an `if` stmt or `for`
    loop)"""


@dataclass
class CallFinder(ast.NodeVisitor):
    all_inline_funcs: dict[str, ast.FunctionDef]
    found_in_expr: bool = False
    found_calls: deque[str] = field(default_factory=deque)

    def visit_Call(self, node: ast.Call):
        if isinstance(node.func, ast.Name) and node.func.id in self.all_inline_funcs:
            # print(f"found inlinable call: {node.func.id}\n---\n")
            self.found_in_expr = True
            self.found_calls.appendleft(node.func.id)

    def clear(self):
        self.found_in_expr = False
        self.found_calls.clear()


@dataclass
class ReturnRemapper(ast.NodeTransformer):
    temp_name: str

    def visit_Return(self, node: ast.Return):
        if node.value is None:
            return [
                ast.Assign([ast.Name(self.temp_name, ast.Store())], ast.Name("None")),
                ast.Break(),
            ]
        else:
            return [
                ast.Assign([ast.Name(self.temp_name, ast.Store())], node.value),
                ast.Break(),
            ]


class ParamReplacer(ast.NodeTransformer):
    def __init__(self, param_mapping):
        self.mapping = param_mapping

    def visit_Name(self, node):
        return self.mapping.get(node.id, node) or node


class VarRenamer(ast.NodeTransformer):
    def __init__(self, locals: set[str]):
        self.locals = locals

    def visit_Name(self, node: ast.Name):
        if node.id in self.locals:
            node.id = f"__inline_var_{node.id}"

        return node


class AssignFinder(ast.NodeVisitor):
    def __init__(self, args: ast.arguments):
        # lol
        self.args = set(arg.arg for arg in args.args)
        self.assigned_to = set()

    def visit_Assign(self, node: ast.Assign):
        for target in node.targets:
            if target is ast.Name and target.id in self.args:
                self.assigned_to.add(target.id)

    def visit_AnnAssign(self, node: ast.AnnAssign):
        target = node.target
        if target is ast.Name and target.id in self.args:
            self.assigned_to.add(target.id)


@dataclass
class FuncAnalysis(ast.NodeVisitor):
    fn_args: list[str]
    return_count: int = 0
    branch_returns: bool = False
    one_liner: bool = False
    param_assigns: list[str] = field(default_factory=list)
    invalid_statement: bool = False
    tags: FuncFlags = FuncFlags(0)

    def __init__(self, node: ast.FunctionDef):
        args = node.args

        self.fn_args = [x.arg for x in chain(args.args, args.kwonlyargs, args.posonlyargs)]
        if args.kwarg is not None:
            self.fn_args.append(args.kwarg.arg)

        if args.vararg is not None:
            self.fn_args.append(args.vararg.arg)

        self.return_count = 0
        self.branch_returns = False
        self.param_assigns = []
        if len(node.body) == 1:
            self.tags |= FuncFlags.SINGLE_STMT
        self.visit(node)
        if self.return_count == 1:
            self.tags |= FuncFlags.SINGLE_RETURN

    def visit_Yield(self, node: ast.Yield):
        self.tags |= FuncFlags.GENERATOR

    def visit_YieldFrom(self, node: ast.YieldFrom):
        self.tags |= FuncFlags.GENERATOR

    def visit_Return(self, node: ast.Return):
        self.return_count += 1

    def visit_If(self, node: ast.If):
        if not self.branch_returns:
            for c in ast.walk(node):
                if c is ast.Return:
                    self.tags |= FuncFlags.BRANCH_RETURNS

    def visit_For(self, node: ast.For):
        if not self.branch_returns:
            for c in ast.walk(node):
                if c is ast.Return:
                    self.tags |= FuncFlags.BRANCH_RETURNS

    def visit_While(self, node: ast.While):
        if not self.branch_returns:
            for c in ast.walk(node):
                if c is ast.Return:
                    self.tags |= FuncFlags.BRANCH_RETURNS

    def visit_Name(self, node: ast.Name):
        if isinstance(node.ctx, ast.Store) and node.id in self.fn_args:
            self.param_assigns.append(node.id)


class FunctionInliner(ast.NodeTransformer):
    def __init__(self, functions_to_inline: dict[str, ast.FunctionDef], funcs_to_ignore: set[str]):
        self.inline_funcs = functions_to_inline
        self.funcs_to_ignore = funcs_to_ignore
        self.func_analysis = {k: FuncAnalysis(v) for k, v in functions_to_inline.items()}
        self.var_count = 0

    def visit_Module(self, node: ast.Module):
        self.handle_body(node.body)
        return ast.fix_missing_locations(node)

    def handle_body(self, body: list[ast.stmt], clear_var_count: bool = True):
        """RECURSIVE"""
        i = 0
        finder = CallFinder(self.inline_funcs)

        while i < len(body):
            if clear_var_count:
                self.var_count = 0
            finder.clear()

            stmt = body[i]

            i = _HANDLE_BODY_DISPATCH[stmt.__class__](self, stmt, body, i, finder)

    def handle_expression(
        self,
        expr: ast.expr,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ) -> int:
        """RECURSIVE

        `parent_*` fields allow us to modify the AST nodes in-place without having to return
        anything (very cool python, thanks). We do have to return the statement index though
        """
        # The moment `found_calls` is empty, the function returns. If `found_calls` isn't empty,
        # we know that there's still a call to inline deeper in the expression, so we keep pushing
        # statements into the tree.
        if len(found_calls) == 0:
            return stmt_idx

        # attribute access (`.__class__`) is a little faster than calling `type()`
        return _HANDLE_EXPR_DISPATCH[expr.__class__](
            self,
            expr,
            parent,
            parent_field,
            parent_idx,
            body,
            found_calls,
            stmt_idx,
        )

    def insert_fn(self, to_inline: ast.Call, body: list[ast.stmt], i: int) -> tuple[int, ast.expr]:
        analysis = self.func_analysis[to_inline.func.id]

        # print(analysis)

        func = deepcopy(self.inline_funcs[to_inline.func.id])
        # func = VarRenamer(analysis.fn_args).visit(func)
        self.rename_locals(func, analysis.fn_args)

        if len(to_inline.args) != 0:
            arg_mapping = self.map_params_to_objects(
                func,
                to_inline,
                analysis.param_assigns,
            )

            for param in analysis.param_assigns:
                param_remap = f"__inline_param_{param}"
                body.insert(
                    i,
                    ast.Assign(
                        [ast.Name(param_remap, ast.Store())],
                        ast.Name(arg_mapping[param_remap], ast.Load()),
                    ),
                )
                i += 1

            func = ParamReplacer(arg_mapping).visit(func)

        # if we only have 1 known return point, we can just copy-paste the return
        # expression into the call-site, saving a few NOPs and assignments
        if analysis.return_count == 1 and not analysis.branch_returns:
            ret_value = None
            for line in func.body:
                match line:
                    case ast.Return(value):
                        ret_value = value
                    case _:
                        body.insert(i, line)
                        i += 1
        else:
            body.insert(
                i,
                ReturnRemapper("__inline_res").visit(
                    ast.While(
                        ast.Constant(True),
                        func.body,
                    )
                ),
            )

            i += 1

            ret_value = ast.Name("__inline_res")

        return (i, ret_value)  # ty:ignore[invalid-return-type]

    def map_params_to_objects(
        self,
        inline_func: ast.FunctionDef,
        call_object: ast.Call,
        param_assigns: list[str],
    ):
        """
        target_node is some AST object, could be the return value of a function we are inlining.
        We need to inspect its parameters and create a dictionary then use ParamReplacer to replace
        all instances of those parameters with the local references to the objects being passed in
        """

        args = inline_func.args

        default_offset = len(args.args) - len(args.defaults)

        arg_mapping = {}
        for idx, arg in enumerate(arg for arg in args.args if not arg.arg == "self"):
            key = arg.arg
            remap = key in param_assigns
            # print(f"{key=}, {remap=}")

            arg_mapping[key] = None
            if idx >= default_offset:
                val: ast.expr = args.defaults[idx - default_offset]
                if remap and isinstance(val, ast.Name):
                    old_name = val.id
                    val.id = f"__inline_param_{key}"
                    arg_mapping[val.id] = old_name

                arg_mapping[key] = val

            if len(call_object.args) > idx:
                val: ast.expr = call_object.args[idx]
                # print(f"{val=}")
                if remap and isinstance(val, ast.Name):
                    old_name = val.id
                    val.id = f"__inline_param_{key}"
                    arg_mapping[val.id] = old_name
                arg_mapping[key] = val

        for keyword in call_object.keywords:
            arg_mapping[keyword.arg] = keyword.value

        # lmao
        if any(arg for arg in args.args if arg.arg == "self"):
            # Ok, get the name of "self" (the instance of the class we are using)
            new_mapping = {"self": call_object.func.value}
            new_mapping.update(arg_mapping)
            arg_mapping = new_mapping

        # print(f"{arg_mapping=}")

        return arg_mapping

    def rename_locals(self, func: ast.FunctionDef, args: list[str]):
        locals = set()
        non_locals = set()

        for stmt in func.body:
            match stmt:
                case ast.Global(names) | ast.Nonlocal(names):
                    for name in names:
                        non_locals.add(name)
                        locals.discard(name)
                case ast.Assign(targets, _, _):
                    for t in targets:
                        match t:
                            case ast.Name(id, _):
                                if id not in non_locals and id not in args:
                                    locals.add(id)

            VarRenamer(locals).visit(stmt)

    # woo i love dictionary dispatch!
    # definitely not super fucking annoying to write or anything, even with multicursor!
    # boy i sure am glad @singledispatch is slow as fuck and match statements compile to if/elif!

    # ------------------------------------------------------------------------ #
    #                                STATEMENTS                                #
    # ------------------------------------------------------------------------ #

    def _default_body(
        self, stmt: ast.FunctionDef, body: list[ast.stmt], i: int, finder: CallFinder
    ) -> int:
        return i + 1

    def _functiondef(
        self, stmt: ast.FunctionDef, body: list[ast.stmt], i: int, finder: CallFinder
    ) -> int:
        if stmt.name not in self.funcs_to_ignore:
            self.handle_body(stmt.body)

        return i + 1

    _asyncfunctiondef = _functiondef

    def _classdef(
        self, stmt: ast.ClassDef, body: list[ast.stmt], i: int, finder: CallFinder
    ) -> int:
        self.handle_body(stmt.body)
        return i + 1

    def _return(self, stmt: ast.Return, body: list[ast.stmt], i: int, finder: CallFinder) -> int:
        if stmt.value is None:
            return i + 1

        finder.visit(stmt.value)
        if finder.found_in_expr:
            i = self.handle_expression(
                stmt.value,
                body[i],
                "value",
                None,
                body,
                finder.found_calls,
                i,
            )

        return i + 1

    def _delete(self, stmt: ast.Delete, body: list[ast.stmt], i: int, finder: CallFinder) -> int:
        for t_idx, t in enumerate(stmt.targets):
            finder.visit(t)
            if finder.found_in_expr:
                i = self.handle_expression(
                    t,
                    body[i],
                    "targets",
                    t_idx,
                    body,
                    finder.found_calls,
                    i,
                )

                finder.clear()

        return i + 1

    def _assign(self, stmt: ast.Assign, body: list[ast.stmt], i: int, finder: CallFinder) -> int:
        for t_idx, t in enumerate(stmt.targets):
            finder.visit(t)
            if finder.found_in_expr:
                i = self.handle_expression(
                    t,
                    body[i],
                    "targets",
                    t_idx,
                    body,
                    finder.found_calls,
                    i,
                )
                finder.clear()

        finder.visit(stmt.value)
        if finder.found_in_expr:
            i = self.handle_expression(
                stmt.value,
                body[i],
                "value",
                None,
                body,
                finder.found_calls,
                i,
            )

        return i + 1

    def _typealias(
        self, stmt: ast.TypeAlias, body: list[ast.stmt], i: int, finder: CallFinder
    ) -> int:
        # for some reason the value is a proper expressions. It's unlikely these will be
        # used, but i guess for constants it makes sense.
        # afaik the name can only be expr.Name which just holds a str, so it shouldn't be necessary
        # to check that

        finder.visit(stmt.value)
        if finder.found_in_expr:
            i = self.handle_expression(
                stmt.value,
                body[i],
                "value",
                None,
                body,
                finder.found_calls,
                i,
            )

        return i + 1

    def _augassign(
        self, stmt: ast.AugAssign, body: list[ast.stmt], i: int, finder: CallFinder
    ) -> int:
        finder.visit(stmt.target)
        if finder.found_in_expr:
            i = self.handle_expression(
                stmt.target, body[i], "target", None, body, finder.found_calls, i
            )

        finder.visit(stmt.value)
        if finder.found_in_expr:
            i = self.handle_expression(
                stmt.value,
                body[i],
                "value",
                None,
                body,
                finder.found_calls,
                i,
            )

        return i + 1

    _annassign = _augassign

    def _for(self, stmt: ast.For, body: list[ast.stmt], i: int, finder: CallFinder) -> int:
        # targets can be actual expressions that need to be parsed, as for loops allow *any*
        # regular assignment target. That includes `l[i]`, `a.b`, and `*c`.
        finder.visit(stmt.target)
        if finder.found_in_expr:
            i = self.handle_expression(
                stmt.target,
                body[i],
                "target",
                None,
                body,
                finder.found_calls,
                i,
            )

            finder.clear()

        finder.visit(stmt.iter)
        if finder.found_in_expr:
            i = self.handle_expression(
                stmt.iter,
                body[i],
                "iter",
                None,
                body,
                finder.found_calls,
                i,
            )

        self.handle_body(stmt.body)
        self.handle_body(stmt.orelse)

        return i + 1

    _asyncfor = _for

    def _while(self, stmt: ast.While, body: list[ast.stmt], i: int, finder: CallFinder) -> int:
        # While needs special handling. Every other case pushes expressions before `body[i]`. While loops
        # test their expression every iteration, meaning we need to push expressions *into* the while loop.
        finder.visit(stmt.test)
        if finder.found_in_expr:
            # we create an artificial "if" statement that contains the original test, and put that into the
            # while loop's body. It has a simple `break` if the expression is false.
            test_stmt = ast.If(ast.UnaryOp(ast.Not(), stmt.test), [ast.Break()])
            body[i].body.insert(0, test_stmt)

            # we also need to convert the while-loop condition to `True` so that we always run the test at
            # least once
            body[i].test = ast.Constant(True)

        # since the statement we haven't inlined (the `while` condition) is within the `while` body,
        # we can just recurse into `handle_body` as normal
        self.handle_body(stmt.body)

        return i + 1

    def _if(self, stmt: ast.If, body: list[ast.stmt], i: int, finder: CallFinder) -> int:
        finder.visit(stmt.test)
        if finder.found_in_expr:
            i = self.handle_expression(
                stmt.test,
                body[i],
                "test",
                None,
                body,
                finder.found_calls,
                i,
            )

        self.handle_body(stmt.body)
        self.handle_body(stmt.orelse)

        return i + 1

    def _with(self, stmt: ast.With, body: list[ast.stmt], i: int, finder: CallFinder) -> int:
        for item in stmt.items:
            finder.visit(item.context_expr)
            if finder.found_in_expr:
                i = self.handle_expression(
                    item.context_expr,
                    item,
                    "context_expr",
                    None,
                    body,
                    finder.found_calls,
                    i,
                )

                finder.clear()

            if item.optional_vars is None:
                continue

            finder.visit(item.optional_vars)
            if finder.found_in_expr:
                i = self.handle_expression(
                    item.optional_vars,
                    item,
                    "optional_vars",
                    None,
                    body,
                    finder.found_calls,
                    i,
                )

                finder.clear()

        self.handle_body(stmt.body)

        return i + 1

    _asyncwith = _with

    def _match(self, stmt: ast.Match, body: list[ast.stmt], i: int, finder: CallFinder) -> int:
        finder.visit(stmt.subject)
        if finder.found_in_expr:
            i = self.handle_expression(
                stmt.subject,
                stmt,
                "subject",
                None,
                body,
                finder.found_calls,
                i,
            )

            finder.clear()

        for case in stmt.cases:
            # TODO handle case.pattern and case.guard, likely needs an "is the inlined function just
            # a return statmenet" check

            self.handle_body(case.body)

        return i + 1

    def _raise(self, stmt: ast.Raise, body: list[ast.stmt], i: int, finder: CallFinder) -> int:
        if stmt.exc is not None:
            finder.visit(stmt.exc)
            if finder.found_in_expr:
                i = self.handle_expression(
                    stmt.exc,
                    stmt,
                    "exc",
                    None,
                    body,
                    finder.found_calls,
                    i,
                )

            finder.clear()

        if stmt.cause is not None:
            finder.visit(stmt.cause)
            if finder.found_in_expr:
                i = self.handle_expression(
                    stmt.cause,
                    stmt,
                    "cause",
                    None,
                    body,
                    finder.found_calls,
                    i,
                )

        return i + 1

    def _try(self, stmt: ast.Try, body: list[ast.stmt], i: int, finder: CallFinder) -> int:
        self.handle_body(stmt.body)

        for handler in stmt.handlers:
            # TODO maybe handle type expression?
            self.handle_body(handler.body)

        self.handle_body(stmt.orelse)
        self.handle_body(stmt.finalbody)

        return i + 1

    _trystar = _try

    def _assert(self, stmt: ast.Assert, body: list[ast.stmt], i: int, finder: CallFinder) -> int:
        finder.visit(stmt.test)
        if finder.found_in_expr:
            i = self.handle_expression(
                stmt.test,
                stmt,
                "test",
                None,
                body,
                finder.found_calls,
                i,
            )
            finder.clear()

        if stmt.msg is not None:
            finder.visit(stmt.msg)
            if finder.found_in_expr:
                i = self.handle_expression(
                    stmt.msg,
                    stmt,
                    "msg",
                    None,
                    body,
                    finder.found_calls,
                    i,
                )

        return i + 1

    _import = _default_body

    _importfrom = _default_body

    _global = _default_body

    _nonlocal = _default_body

    _expr = _return

    _pass = _default_body

    _break = _default_body

    _continue = _default_body

    # ------------------------------------------------------------------------ #
    #                                EXPRESSIONS                               #
    # ------------------------------------------------------------------------ #
    def _default_expr(
        self,
        expr: ast.expr,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ) -> int:
        return stmt_idx

    def _boolop(
        self,
        expr: ast.BoolOp,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ) -> int:
        # It might be worth disabling this tbh. I'm not 100% confident it's correct in all cases,
        # and even in the best case scenario (just replacing constants), it's *maybe* a smidge
        # faster than the untransformed code.
        # If there was a solid way to not use an intermediate value, or to have more precise `goto`
        # control, it might be possible to gain speed. Maybe possible with `while True`? But i've
        # been mulling it over for like 2 days and my brain can't figure it out so fuck it.

        def dfs(curr_body: list[ast.stmt], e: ast.BoolOp, name: str):
            inner_body = curr_body
            for i, val in enumerate(e.values):
                if isinstance(val, ast.BoolOp):
                    dfs(inner_body, val, name)
                    if isinstance(e.op, ast.And):
                        inner_body = curr_body[-1].body
                elif isinstance(e.op, ast.Or):
                    if i < len(e.values) - 1:
                        # inner_body.append(ast.Assign([ast.Name(name, ast.Store())], val))

                        if_stmt = ast.If(
                            ast.UnaryOp(
                                ast.Not(),
                                ast.NamedExpr(
                                    ast.Name(name, ast.Load()),
                                    val,
                                ),
                            ),
                            [],
                        )

                    else:
                        if_stmt = ast.If(
                            ast.UnaryOp(ast.Not(), ast.Name(name, ast.Load())),
                            [ast.Assign([ast.Name(name, ast.Store())], val)],
                        )

                    inner_body.append(if_stmt)
                    inner_body = if_stmt.body

                elif isinstance(e.op, ast.And):
                    if i < len(e.values) - 1:
                        # inner_body.append(ast.Assign([ast.Name(name, ast.Store())], val))

                        if_stmt = ast.If(
                            ast.NamedExpr(ast.Name(name, ast.Load()), val),
                            [],
                        )

                    else:
                        if_stmt = ast.If(
                            ast.Name(name, ast.Load()),
                            [ast.Assign([ast.Name(name, ast.Store())], val)],
                        )

                    inner_body.append(if_stmt)
                    inner_body = if_stmt.body

        name = f"__inline_boolop_{self.var_count}"
        self.var_count += 1
        inner = []
        dfs(inner, expr, name)

        self.handle_body(inner)
        for stmt in inner:
            body.insert(stmt_idx, stmt)
            stmt_idx += 1

        if parent_idx is None:
            setattr(parent, parent_field, ast.Name(name, ast.Load()))
        else:
            getattr(parent, parent_field)[parent_idx] = ast.Name(name, ast.Load())

        return stmt_idx

    def _namedexpr(
        self,
        expr: ast.NamedExpr,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        stmt_idx = self.handle_expression(
            expr.target,
            expr,
            "target",
            None,
            body,
            found_calls,
            stmt_idx,
        )

        return self.handle_expression(
            expr.value,
            expr,
            "value",
            None,
            body,
            found_calls,
            stmt_idx,
        )

    def _binop(
        self,
        expr: ast.BinOp,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        stmt_idx = self.handle_expression(
            expr.left,
            expr,
            "left",
            None,
            body,
            found_calls,
            stmt_idx,
        )

        return self.handle_expression(
            expr.right,
            expr,
            "right",
            None,
            body,
            found_calls,
            stmt_idx,
        )

    def _unaryop(
        self,
        expr: ast.UnaryOp,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        return self.handle_expression(
            expr.operand,
            expr,
            "operand",
            None,
            body,
            found_calls,
            stmt_idx,
        )

    def _lambda(
        self,
        expr: ast.Lambda,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        return stmt_idx

    def _ifexp(
        self,
        expr: ast.IfExp,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        return stmt_idx

    def _dict(
        self,
        expr: ast.Dict,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        return stmt_idx

    def _listcomp(
        self,
        expr: ast.ListComp,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        return stmt_idx

    def _setcomp(
        self,
        expr: ast.SetComp,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        return stmt_idx

    def _dictcomp(
        self,
        expr: ast.DictComp,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        return stmt_idx

    def _generatorexpr(
        self,
        expr: ast.GeneratorExp,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        return stmt_idx

    def _compare(
        self,
        expr: ast.Compare,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        stmt_idx = self.handle_expression(
            expr.left,
            expr,
            "left",
            None,
            body,
            found_calls,
            stmt_idx,
        )

        for c_idx, c in enumerate(expr.comparators):
            stmt_idx = self.handle_expression(
                c,
                expr,
                "comparators",
                c_idx,
                body,
                found_calls,
                stmt_idx,
            )

        return stmt_idx

    def _call(
        self,
        expr: ast.Call,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        func, args, kws = expr.func, expr.args, expr.keywords
        for arg_idx, arg in enumerate(args):
            stmt_idx = self.handle_expression(
                arg,
                expr,
                "args",
                arg_idx,
                body,
                found_calls,
                stmt_idx,
            )

        if len(found_calls) == 0:
            return stmt_idx

        for kw_idx, kw in enumerate(kws):
            stmt_idx = self.handle_expression(
                kw.value,
                expr,
                "keywords",
                kw_idx,
                body,
                found_calls,
                stmt_idx,
            )

        if len(found_calls) == 0:
            return stmt_idx

        # if the call isn't to an inline-able function, insert a temp variable to run the
        # function so that order of operations is maintained
        if func.id != found_calls[-1]:
            var_name = ast.Name(f"__inline_expr_{self.var_count}")
            self.var_count += 1
            body.insert(
                stmt_idx,
                ast.Assign([var_name], copy(expr)),
            )
            stmt_idx += 1
            if parent_idx is None:
                setattr(parent, parent_field, var_name)
            else:
                getattr(parent, parent_field)[parent_idx] = var_name
        else:
            (stmt_idx, new_expr) = self.insert_fn(expr, body, stmt_idx)
            if parent_idx is None:
                setattr(parent, parent_field, new_expr)
            else:
                getattr(parent, parent_field)[parent_idx] = new_expr
            found_calls.pop()

        return stmt_idx

    def _formattedvalue(
        self,
        expr: ast.FormattedValue,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        return stmt_idx

    def _interpolation(
        self,
        expr: ast.Interpolation,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        return stmt_idx

    def _joinedstr(
        self,
        expr: ast.JoinedStr,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        return stmt_idx

    def _templatestr(
        self,
        expr: ast.TemplateStr,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        return stmt_idx

    _constant = _default_expr

    def _attribute(
        self,
        expr: ast.Attribute,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        return self.handle_expression(
            expr.value,
            expr,
            "value",
            None,
            body,
            found_calls,
            stmt_idx,
        )

    _starred = _attribute
    _yield = _attribute
    _yieldfrom = _attribute
    _await = _attribute

    def _subscript(
        self,
        expr: ast.Subscript,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        stmt_idx = self.handle_expression(
            expr.value,
            expr,
            "value",
            None,
            body,
            found_calls,
            stmt_idx,
        )
        return self.handle_expression(
            expr.slice,
            expr,
            "slice",
            None,
            body,
            found_calls,
            stmt_idx,
        )

    _name = _default_expr

    def _list(
        self,
        expr: ast.List,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        for e_idx, e in enumerate(expr.elts):
            stmt_idx = self.handle_expression(
                e,
                expr,
                "elts",
                e_idx,
                body,
                found_calls,
                stmt_idx,
            )

        return stmt_idx

    _tuple = _list
    _set = _list

    def _slice(
        self,
        expr: ast.Slice,
        parent: ast.expr | ast.stmt,
        parent_field: str,
        parent_idx: int | None,
        body: list[ast.stmt],
        found_calls: deque[str],
        stmt_idx: int,
    ):
        if expr.lower is not None:
            stmt_idx = self.handle_expression(
                expr.lower,
                expr,
                "lower",
                None,
                body,
                found_calls,
                stmt_idx,
            )
        if expr.upper is not None:
            stmt_idx = self.handle_expression(
                expr.upper,
                expr,
                "upper",
                None,
                body,
                found_calls,
                stmt_idx,
            )
        if expr.step is not None:
            stmt_idx = self.handle_expression(
                expr.step,
                expr,
                "step",
                None,
                body,
                found_calls,
                stmt_idx,
            )

        return stmt_idx


# _HANDLE_MATCH_CASE_DISPATCH: dict = {
#     ast.MatchValue : ,
#     ast.MatchSingleton : ,
#     ast.MatchSequence : ,
#     ast.MatchMapping : ,
#     ast.MatchClass : ,
#     ast.MatchStar : ,
#     ast.MatchAs : ,
#     ast.MatchOr: ,
# }

_HANDLE_BODY_DISPATCH: dict[
    Type,
    Callable[
        [
            FunctionInliner,
            ast.stmt,
            list[ast.stmt],
            int,
            CallFinder,
        ],
        int,
    ],
] = {
    ast.FunctionDef: FunctionInliner._functiondef,
    ast.AsyncFunctionDef: FunctionInliner._asyncfunctiondef,
    ast.ClassDef: FunctionInliner._classdef,
    ast.Return: FunctionInliner._return,
    ast.Delete: FunctionInliner._delete,
    ast.Assign: FunctionInliner._assign,
    ast.TypeAlias: FunctionInliner._typealias,
    ast.AugAssign: FunctionInliner._augassign,
    ast.AnnAssign: FunctionInliner._annassign,
    ast.For: FunctionInliner._for,
    ast.AsyncFor: FunctionInliner._asyncfor,
    ast.While: FunctionInliner._while,
    ast.If: FunctionInliner._if,
    ast.With: FunctionInliner._with,
    ast.AsyncWith: FunctionInliner._asyncwith,
    ast.Match: FunctionInliner._match,
    ast.Raise: FunctionInliner._raise,
    ast.Try: FunctionInliner._try,
    ast.TryStar: FunctionInliner._trystar,
    ast.Assert: FunctionInliner._assert,
    ast.Import: FunctionInliner._import,
    ast.ImportFrom: FunctionInliner._importfrom,
    ast.Global: FunctionInliner._global,
    ast.Nonlocal: FunctionInliner._nonlocal,
    ast.Expr: FunctionInliner._expr,
    ast.Pass: FunctionInliner._pass,
    ast.Break: FunctionInliner._break,
    ast.Continue: FunctionInliner._continue,
}  # ty:ignore[invalid-assignment]

_HANDLE_EXPR_DISPATCH: dict[
    Type,
    Callable[
        [
            FunctionInliner,
            ast.expr,
            ast.expr | ast.stmt,
            str,
            int | None,
            list[ast.stmt],
            deque[str],
            int,
        ],
        int,
    ],
] = {
    ast.BoolOp: FunctionInliner._boolop,
    ast.NamedExpr: FunctionInliner._namedexpr,
    ast.BinOp: FunctionInliner._binop,
    ast.UnaryOp: FunctionInliner._unaryop,
    ast.Lambda: FunctionInliner._lambda,
    ast.IfExp: FunctionInliner._ifexp,
    ast.Dict: FunctionInliner._dict,
    ast.Set: FunctionInliner._set,
    ast.ListComp: FunctionInliner._listcomp,
    ast.SetComp: FunctionInliner._setcomp,
    ast.DictComp: FunctionInliner._dictcomp,
    ast.GeneratorExp: FunctionInliner._generatorexpr,
    ast.Await: FunctionInliner._await,
    ast.Yield: FunctionInliner._yield,
    ast.YieldFrom: FunctionInliner._yieldfrom,
    ast.Compare: FunctionInliner._compare,
    ast.Call: FunctionInliner._call,
    ast.FormattedValue: FunctionInliner._formattedvalue,
    ast.Interpolation: FunctionInliner._interpolation,
    ast.JoinedStr: FunctionInliner._joinedstr,
    ast.TemplateStr: FunctionInliner._templatestr,
    ast.Constant: FunctionInliner._constant,
    ast.Attribute: FunctionInliner._attribute,
    ast.Subscript: FunctionInliner._subscript,
    ast.Starred: FunctionInliner._starred,
    ast.Name: FunctionInliner._name,
    ast.List: FunctionInliner._list,
    ast.Tuple: FunctionInliner._tuple,
    ast.Slice: FunctionInliner._slice,
}  # ty:ignore[invalid-assignment]

from itertools import chain
from copy import deepcopy, copy
from collections import deque
from dataclasses import dataclass, field
from .SimpleFunctionHandler import SimpleFunctionHandler
from .FunctionHandler import FunctionHandler
import ast


def getFunctionHandler(func):
    # We take an ast.FunctionDef and return a FunctionHandler that is able to inline the function
    if len(func.body) == 1:
        return SimpleFunctionHandler()
    # print("long func")
    return FunctionHandler()


@dataclass
class CallFinder(ast.NodeVisitor):
    all_inline_funcs: dict[str, ast.FunctionDef]
    found_in_expr: bool = False
    found_calls: deque[str] = field(default_factory=deque)

    def visit_Call(self, node: ast.Call):
        if type(node.func) is ast.Name and node.func.id in self.all_inline_funcs:
            print(f"found inlinable call: {ast.dump(node, indent='  ')}\n---\n")
            self.found_in_expr = True
            self.found_calls.appendleft(node.func.id)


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
    return_count = 0
    branch_returns = False
    one_liner = False
    param_assigns: list[str] = field(default_factory=list)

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
        self.one_liner = len(node.body) == 1
        self.visit(node)

    def visit_Return(self, node: ast.Return):
        self.return_count += 1

    def visit_If(self, node: ast.If):
        if not self.branch_returns:
            for c in ast.walk(node):
                if c is ast.Return:
                    self.branch_returns = True

    def visit_For(self, node: ast.For):
        if not self.branch_returns:
            for c in ast.walk(node):
                if c is ast.Return:
                    self.branch_returns = True

    def visit_While(self, node: ast.While):
        if not self.branch_returns:
            for c in ast.walk(node):
                if c is ast.Return:
                    self.branch_returns = True

    def visit_Name(self, node: ast.Name):
        if type(node.ctx) is ast.Store and node.id in self.fn_args:
            self.param_assigns.append(node.id)


class FunctionInliner(ast.NodeTransformer):
    def __init__(self, functions_to_inline: dict[str, ast.FunctionDef]):
        self.inline_funcs = functions_to_inline
        self.func_analysis = {k: FuncAnalysis(v) for k, v in functions_to_inline.items()}
        self.var_count = 0

    def visit_Module(self, node: ast.Module):
        self.handle_body(node.body)
        return ast.fix_missing_locations(node)

    def handle_body(self, body: list[ast.stmt]):
        """RECURSIVE"""
        i = 0
        while i < len(body):
            self.var_count = 0
            print(ast.dump(body[i], indent="  "))
            match body[i]:
                case (
                    ast.Assign(target, value)
                    | ast.AugAssign(target, _, value)
                    | ast.AnnAssign(target, _, value, _)
                ):
                    if type(target) is list:
                        for t_idx, t in enumerate(target):
                            finder = CallFinder(self.inline_funcs)
                            finder.visit(value)
                            self.handle_expression(
                                t, body[i], "targets", t_idx, body, finder.found_calls, i
                            )
                    else:
                        finder = CallFinder(self.inline_funcs)
                        finder.visit(value)
                        self.handle_expression(
                            t, body[i], "target", None, body, finder.found_calls, i
                        )

                        # stupid i know
                        target = [target]

                    finder = CallFinder(self.inline_funcs)
                    finder.visit(value)

                    if not finder.found_in_expr:
                        i += 1
                        continue

                    i = self.handle_expression(
                        value,
                        body[i],
                        "value",
                        None,
                        body,
                        finder.found_calls,
                        i,
                    )

                case ast.Return(value) | ast.Expr(value) if value is not None:
                    finder = CallFinder(self.inline_funcs)
                    finder.visit(value)

                    if not finder.found_in_expr:
                        i += 1
                        continue

                    i = self.handle_expression(
                        value,
                        body[i],
                        "value",
                        None,
                        body,
                        finder.found_calls,
                        i,
                    )
                case ast.FunctionDef(_, _, inner, _, _, _, _) if len(inner) != 0:
                    self.handle_body(inner)
                    i += 1
                case _:
                    i += 1

    def insert_fn(self, to_inline: ast.Call, body: list[ast.stmt], i: int) -> tuple[int, ast.expr]:
        analysis = self.func_analysis[to_inline.func.id]

        print(analysis)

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

        return (i + 1, ret_value)  # ty:ignore[invalid-return-type]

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
        """RECURSIVE"""
        # The moment `found_calls` is empty, the function returns. If `found_calls` isn't empty,
        # we know that there's still a call to inline deeper in the expression, so we keep pushing
        # statements into the tree.
        match expr:
            # This is the only branch where any actual inlining happens. All other branches
            # either push statements onto the tree, or recurse back into `handle_expression`
            case ast.Call(func, args, kws):
                # we need to handle args first since those are evaluated before the function is
                # called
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

                # is the call itself to an inlinable function?
                if func.id != found_calls[-1]:
                    var_name = ast.Name(f"__inline_expr_{self.var_count}")
                    self.var_count += 1
                    body.insert(
                        stmt_idx,
                        ast.Assign([var_name], copy(expr)),
                    )
                    stmt_idx += 1
                    expr = ast.Name(f"__inline_expr_{self.var_count}")
                    self.var_count += 1
                else:
                    (stmt_idx, new_expr) = self.insert_fn(expr, body, stmt_idx)
                    if parent_idx is None:
                        setattr(parent, parent_field, new_expr)
                    else:
                        getattr(parent, parent_field)[parent_idx] = new_expr
                    found_calls.pop()

                if len(found_calls) == 0:
                    return stmt_idx
            case ast.BinOp(left, _, right):
                self.handle_expression(
                    left,
                    expr,
                    "left",
                    None,
                    body,
                    found_calls,
                    stmt_idx,
                )
                self.handle_expression(
                    right,
                    expr,
                    "right",
                    None,
                    body,
                    found_calls,
                    stmt_idx,
                )
            case ast.Subscript(value, slice, _):
                self.handle_expression(
                    value,
                    expr,
                    "value",
                    None,
                    body,
                    found_calls,
                    stmt_idx,
                )
                self.handle_expression(
                    slice,
                    expr,
                    "slice",
                    None,
                    body,
                    found_calls,
                    stmt_idx,
                )
            case ast.Slice(lower, upper, step):
                if lower is not None:
                    self.handle_expression(
                        lower,
                        expr,
                        "lower",
                        None,
                        body,
                        found_calls,
                        stmt_idx,
                    )
                if upper is not None:
                    self.handle_expression(
                        upper,
                        expr,
                        "upper",
                        None,
                        body,
                        found_calls,
                        stmt_idx,
                    )
                if step is not None:
                    self.handle_expression(
                        step,
                        expr,
                        "step",
                        None,
                        body,
                        found_calls,
                        stmt_idx,
                    )
                pass

        return stmt_idx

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
            print(f"{key=}, {remap=}")

            arg_mapping[key] = None
            if idx >= default_offset:
                val: ast.expr = args.defaults[idx - default_offset]
                if remap and type(val) is ast.Name:
                    old_name = val.id
                    val.id = f"__inline_param_{key}"
                    arg_mapping[val.id] = old_name

                arg_mapping[key] = val

            if len(call_object.args) > idx:
                val: ast.expr = call_object.args[idx]
                print(f"{val=}")
                if remap and type(val) is ast.Name:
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

        print(f"{arg_mapping=}")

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

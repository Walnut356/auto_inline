import dataclasses
from inliner import import_hook
import importlib
import dis
from timeit import timeit
import ast
import test_file

# tree = ast.parse("""
# def func(a, b, c=15):
#     pass
# """)

# print(ast.dump(tree, indent="  "))

# print(tree.body[0].args.kwarg)
# print("abc")
# test_file = importlib.import_module("test_file")

print(test_file.TESTS)
for test in test_file.TESTS[:1]:
    print(f"{test.__name__}:")
    dis.dis(test)
    print("\n--------\n")

# assert test_file.test_assign() == 6

# def multi_line(x, y):
#     a = (x * y)
#     b = (y + y)
#     return a + b


# def test_assign():
#     x = 1
#     y = 2
#     a = x * y
#     b = y + y
#     return a + b

# print("---")
# dis.dis(test_assign)

# print(timeit("test_assign()", globals=globals()))
# test_assign = test_file.test_assign
# print(timeit("test_assign()", globals=globals()))
# test_file.test_assign()
# dis.dis(test_file.methods)
# import pprint
# from inliner.utils import dump
# import dis
# from inliner.searcher import InlineMethodLocator
# from dataclasses import dataclass


# import ast

# tree = ast.parse(
#     """
# @inline
# def get_one():
#     return 1

# def thing():
#     return get_one()
# """
# )

# dump(tree)

# function_disoverer = InlineMethodLocator()
# function_disoverer.visit(tree)

# print(f"found funcs: {function_disoverer.functions}")
# print("\n----\n")


# @dataclass
# class InlineMeta:
#     needs_inline: bool = False
#     inline_before: bool = False


# @dataclass
# class CallFinder(ast.NodeVisitor):
#     inline_funcs: dict[str, ast.FunctionDef]
#     found_in_expr: bool = False

#     def visit_Call(self, node: ast.Call):
#         if node.func.id in self.inline_funcs:
#             self.found_in_expr = True


# @dataclass
# class ReturnRemapper(ast.NodeTransformer):
#     temp_name: str

#     def visit_Return(self, node: ast.Return):
#         if node.value is None:
#             return [ast.Assign([ast.Name(self.temp_name)], ast.Name("None")), ast.Break()]
#         else:
#             return [ast.Assign([ast.Name(self.temp_name)], node.value), ast.Break()]


# def handle_fndef(fn_def: ast.FunctionDef):
#     i = 0
#     while i < len(fn_def.body):
#         match fn_def.body[i]:
#             case ast.Return(value):
#                 if value is None:
#                     continue

#                 finder = CallFinder(function_disoverer.functions)
#                 finder.visit(value)

#                 if finder.found_in_expr:
#                     (push_exprs, to_inline) = handle_expression(value)

#                     for j, expr in enumerate(push_exprs):
#                         fn_def.body.insert(
#                             i, ast.Assign([ast.Name("__inline_res")], ast.Name("None"))
#                         )

#                         i += 1

#                     fn_def.body.insert(
#                         i, ast.Assign([ast.Name("__inline_res")], ast.Name("None"))
#                     )
#                     i += 1

#                     fn_def.body.insert(
#                         i,
#                         ast.While(
#                             ast.Name("True"),
#                             ReturnRemapper("__inline_res").visit(function_disoverer.functions[to_inline.func.id]).body
#                         ),

#                     )
#                     i += 1

#                     fn_def.body[i].value = ast.Expr(ast.Name("__inline_res"))
#             case ast.Expr(value):
#                 handle_expression(value)

#         i += 1

#     return


# def handle_expression(expr: ast.expr) -> tuple[list[ast.expr], ast.Call]:
#     match expr:
#         case ast.Call(func, args, kws):
#             return ([], expr)

#     return ([], None)


# handle_fndef(tree.body[1])

# print(ast.dump(tree, indent="  "))
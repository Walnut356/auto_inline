# import importlib.util
import ast
import importlib
import importlib.abc
import importlib.machinery
import sys
from importlib.util import spec_from_file_location
from pprint import pp, pprint
from time import perf_counter_ns

from .transformer import FunctionInliner


def getFunctionName(func):
    try:
        if hasattr(func, "id"):
            return func.id
        else:
            if isinstance(func, ast.Attribute):
                return func.attr
            # Might be a class item
            return func.name
    except:
        return ""


class InlineMethodLocator(ast.NodeVisitor):
    def __init__(self):
        self.functions: dict[str, ast.FunctionDef] = {}
        self.ignore: set[str] = set()

    def visit_FunctionDef(self, node):
        if any(filter(lambda d: d.id == "inline", node.decorator_list)):
            func_name = getFunctionName(node)
            self.functions[func_name] = node
        if any(filter(lambda d: d.id == "no_inline", node.decorator_list)):
            func_name = getFunctionName(node)
            self.ignore.add(func_name)


class InlineLoader(importlib.abc.FileLoader, importlib.abc.SourceLoader):
    def get_data(self, path: str) -> bytes:
        with open(path, "rb") as file:
            data = file.read()

        tree = ast.parse(data)

        # print("done")

        function_disoverer = InlineMethodLocator()
        function_disoverer.visit(tree)
        # pp(f"found funcs: {[k for k, v in function_disoverer.functions.items()]}")
        start = perf_counter_ns()
        tree = FunctionInliner(function_disoverer.functions, function_disoverer.ignore).visit(tree)
        end = perf_counter_ns()
        print(f"processed in {(end - start) / 1e9}s")
        tree = ast.fix_missing_locations(tree)

        # print("\n-----AST-----\n")
        # print(ast.dump(tree, indent="  "))
        # print("\n-----UNPARSE-----\n")
        # print(ast.unparse(tree))
        # print("\n-----------------\n")
        return ast.unparse(tree).encode()


class InlineImporter(importlib.abc.MetaPathFinder):
    @classmethod
    def find_spec(cls, fullname, path, target=None):

        if fullname in sys.stdlib_module_names:
            return None

        spec = importlib.machinery.PathFinder().find_spec(fullname, path)
        if spec is None or not spec.has_location or spec.origin is None:
            return None

        return spec_from_file_location(
            fullname,
            spec.origin,
            loader=InlineLoader(fullname, spec.origin),
        )


# print(sys.meta_path)
sys.meta_path.insert(2, InlineImporter())
# pprint(sys.meta_path)

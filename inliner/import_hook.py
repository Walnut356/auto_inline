from pprint import pp, pprint
from importlib.util import spec_from_file_location

from .transformer import FunctionInliner
import sys
import importlib
import importlib.abc
import importlib.machinery

# import importlib.util
import ast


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
        self.functions = {}

    def visit_FunctionDef(self, node):
        if any(filter(lambda d: d.id == "inline", node.decorator_list)):
            func_name = getFunctionName(node)
            self.functions[func_name] = node


class InlineLoader(importlib.abc.FileLoader, importlib.abc.SourceLoader):
    def get_data(self, path):
        with open(path, "rb") as file:
            data = file.read()

        tree = ast.parse(data)

        # print("done")

        function_disoverer = InlineMethodLocator()
        function_disoverer.visit(tree)
        pp(f"found funcs: {[k for k, v in function_disoverer.functions.items()]}")
        tree = FunctionInliner(function_disoverer.functions).visit(tree)
        tree = ast.fix_missing_locations(tree)

        print("\n-----AST-----\n")
        print(ast.dump(tree, indent="  "))
        print("\n-----UNPARSE-----\n")
        print(ast.unparse(tree))
        return ast.unparse(tree)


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


print(sys.meta_path)
sys.meta_path.insert(2, InlineImporter())
pprint(sys.meta_path)

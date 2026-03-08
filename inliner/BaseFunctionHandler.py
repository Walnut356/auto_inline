from collections import OrderedDict
import ast


class ParamReplacer(ast.NodeTransformer):
    def __init__(self, param_mapping):
        self.mapping = param_mapping

    def visit_Name(self, node):
        return self.mapping.get(node.id, node) or node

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


class BaseFunctionHandler:
    def replace_params_with_objects(self, target_node, inline_func: ast.FunctionDef, call_object: ast.Call):
        """
        target_node is some AST object, could be the return value of a function we are inlining.
        We need to inspect its parameters and create a dictionary then use ParamReplacer to replace
        all instances of those parameters with the local references to the objects being passed in
        """

        args = inline_func.args

        default_offset = len(args.args) - len(args.defaults)

        arg_mapping = {}
        for idx, arg in enumerate(arg for arg in args.args if not arg.arg == "self"):
            arg_mapping[arg.arg] = None
            if idx >= default_offset:
                arg_mapping[arg.arg] = args.defaults[idx - default_offset]

            if len(call_object.args) > idx:
                arg_mapping[arg.arg] = call_object.args[idx]

        for keyword in call_object.keywords:
            arg_mapping[keyword.arg] = keyword.value

        # lmao
        if any(arg for arg in args.args if arg.arg == "self"):
            # Ok, get the name of "self" (the instance of the class we are using)
            new_mapping = OrderedDict({"self": call_object.func.value})
            new_mapping.update(arg_mapping)
            arg_mapping = new_mapping



        return ParamReplacer(arg_mapping).visit(target_node)

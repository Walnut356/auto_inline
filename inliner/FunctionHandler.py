from collections import OrderedDict

from .BaseFunctionHandler import BaseFunctionHandler, ParamReplacer, AssignFinder
import ast


class FunctionHandler(BaseFunctionHandler):
    
    def inline(self, call_object: ast.Call, inline: ast.FunctionDef):
        args = inline.args

        assigned_to = AssignFinder(args).visit(inline)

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

        for i in range(len(inline.body)):
            inline.body[i] = ast.fix_missing_locations(
                ParamReplacer(arg_mapping).visit(inline.body[i])
            )
        ast.dump(inline)
        return inline.body

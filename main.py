from timeit import timeit
from time import perf_counter_ns


from inliner import import_hook


import dataclasses
import importlib
import dis

import ast
start = perf_counter_ns()
import test_file
end = perf_counter_ns()
print(f"Time to import: {(end - start) / 1e9}s")

dis.dis(test_file.func)

# print(test_file.func())
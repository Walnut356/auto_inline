from inliner import import_hook
import dis
import ast
import test_input

# print(test_input.TESTS)
failures = []
for test in test_input.TESTS:
    name = test.__name__
    try:
        for a, b in zip(
            dis.get_instructions(test),
            dis.get_instructions(getattr(test_input, f"expected{test.__name__.removeprefix('test')}")),
        ):
            assert a.opcode == b.opcode, f"Opcodes not equal:\n{a}\n{b}"
            assert a.arg == b.arg

        no_inline = getattr(test_input, f"nil{test.__name__.removeprefix('test')}")
        assert test() == no_inline()

        print(f"{test.__name__}")
    except:
        failures.append(test.__name__)
        print(f"{test.__name__}: Failed")
        dis.dis(test)
        print("-----------\n")

print(f"\n\n{len(test_input.TESTS) - len(failures)} of {len(test_input.TESTS)} tests suceeded {f"Failures: {failures}" if len(failures) != 0 else ""}")

for f in failures:
    print(f"  {f}")

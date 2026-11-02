from typing import Any, Callable
import dis
import os
import unittest

import test_input
from inliner import import_hook  # noqa: F401


class TestInliner(unittest.TestCase):
    def inner(self, test: Callable[[], Any], nil: Callable[[], Any], expected: Callable[[], Any]):
        test_instrs = [(a.opcode, a.arg) for a in dis.get_instructions(test)]
        nil_instrs = [(a.opcode, a.arg) for a in dis.get_instructions(nil)]
        expected_instrs = [(a.opcode, a.arg) for a in dis.get_instructions(expected)]

        self.assertNotEqual(
            test_instrs, nil_instrs, "test function has identical bytecode to @no_inline function"
        )

        for a, b in zip(test_instrs, expected_instrs):
            self.assertEqual(a, b)

        self.assertEqual(test(), nil())
        self.assertEqual(test(), expected())

    def test_assigns(self):
        from tests.assigns import expected, nil, test

        self.inner(test, nil, expected)

    def test_binop(self):
        from tests.binop import expected, nil, test

        self.inner(test, nil, expected)

    def test_compound(self):
        from tests.compound import expected, nil, test

        self.inner(test, nil, expected)

    def test_scopes(self):
        from tests.scopes import expected, nil, test

        self.inner(test, nil, expected)

    def test_while_loop(self):
        from tests.while_loop import expected, nil, test

        self.inner(test, nil, expected)

    def test_logicalop(self):
        from tests.logicalop import expected, nil, test
        self.inner(test, nil, expected)


if __name__ == "__main__":
    unittest.main()

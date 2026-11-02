import dis
from inliner import inline, no_inline

CONSTANT = 15

@inline
def scope(a):
    global CONSTANT
    CONSTANT = 20

    a += 5
    b = 15
    return CONSTANT + a + b


@inline
def one_line() -> int:
    return 1


@inline
def multi_line(x, y):
    x = x * y
    b = y + y
    return x + b


def test_assigns():
    x = one_line()
    y = [0, 0, 0]
    y[one_line()] = one_line()
    y[one_line():one_line() + 1] = [one_line()]
    x += one_line()
    return (x, y)

@no_inline
def nil_assigns():
    x = one_line()
    y = [0, 0, 0]
    y[one_line()] = one_line()
    y[one_line() : one_line() + 1] = [one_line()]
    x += one_line()
    return (x, y)

def expected_assigns():
    x = 1
    y = [0, 0, 0]
    y[1] = 1
    y[1:1 + 1] = [1]
    x += 1
    return (x, y)


def test_scope():
    var = 2
    return 5 + scope(var)

@no_inline
def nil_scope():
    var = 2
    return 5 + scope(var)

def expected_scope():
    var = 2
    __inline_param_a = var
    global CONSTANT
    CONSTANT = 20
    __inline_param_a += 5
    __inline_var_b = 15
    return 5 + (CONSTANT + __inline_param_a + __inline_var_b)


def test_binop():
    a: int = 2
    b = one_line() + a
    c = a + one_line()
    d = a + one_line() + b

    e = multi_line(b, c) + a
    f = a + multi_line(b, c)
    g = a + multi_line(b, c) + d

    return a + b + c + d + e + f + g

@no_inline
def nil_binop():
    a: int = 2
    b = one_line() + a
    c = a + one_line()
    d = a + one_line() + b

    e = multi_line(b, c) + a
    f = a + multi_line(b, c)
    g = a + multi_line(b, c) + d

    return a + b + c + d + e + f + g


def expected_binop():
    a: int = 2
    b = 1 + a
    c = a + 1
    d = a + 1 + b
    __inline_param_x = b
    __inline_param_x = __inline_param_x * c
    __inline_var_b = c + c
    e = __inline_param_x + __inline_var_b + a
    __inline_param_x = b
    __inline_param_x = __inline_param_x * c
    __inline_var_b = c + c
    f = a + (__inline_param_x + __inline_var_b)
    __inline_param_x = b
    __inline_param_x = __inline_param_x * c
    __inline_var_b = c + c
    g = a + (__inline_param_x + __inline_var_b) + d

    return a + b + c + d + e + f + g

CONSTANT = 0


@inline
def cond():
    global CONSTANT
    if CONSTANT == 0:
        return CONSTANT
    else:
        return CONSTANT * 2


def test_compound_1():
    def a():
        global CONSTANT
        if CONSTANT == 0:
            CONSTANT = 1
        else:
            CONSTANT = 100
        return CONSTANT

    y = cond() + a()

@no_inline
def nil_compound_1():
    def a():
        global CONSTANT
        if CONSTANT == 0:
            CONSTANT = 1
        else:
            CONSTANT = 100
        return CONSTANT

    y = cond() + a()

@inline
def times_10(x):
    x = x * 10
    return x


def test_while():
    i = 0
    a = 1
    while i != times_10(a):
        i += 1
    return i

def expected_while():
    i = 0
    a = 1
    while i != times_10(a):
        i += 1
    return i

@no_inline
def nil_while():
    i = 0
    a = 1
    while i != times_10(a):
        i += 1
    return i

import types
TESTS: list[types.FunctionType] = [v for k, v in locals().items() if k.startswith("test_")]

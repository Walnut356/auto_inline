from inliner import inline, no_inline


@inline
def one_line() -> int:
    return 1


@inline
def multi_line(x, y):
    x = x * y
    b = y + y
    return x + b


def test():
    a: int = 2
    b = one_line() + a
    c = a + one_line()
    d = a + one_line() + b

    e = multi_line(b, c) + a
    f = a + multi_line(b, c)
    g = a + multi_line(b, c) + d

    return a + b + c + d + e + f + g


@no_inline
def nil():
    a: int = 2
    b = one_line() + a
    c = a + one_line()
    d = a + one_line() + b

    e = multi_line(b, c) + a
    f = a + multi_line(b, c)
    g = a + multi_line(b, c) + d

    return a + b + c + d + e + f + g


def expected():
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

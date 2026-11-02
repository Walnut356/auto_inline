from inliner import inline, no_inline

CONSTANT = 15


@inline
def scope(a):
    global CONSTANT
    CONSTANT = 20

    a += 5
    b = 15
    return CONSTANT + a + b


def test():
    var = 2
    return 5 + scope(var)


@no_inline
def nil():
    var = 2
    return 5 + scope(var)


def expected():
    var = 2
    __inline_param_a = var
    global CONSTANT
    CONSTANT = 20
    __inline_param_a += 5
    __inline_var_b = 15
    return 5 + (CONSTANT + __inline_param_a + __inline_var_b)

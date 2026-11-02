from inliner import inline, no_inline


CONSTANT = 0


@inline
def il(x):
    return x


def test():
    a, b, c, d, e = False, True, True, False, True

    return (a and ((c and (il(True) or e)) or b)) and d


@no_inline
def nil():
    a, b, c, d, e = False, True, True, False, True

    return (a and ((c and (il(True) or e)) or b)) and d


def expected():
    a, b, c, d, e = False, True, True, False, True
    if __inline_boolop_0 := a:
        if __inline_boolop_0 := c:
            if not (__inline_boolop_0 := True):
                if not __inline_boolop_0:
                    __inline_boolop_0 = e
        if not __inline_boolop_0:
            __inline_boolop_0 = b
        if __inline_boolop_0:
            __inline_boolop_0 = d
    return __inline_boolop_0

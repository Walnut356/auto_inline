from inliner import inline, no_inline


@inline
def times_10(x):
    x = x * 10
    return x


def test():
    i = 0
    a = 1
    while i != times_10(a):
        i += 1
    return i


@no_inline
def nil():
    i = 0
    a = 1
    while i != times_10(a):
        i += 1
    return i


def expected():
    i = 0
    a = 1
    while i != times_10(a):
        i += 1
    return i

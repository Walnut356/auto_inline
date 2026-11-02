from inliner import inline, no_inline


@inline
def one_line() -> int:
    return 1


def test():
    x = one_line()
    y = [0, 0, 0]
    y[one_line()] = one_line()
    y[one_line() : one_line() + 1] = [one_line()]
    x += one_line()
    return (x, y)


@no_inline
def nil():
    x = one_line()
    y = [0, 0, 0]
    y[one_line()] = one_line()
    y[one_line() : one_line() + 1] = [one_line()]
    x += one_line()
    return (x, y)


def expected():
    x = 1
    y = [0, 0, 0]
    y[1] = 1
    y[1 : 1 + 1] = [1]
    x += 1
    return (x, y)

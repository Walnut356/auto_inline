from inliner import inline, no_inline

CONSTANT = 0


@inline
def cond():
    global CONSTANT
    if CONSTANT == 0:
        return CONSTANT
    else:
        return CONSTANT * 2


def test():
    def a():
        global CONSTANT
        if CONSTANT == 0:
            CONSTANT = 1
        else:
            CONSTANT = 100
        return CONSTANT

    y = cond() + a()


@no_inline
def nil():
    def a():
        global CONSTANT
        if CONSTANT == 0:
            CONSTANT = 1
        else:
            CONSTANT = 100
        return CONSTANT

    y = cond() + a()


def expected():
    def a():
        global CONSTANT
        if CONSTANT == 0:
            CONSTANT = 1
        else:
            CONSTANT = 100
        return CONSTANT

    while True:
        global CONSTANT
        if CONSTANT == 0:
            __inline_res = CONSTANT
            break
        else:
            __inline_res = CONSTANT * 2
            break
    y = __inline_res + a()

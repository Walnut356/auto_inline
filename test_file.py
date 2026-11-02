from inliner import inline, no_inline


CONSTANT = 0

@inline
def il(x):
    return x

def func():
    a, b, c, d, e = [True] * 5

    return (a and ((c and (il(True) or e)) or b)) and d
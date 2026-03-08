import dis
from inliner import inline

# CONSTANT = 15

# @inline
# def scope(a):
#     global CONSTANT
#     CONSTANT = 20

#     a += 5
#     b = 15
#     return CONSTANT + a + b

# def test_scope():
#     var = 2
#     return 5 + scope(var)



@inline
def one_line():
    return 1

def test_assigns():
    x = one_line()
    y = [0, 0, 0]
    y[one_line()] = one_line()
    x += one_line()
    return (x, y)

def data_assigns():
    x = 1
    y = [0, 0, 0]
    y[1] = 1
    x += 1
    return (x, y)

assert dis.dis(test_assigns) == dis.dis(data_assigns)

# # @inline
# # def add_stuff(x, y):
# #     return x + y

# @inline
# def multi_line(x, y):
#     x = (x * y)
#     b = (y + y)
#     return x + b

# def test_assign():
#     x = 1
#     y = 2
#     return multi_line(x, y)

# def add_lots_of_numbers():
#     for i in range(10):
#         add_stuff(i, i + 1)

# def methods():
#     x = SillyGetterSetter(1)

#     x.setStuff(2)
#     return x.getStuff()




# dis.dis(add_lots_of_numbers)
TESTS = [v for k, v in locals().items() if k.startswith("test_")]
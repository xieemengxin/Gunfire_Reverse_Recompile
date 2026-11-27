import typing

class C(object):

    def __str__(self) -> str:
        return 'c'

    def f(self, a: int, b: 'typing.List[int]' = None, *args: str, k: float = 1.0, **kw: dict) -> typing.Optional[int]:
        return a

def g(x: int, y=2) -> None:
    return None

def h(*, z: int) -> 'C':
    return z

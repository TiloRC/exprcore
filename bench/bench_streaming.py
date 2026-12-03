import random
import timeit

from exprcore.normalising import normalise
from exprcore.normalising._streaming import _normalise_streaming
from exprcore_numbers import Add, Mul, NumberKind

x, y, z = (NumberKind(name) for name in "xyz")
symbols = [NumberKind(f"s{i:05}") for i in range(10_000)]


def mixed(count):
    found = symbols[:count]
    random.Random(0).shuffle(found)
    return found


def built_with_plus(count):
    total = symbols[0]
    for symbol in symbols[1:count]:
        total = total + symbol
    return total


CASES = {
    "x + 0": Add(x, 0),
    "x + x": Add(x, x),
    "x * x": Mul(x, x),
    "2x + y + 3x + 0 + z + y": Add(Mul(2, x), y, Mul(3, x), 0, z, y),
    "80 copies of x": Add(*[x] * 80),
    "80 symbols and a 0, mixed": Add(*mixed(80), 0),
    "80 symbols, already in order": Add(*symbols[:80]),
    "1000 symbols, in reverse order": Add(*reversed(symbols[:1000])),
    "10000 symbols, mixed": Add(*mixed(10_000)),
    "200 symbols added with +": built_with_plus(200),
}


def microseconds(function, e):
    timer = timeit.Timer(lambda: function(e))
    loops, seconds = timer.autorange()
    loops = max(1, round(loops * 0.05 / seconds))
    return min(timer.repeat(7, loops)) / loops * 1e6


if __name__ == "__main__":
    print(f"{'case':32} {'normalise':>12} {'streaming':>12} {'ratio':>7}")
    for label, e in CASES.items():
        assert _normalise_streaming(e) == normalise(e), label
        before, after = microseconds(normalise, e), microseconds(_normalise_streaming, e)
        before, after = min(before, microseconds(normalise, e)), min(after, microseconds(_normalise_streaming, e))
        print(f"{label:32} {before:12.2f} {after:12.2f} {before / after:7.1f}")

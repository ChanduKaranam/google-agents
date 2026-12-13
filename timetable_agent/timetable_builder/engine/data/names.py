"""One subject written in two ways: "Intelletual Property Rights" and "Intellectual Property Rights", "Computer Aided Engg
Graphics Lab" and "Computer aided Engineering Graphics". Only small differences count: a letter missing, added or swapped in a
long word, a known short form, "and", a trailing "lab". "Mathematics I" and "Mathematics II" stay two subjects, and so do
"Electrical" and "Electronics"."""
import re

_SHORT = {"engg": "engineering", "engr": "engineering", "maths": "mathematics", "math": "mathematics", "mgmt": "management",
          "comp": "computer", "intro": "introduction", "env": "environmental"}
_LEFT_OUT = {"and", "of", "the", "to", "in", "for", "lab", "laboratory"}


def _words(name):
    words = [_SHORT.get(w, w) for w in re.findall(r"[a-z]+|\d+", str(name or "").casefold())]
    return [w for w in words if w not in _LEFT_OUT]


def _one_slip(a, b):
    """True when two long words differ by one letter left out or added, or two neighbours swapped. A different letter is not
    a slip: micro- and macro- are two words."""
    if a == b:
        return True
    if min(len(a), len(b)) < 6 or abs(len(a) - len(b)) > 1:
        return False
    if len(a) == len(b):
        off = [i for i in range(len(a)) if a[i] != b[i]]
        return len(off) == 2 and off[1] == off[0] + 1 and a[off[0]] == b[off[1]] and a[off[1]] == b[off[0]]
    short, long = sorted((a, b), key=len)
    return any(long[:i] + long[i + 1:] == short for i in range(len(long)))


def same_name(a, b):
    """Whether two subject names are the same subject, spelled a little differently. Theory or lab is for the caller to check."""
    one, two = _words(a), _words(b)
    if not one or not two:
        return False
    return "".join(one) == "".join(two) or (len(one) == len(two) and all(_one_slip(x, y) for x, y in zip(one, two)))

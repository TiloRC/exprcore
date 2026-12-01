"""For each rule, how many cases that autosimp matches stop matching without it, with ask=None and with ask=True."""

import json
import sys

from autosimp import RULES, autosimp
from corpus import build_exprcore, corpus
from scoreboard import canonical


def main(results, out):
    rows = {row["source"]: row for row in json.load(open(results)) if "match" in row}
    cases = []
    for case in corpus():
        row = rows.get(case["source"])
        if row is None:
            continue
        for ask_name, ask in (("none", None), ("true", lambda condition: True)):
            if row["match"][f"own domains/{ask_name}"]:
                cases.append((build_exprcore(case["recipe"]), ask_name, ask, row["target"]))
    lost = {}
    for i, removed in enumerate(RULES):
        rules = RULES[:i] + RULES[i + 1:]
        counts = {"none": 0, "true": 0}
        for e, ask_name, ask, target in cases:
            if repr(canonical(autosimp(e, ask, rules=rules, own_domains=True))) != target:
                counts[ask_name] += 1
        lost[removed.name] = counts
    json.dump(lost, open(out, "w"), indent=1)


if __name__ == "__main__":
    main(*sys.argv[1:])

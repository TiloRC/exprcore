"""Print the scoreboard tables from a results file."""

import json
import sys
from collections import Counter, defaultdict

LAYER_NAMES = ("normalise", "folding", "rules", "own domains")


def family(group):
    if group.startswith("PR"):
        return "earlier PRs"
    if group.startswith("random"):
        return group
    return "hand-picked"


def scoreboard(rows):
    scored = [row for row in rows if "match" in row]
    excluded = Counter(row["excluded"] for row in rows if "excluded" in row)
    families = sorted({family(row["group"]) for row in scored}, key=lambda f: (f.startswith("random"), len(f), f))
    lines = ["| corpus | cases | " + " | ".join(f"{layer} none / true" for layer in LAYER_NAMES)
             + " | SymPy unsound | matched an unsound case with ask=None | autosimp unsound |",
             "|" + "---|" * (len(LAYER_NAMES) + 5)]
    for name in families + ["all"]:
        group = [row for row in scored if name == "all" or family(row["group"]) == name]
        cells = [name, str(len(group))]
        for layer in LAYER_NAMES:
            none = sum(row["match"][f"{layer}/none"] for row in group)
            true = sum(row["match"][f"{layer}/true"] for row in group)
            cells.append(f"{none} / {true}")
        unsound = [row for row in group if row["sympy_unsound"]]
        cells.append(str(len(unsound)))
        cells.append(str(sum(row["match"]["own domains/none"] for row in unsound)))
        cells.append(str(sum(row["autosimp_unsound"] for row in group)))
        lines.append("| " + " | ".join(cells) + " |")
    lines.append("")
    lines.append("Excluded: " + ", ".join(f"{n} {why}" for why, n in excluded.items()))
    return "\n".join(lines)


def by_group(rows):
    scored = [row for row in rows if "match" in row and family(row["group"]) == "hand-picked"]
    groups = defaultdict(list)
    for row in scored:
        groups[row["group"]].append(row)
    lines = ["| hand-picked group | cases | normalise none | folding none | rules none | own domains none | own domains true | SymPy unsound |",
             "|---|---|---|---|---|---|---|---|"]
    for name, group in groups.items():
        lines.append(f"| {name} | {len(group)} | " + " | ".join(
            str(sum(row["match"][key] for row in group))
            for key in ("normalise/none", "folding/none", "rules/none", "own domains/none", "own domains/true")
        ) + f" | {sum(row['sympy_unsound'] for row in group)} |")
    return "\n".join(lines)


if __name__ == "__main__":
    rows = json.load(open(sys.argv[1]))
    print(scoreboard(rows))
    print()
    print(by_group(rows))

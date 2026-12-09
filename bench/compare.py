import argparse
import csv
import datetime
import json
import os
import platform
import shlex
import shutil
import statistics
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent / "bench_construct.py"
sys.path.insert(0, str(SCRIPT.parent))

from bench_construct import SIZES, STATEMENTS, UNITS  # noqa: E402


def run(path, module, repeats, target, operation):
    env = dict(os.environ, PYTHONPATH=path)
    command = [
        sys.executable, str(SCRIPT), "--json", "--module", module,
        "--repeats", str(repeats), "--target", str(target), "--only", operation,
    ]
    output = subprocess.run(command, env=env, check=True, capture_output=True, text=True)
    return min(json.loads(output.stdout)[operation])


def spread(values):
    return f"{statistics.median(values):.3f} ({min(values):.3f}-{max(values):.3f})"


def cpu_model():
    for line in Path("/proc/cpuinfo").read_text().splitlines():
        name, _, value = line.partition(":")
        if name.strip() == "model name":
            return value.strip()
    return platform.machine()


def rustc_version():
    if shutil.which("rustc") is None:
        return ""
    return subprocess.run(["rustc", "--version"], capture_output=True, text=True, check=False).stdout.strip()


def write_csv(path, args, versions, times, commits, started):
    run_columns = {
        "date_utc": started.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "machine": args.machine,
        "cpu_model": cpu_model(),
        "cpus": " ".join(str(cpu) for cpu in sorted(os.sched_getaffinity(0))),
        "kernel": platform.release(),
        "python": platform.python_version(),
        "image": args.image,
        "rustc": args.rustc,
        "command": shlex.join([sys.executable, *sys.argv]),
    }
    base = versions[0][0]
    with open(path, "w", newline="") as file:
        writer = csv.writer(file)
        writer.writerow([
            "operation", "unit", "version", "commit", "median", "min", "max",
            "baseline", "ratio_median", "ratio_min", "ratio_max",
            "rounds", "repeats", "target_s", *run_columns,
        ])
        for operation, base_times in times[base].items():
            for label, _, _ in versions:
                values = times[label][operation]
                ratios = [value / other for value, other in zip(values, base_times)]
                writer.writerow([
                    operation, UNITS.get(operation, "ns"), label, commits.get(label, ""),
                    f"{statistics.median(values):.1f}", f"{min(values):.1f}", f"{max(values):.1f}",
                    base, f"{statistics.median(ratios):.4f}", f"{min(ratios):.4f}", f"{max(ratios):.4f}",
                    args.rounds, args.repeats, args.target, *run_columns.values(),
                ])


def main():
    parser = argparse.ArgumentParser(description="Compare versions of the package with bench_construct.py.")
    parser.add_argument("versions", nargs="+", metavar="label=path[:module]")
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--target", type=float, default=0.1, help="seconds per repeat")
    parser.add_argument(
        "--only", action="append", metavar="LABEL",
        help="time only the operation with this label; can be given more than once",
    )
    parser.add_argument("--output", help="write every measurement to this JSON file")
    parser.add_argument("--csv", help="write the median, min and max of each operation and version to this CSV file")
    parser.add_argument(
        "--commit", action="append", default=[], metavar="LABEL=SHA",
        help="the commit a version was built from, for the CSV; can be given more than once",
    )
    parser.add_argument("--machine", default=platform.node(), help="machine name for the CSV")
    parser.add_argument("--image", default="", help="container image digest for the CSV")
    parser.add_argument("--rustc", default=rustc_version(), help="rustc version the core was built with, for the CSV")
    args = parser.parse_args()
    started = datetime.datetime.now(datetime.UTC)

    versions = []
    for text in args.versions:
        label, _, rest = text.partition("=")
        path, _, module = rest.partition(":")
        versions.append((label, path, module or "exprcore_numbers"))
    labels = [label for label, _, _ in versions]
    commits = dict(text.split("=", 1) for text in args.commit)

    operations = [label for label, _, _ in STATEMENTS + SIZES if not args.only or label in args.only]

    times = {label: {operation: [] for operation in operations} for label in labels}
    for round_number in range(args.rounds):
        shift = round_number % len(versions)
        for operation in operations:
            for label, path, module in versions[shift:] + versions[:shift]:
                ns = run(path, module, args.repeats, args.target, operation)
                times[label][operation].append(ns)
        print(f"round {round_number + 1} of {args.rounds} done", file=sys.stderr)

    if args.output:
        Path(args.output).write_text(json.dumps(times, indent=1))
    if args.csv:
        write_csv(args.csv, args, versions, times, commits, started)

    base, others = labels[0], labels[1:]
    header = ["operation", "unit", base]
    for label in others:
        header += [label, f"{label} / {base}"]
    print("| " + " | ".join(header) + " |")
    print("|" + "---|" * len(header))
    for operation, base_times in times[base].items():
        row = [operation, UNITS.get(operation, "ns"), f"{statistics.median(base_times):.1f}"]
        for label in others:
            other_times = times[label][operation]
            ratios = [other / base for other, base in zip(other_times, base_times)]
            row += [f"{statistics.median(other_times):.1f}", spread(ratios)]
        print("| " + " | ".join(row) + " |")


if __name__ == "__main__":
    main()

"""Run timing.py for every method in fresh processes, rotating the order each pass."""

import os
import subprocess
import sys

from timing import METHODS


def main(out, passes, repeats, prefix=()):
    os.makedirs(out, exist_ok=True)
    uptime = lambda: subprocess.run(["uptime"], capture_output=True, text=True).stdout
    with open(f"{out}/load.txt", "w") as log:
        log.write("before " + uptime())
        for p in range(passes):
            order = METHODS[p % len(METHODS):] + METHODS[:p % len(METHODS)]
            for method in order:
                subprocess.run([*prefix, sys.executable, "timing.py", method, str(repeats), f"{out}/{method}.{p}.json"], check=True)
            log.write(f"pass {p} " + uptime())
        log.write("after " + uptime())


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), tuple(sys.argv[4:]))

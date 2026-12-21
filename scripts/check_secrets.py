"""Scan tracked files only. Print locations, never matched text or hashes."""

import json
import subprocess
import sys


def main():
    report = json.loads(subprocess.check_output(["detect-secrets", "scan"]))
    for path, problems in report["results"].items():
        for finding in problems:
            print(f"{path}:{finding['line_number']} {finding['type']}")
    return int(bool(report["results"]))


if __name__ == "__main__":
    sys.exit(main())

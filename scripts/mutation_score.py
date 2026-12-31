#!/usr/bin/env python3
"""Check the mutation score from mutmut 2.x's SQLite cache.

mutmut 2.x stores one row per mutant in ``.mutmut-cache``.  The CI job runs
``mutmut run`` first, then this script turns the cache into a threshold check.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cache", default=".mutmut-cache")
    parser.add_argument("--minimum", type=float, default=70.0)
    args = parser.parse_args()

    cache = Path(args.cache)
    if not cache.exists():
        print(f"mutmut cache not found: {cache}", file=sys.stderr)
        return 2

    connection = sqlite3.connect(f"file:{cache}?mode=ro", uri=True)
    try:
        counts = dict(connection.execute("SELECT status, count(*) FROM Mutant GROUP BY status"))
    finally:
        connection.close()

    total = sum(counts.values())
    killed = counts.get("ok_killed", 0)
    score = 100.0 * killed / total if total else 0.0
    print(f"Mutants: {total}, killed: {killed}, score: {score:.2f}%")
    print("Statuses: " + ", ".join(f"{name}={count}" for name, count in sorted(counts.items())))
    if total == 0 or score < args.minimum:
        print(f"Mutation score {score:.2f}% is below the {args.minimum:.2f}% threshold")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

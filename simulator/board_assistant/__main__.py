"""Inspect a retained offline pilot database."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from .store import board, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    parser.add_argument("view", choices=["summary", "projects", "custom"])
    args = parser.parse_args()
    with closing(sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        result = summary(db) if args.view == "summary" else board(db, args.view)
        print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

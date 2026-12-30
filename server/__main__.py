"""Local server commands.

  python -m server add-user USERNAME "Full Name"   asks for a password
  python -m server run                             http://127.0.0.1:8000, this computer only
  python -m server audit [--csv FILE]              print or export the audit log
  python -m server verify [--head SEQ:HASH]        check the log for tampering"""

import argparse
import csv
import getpass
import json
import sys
from pathlib import Path

from .store import FIELDS, Store


def main() -> None:
    ap = argparse.ArgumentParser(prog="python -m server", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", type=Path, default=Path("var/bedside.db"))
    sub = ap.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add-user")
    add.add_argument("username")
    add.add_argument("name")
    add.add_argument("--password-stdin", action="store_true", help="for scripts")
    run = sub.add_parser("run")
    run.add_argument("--port", type=int, default=8000)
    run.add_argument("--site", type=Path, default=Path("web/out-server"))
    run.add_argument("--data", type=Path, default=Path("web/data"))
    sub.add_parser("audit").add_argument("--csv", type=Path)
    sub.add_parser("verify").add_argument("--head", help="number and hash noted earlier, as SEQ:HASH")
    a = ap.parse_args()
    if a.command in ("audit", "verify") and not a.db.exists():
        sys.exit(f"No database at {a.db}.")
    store = Store(a.db)

    if a.command == "add-user":
        if a.password_stdin:
            password = sys.stdin.readline().rstrip("\n")
        else:
            password = getpass.getpass("Password: ")
            if password != getpass.getpass("Again: "):
                sys.exit("The passwords do not match.")
        try:
            store.add_user(a.username, a.name, password)
        except ValueError as e:
            sys.exit(f"Not added: {e}.")
        print(f"Added {a.username}.")
    elif a.command == "run":
        import uvicorn

        from .app import create_app
        if not (a.site / "index.html").exists() or not (a.data / "index.json").exists():
            sys.exit("Build the screen first: make server-build")
        if not store.has_users():
            sys.exit('Add someone first: uv run python -m server add-user USERNAME "Full Name"')
        hospital = json.loads((a.data / "hospital.json").read_text())["id"]
        if (owner := store.belongs_to(hospital)) != hospital:
            sys.exit(f"{a.db} holds the decisions of {owner}. Use another file for {hospital}: --db var/{hospital}.db")
        print(f"http://127.0.0.1:{a.port}")
        uvicorn.run(create_app(store, a.site, a.data, a.port), host="127.0.0.1", port=a.port, log_level="warning",
                    access_log=False)
    elif a.command == "audit":
        rows = store.entries()
        if a.csv:
            with a.csv.open("w", newline="") as f:
                w = csv.writer(f)
                w.writerow([*FIELDS, "previous", "hash"])
                # a leading =, +, - or @ would run as a formula in a spreadsheet
                w.writerows([[f"'{v}" if isinstance(v, str) and v[:1] in "=+-@" and v else v for v in
                              (r[k] for k in (*FIELDS, "previous", "hash"))] for r in rows])
            print(f"{len(rows)} entries written to {a.csv}")
        else:
            for r in rows:
                change = f": {r['before_text']!r} -> {r['after_text']!r}" if r["after_status"] else ""
                print(r["seq"], r["at"], r["name"] or "unknown", r["action"], r["admission"] or "", r["item"] or "",
                      change)
    else:
        head = None
        if a.head:
            n, _, h = a.head.partition(":")
            head = int(n), h
        try:
            seq, h = store.verify(head)
        except ValueError as e:
            sys.exit(f"PROBLEM: {e}.")
        print(f"{seq} entries, no tampering found. Note this somewhere else for a later check: {seq}:{h}")


if __name__ == "__main__":
    main()

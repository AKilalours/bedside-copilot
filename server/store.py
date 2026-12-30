"""SQLite storage. The audit log is the only record of decisions: the current state of a sentence is its latest
entry, so the two cannot disagree.

Entries cannot be changed or deleted through the database, and each one carries a hash of the one before it, so a
change made behind the database's back shows up in `verify`."""

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

SESSION_HOURS, IDLE_MINUTES = 8, 30
MAX_FAILURES, LOCK_MINUTES = 5, 5
MIN_PASSWORD = 12
GENESIS = "0" * 64
FIELDS = ("seq", "at", "username", "name", "action", "admission", "item", "before_status", "after_status",
          "before_text", "after_text", "draft")
SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (
  username TEXT PRIMARY KEY, name TEXT NOT NULL, salt BLOB NOT NULL, password BLOB NOT NULL,
  failures INTEGER NOT NULL DEFAULT 0, locked_until TEXT);
CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY, username TEXT NOT NULL REFERENCES users, started TEXT NOT NULL, seen TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS audit (
  seq INTEGER PRIMARY KEY, at TEXT NOT NULL, username TEXT, name TEXT, action TEXT NOT NULL, admission TEXT, item TEXT,
  before_status TEXT, after_status TEXT, before_text TEXT, after_text TEXT, draft TEXT,
  previous TEXT NOT NULL, hash TEXT NOT NULL UNIQUE);
CREATE INDEX IF NOT EXISTS audit_item ON audit (admission, item, seq);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit
  BEGIN SELECT RAISE(ABORT, 'the audit log cannot be changed'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit
  BEGIN SELECT RAISE(ABORT, 'the audit log cannot be changed'); END;
"""


class Conflict(Exception):
    """Someone else changed this item since the caller last read it."""


def now() -> datetime:
    return datetime.now(UTC)


def stamp(t: datetime) -> str:
    return t.isoformat(timespec="milliseconds")


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def scramble(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26)


def entry_hash(previous: str, row: dict) -> str:
    return digest(previous + json.dumps([row[k] for k in FIELDS], ensure_ascii=False, separators=(",", ":")))


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))  # readable by this computer account only
        path.chmod(0o600)
        with self.db() as db:
            db.executescript(SCHEMA)

    @contextmanager
    def db(self) -> Iterator[sqlite3.Connection]:
        """One transaction, taken for writing from the start so entries are numbered and chained in order."""
        con = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        con.row_factory = sqlite3.Row
        try:
            con.execute("PRAGMA foreign_keys = ON")
            con.execute("BEGIN IMMEDIATE")
            yield con
            if con.in_transaction:
                con.execute("COMMIT")
        except BaseException:
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise
        finally:
            con.close()

    def belongs_to(self, hospital: str) -> str:
        """A database serves one hospital, fixed the first time it runs. Returns which."""
        with self.db() as db:
            db.execute("INSERT OR IGNORE INTO settings VALUES ('hospital', ?)", (hospital,))
            return db.execute("SELECT value FROM settings WHERE name = 'hospital'").fetchone()[0]

    # ---- audit log ----
    @staticmethod
    def _log(db: sqlite3.Connection, action: str, user: dict | None = None, **values) -> dict:
        last = db.execute("SELECT seq, at, hash FROM audit ORDER BY seq DESC LIMIT 1").fetchone()
        row = dict.fromkeys(FIELDS) | values | {
            "seq": last["seq"] + 1 if last else 1, "action": action, "at": stamp(now()),
            "username": user and user["username"], "name": user and user["name"]}
        previous = last["hash"] if last else GENESIS
        row |= {"previous": previous, "hash": entry_hash(previous, row)}
        db.execute(f"INSERT INTO audit ({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values()))
        return row

    def log(self, action: str, user: dict, admission: str | None = None, item: str | None = None) -> None:
        with self.db() as db:
            self._log(db, action, user, admission=admission, item=item)

    def log_opened(self, user: dict, admission: str) -> None:
        """One page load makes several requests: record it once a minute per person and patient."""
        with self.db() as db:
            last = db.execute("SELECT at FROM audit WHERE action = 'opened record' AND username = ? AND admission = ? "
                              "ORDER BY seq DESC LIMIT 1", (user["username"], admission)).fetchone()
            if not last or datetime.fromisoformat(last["at"]) < now() - timedelta(minutes=1):
                self._log(db, "opened record", user, admission=admission)

    def entries(self, admission: str | None = None) -> list[dict]:
        with self.db() as db:
            where, args = ("WHERE admission = ?", (admission,)) if admission else ("", ())
            return [dict(r) for r in db.execute(f"SELECT * FROM audit {where} ORDER BY seq", args)]

    def verify(self, head: tuple[int, str] | None = None) -> tuple[int, str]:
        """Recompute the whole chain. Returns the last entry's number and hash, or raises ValueError.

        Someone who can write to the file could cut entries off the end or rebuild the chain. Comparing with a
        head noted earlier, kept somewhere else, catches both."""
        previous, seq, seen = GENESIS, 0, head is None
        for row in self.entries():
            seq += 1
            if row["seq"] != seq:
                raise ValueError(f"entry {seq} is missing")
            if row["previous"] != previous or row["hash"] != entry_hash(previous, row):
                raise ValueError(f"entry {seq} was changed")
            previous = row["hash"]
            seen = seen or (seq, previous) == head
        if not seen:
            raise ValueError("the log does not contain the entry noted earlier: it was cut short or rebuilt")
        return seq, previous

    # ---- decisions ----
    @staticmethod
    def _current(db: sqlite3.Connection, admission: str, item: str, draft: str) -> sqlite3.Row | None:
        return db.execute("SELECT * FROM audit WHERE admission = ? AND item = ? AND draft = ? "
                          "ORDER BY seq DESC LIMIT 1", (admission, item, draft)).fetchone()

    def decisions(self, admission: str, drafts: dict[str, str]) -> dict[str, dict]:
        """Latest entry per item, only where the draft text is still the one that was reviewed."""
        out = {}
        with self.db() as db:
            for item, draft in drafts.items():
                if row := self._current(db, admission, item, draft):
                    out[item] = decision(row)
        return out

    def decide(self, user: dict, admission: str, item: str, original: str, draft: str, status: str,
               text: str | None, version: int) -> dict:
        """Record a decision. `version` is the entry the caller last saw for this item (0 if none)."""
        with self.db() as db:
            last = self._current(db, admission, item, draft)
            if (last["seq"] if last else 0) != version:
                raise Conflict
            before_status = last["after_status"] if last else "open"
            before = last["after_text"] if last else original
            after = {"edited": text, "removed": None}.get(status, original)
            if (before_status, before) == (status, after):
                return decision(last) if last else {"status": "open", "version": 0}
            row = self._log(db, "undone" if status == "open" else status, user, admission=admission, item=item,
                            before_status=before_status, after_status=status, before_text=before, after_text=after,
                            draft=draft)
            return decision(row)

    # ---- people ----
    def add_user(self, username: str, name: str, password: str) -> None:
        if not username.isascii() or not username.replace(".", "").replace("-", "").isalnum() or not name.strip():
            raise ValueError("use letters, digits, dots and dashes for the username, and give a full name")
        if len(password) < MIN_PASSWORD:
            raise ValueError(f"use a password of at least {MIN_PASSWORD} characters")
        salt = secrets.token_bytes(16)
        with self.db() as db:
            if db.execute("SELECT 1 FROM users WHERE username = ?", (username.lower(),)).fetchone():
                raise ValueError("that username is taken")
            db.execute("INSERT INTO users (username, name, salt, password) VALUES (?, ?, ?, ?)",
                       (username.lower(), name.strip(), salt, scramble(password, salt)))

    def has_users(self) -> bool:
        with self.db() as db:
            return db.execute("SELECT 1 FROM users").fetchone() is not None

    def sign_in(self, username: str, password: str) -> str | None:
        """A session token, or None. The caller is not told whether the name, the password or a lock was the reason."""
        with self.db() as db:
            u = db.execute("SELECT * FROM users WHERE username = ?", (username.strip().lower(),)).fetchone()
        given = scramble(password, u["salt"] if u else b"0" * 16)  # same work for unknown names
        with self.db() as db:
            if u:
                u = db.execute("SELECT * FROM users WHERE username = ?", (u["username"],)).fetchone()
            locked = u and u["locked_until"] and u["locked_until"] > stamp(now())
            if not u or locked or not hmac.compare_digest(given, u["password"]):
                # an unknown name is not stored: people sometimes type a password there
                self._log(db, "sign-in failed", dict(u) if u else None)
                if u and not locked:
                    fails = u["failures"] + 1
                    lock = stamp(now() + timedelta(minutes=LOCK_MINUTES)) if fails >= MAX_FAILURES else None
                    db.execute("UPDATE users SET failures = ?, locked_until = ? WHERE username = ?",
                               (0 if lock else fails, lock, u["username"]))
                return None
            token = secrets.token_urlsafe(32)
            db.execute("UPDATE users SET failures = 0, locked_until = NULL WHERE username = ?", (u["username"],))
            db.execute("DELETE FROM sessions WHERE started < ?", (stamp(now() - timedelta(hours=SESSION_HOURS)),))
            db.execute("INSERT INTO sessions VALUES (?, ?, ?, ?)",
                       (digest(token), u["username"], stamp(now()), stamp(now())))
            self._log(db, "signed in", dict(u))
            return token

    def session(self, token: str) -> dict | None:
        with self.db() as db:
            s = db.execute("SELECT username, name, started, seen FROM sessions JOIN users USING (username) "
                           "WHERE token = ?", (digest(token),)).fetchone()
            if not s:
                return None
            if s["started"] < stamp(now() - timedelta(hours=SESSION_HOURS)) \
                    or s["seen"] < stamp(now() - timedelta(minutes=IDLE_MINUTES)):
                db.execute("DELETE FROM sessions WHERE token = ?", (digest(token),))
                return None
            db.execute("UPDATE sessions SET seen = ? WHERE token = ?", (stamp(now()), digest(token)))
            return {"username": s["username"], "name": s["name"]}

    def sign_out(self, token: str, user: dict) -> None:
        with self.db() as db:
            db.execute("DELETE FROM sessions WHERE token = ?", (digest(token),))
            self._log(db, "signed out", user)


def decision(row) -> dict:
    return {"status": row["after_status"], "text": row["after_text"], "by": row["name"], "at": row["at"],
            "version": row["seq"]}

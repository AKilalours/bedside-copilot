import json
import sqlite3
import stat
import subprocess
import sys
import threading
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

import server.store as st
from server.app import COOKIE, create_app
from server.store import Conflict, Store, digest, entry_hash

HOST = "http://127.0.0.1:8000"
PASSWORD = "sample-pass-phrase"
DRAFT = {
    "id": "ADM-001",
    "notes": {
        "discharge": [
            {"id": "d-1", "text": "Potassium was 2.6.", "sources": ["O/1"]},
            {"id": "d-2", "text": "Went home.", "sources": ["E/1"]},
        ],
        "progress": [],
    },
    "gaps": [{"title": "Potassium low", "question": "What?", "sources": ["O/1"]}],
}


@pytest.fixture(scope="module")
def filled(tmp_path_factory):
    """A database with two people in it: password hashing is slow on purpose, so do it once."""
    path = tmp_path_factory.mktemp("db") / "seed.db"
    s = Store(path)
    s.add_user("dana", "Dana Lee", PASSWORD)
    s.add_user("omar", "Omar Reyes", PASSWORD)
    return path.read_bytes()


@pytest.fixture
def store(tmp_path, filled):
    (tmp_path / "t.db").write_bytes(filled)
    return Store(tmp_path / "t.db")


@pytest.fixture
def site(tmp_path):
    data, web = tmp_path / "data", tmp_path / "site"
    data.mkdir()
    (data / "ADM-001.json").write_text(json.dumps(DRAFT))
    for name in ("index.html", "ADM-001/index.html", "ADM-001/index.txt", "_next/static/a.js", "404.html"):
        (web / name).parent.mkdir(parents=True, exist_ok=True)
        (web / name).write_text(name)
    (tmp_path / "secret.txt").write_text("secret")
    return web, data


@pytest.fixture
def connect(store, site):
    app = create_app(store, *site, 8000)

    def go(who: str | None = "dana") -> TestClient:
        c = TestClient(app, base_url=HOST, headers={"origin": HOST}, follow_redirects=False)
        if who:
            r = c.post("/api/sign-in", content=f"username={who}&password={PASSWORD}")
            assert r.headers["location"] == "/"
        return c

    return go


D1 = "/api/admissions/ADM-001/decisions/d-1"


def put(c, status, version=0, text=None, url=D1, shown=None):
    known = {"d-1": "Potassium was 2.6.", "d-2": "Went home.", "gap-0": "Potassium low"}
    shown = shown or known.get(url.rsplit("/", 1)[1], "")
    return c.put(url, json={"status": status, "version": version, "text": text, "shown": shown})


def changes(store):
    return [
        (r["name"], r["action"], r["item"], r["before_text"], r["after_text"])
        for r in store.entries()
        if r["after_status"]
    ]


def test_every_step_is_logged_with_who_when_before_and_after(connect, store):
    dana, omar = connect("dana"), connect("omar")
    v = put(dana, "edited", 0, " Potassium was low. ").json()["version"]
    v = put(omar, "accepted", v).json()["version"]
    v = put(dana, "removed", v).json()["version"]
    put(omar, "open", v)
    first, better = "Potassium was 2.6.", "Potassium was low."
    assert changes(store) == [
        ("Dana Lee", "edited", "d-1", first, better),
        ("Omar Reyes", "accepted", "d-1", better, first),
        ("Dana Lee", "removed", "d-1", first, None),
        ("Omar Reyes", "undone", "d-1", None, first),
    ]
    times = [r["at"] for r in store.entries()]
    assert times == sorted(times) and all(t.endswith("+00:00") for t in times)
    assert store.verify()[0] == len(times)


def test_saved_decisions_come_back(connect):
    put(connect("dana"), "edited", 0, "New words.")
    got = connect("omar").get("/api/admissions/ADM-001/decisions").json()
    assert got["d-1"] | {"at": 0, "version": 0} == {
        "status": "edited",
        "text": "New words.",
        "by": "Dana Lee",
        "at": 0,
        "version": 0,
    }


def test_second_reviewer_cannot_overwrite_without_seeing_the_first(connect, store):
    dana, omar = connect("dana"), connect("omar")
    put(dana, "edited", 0, "Dana's words.")
    r = put(omar, "accepted", 0)
    assert r.status_code == 409 and r.json()["current"]["text"] == "Dana's words."
    assert len(changes(store)) == 1
    assert put(omar, "accepted", r.json()["current"]["version"]).status_code == 200


def test_simultaneous_saves_leave_one_winner_and_an_intact_chain(store):
    user, wins = {"username": "dana", "name": "Dana Lee"}, []

    def save(i):
        try:
            store.decide(user, "ADM-001", "d-1", "x", "m", "edited", f"text {i}", 0)
            wins.append(i)
        except Conflict:
            pass

    threads = [threading.Thread(target=save, args=(i,)) for i in range(12)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(wins) == 1
    store.verify()


def test_repeating_the_same_decision_adds_nothing(connect, store):
    c = connect()
    v = put(c, "accepted").json()["version"]
    assert put(c, "accepted", v).json()["version"] == v
    assert len(changes(store)) == 1


def test_a_changed_draft_does_not_inherit_old_decisions(connect, store, site):
    put(connect(), "accepted")
    new = json.loads(json.dumps(DRAFT))
    new["notes"]["discharge"][0]["text"] = "Potassium was 3.9."
    (site[1] / "ADM-001.json").write_text(json.dumps(new))
    c = TestClient(create_app(store, *site, 8000), base_url=HOST, headers={"origin": HOST})
    c.cookies.set(COOKIE, store.sign_in("dana", PASSWORD))
    assert c.get("/api/admissions/ADM-001/decisions").json() == {}
    assert put(c, "accepted").status_code == 412  # a page still showing the old draft
    assert put(c, "accepted", shown="Potassium was 3.9.").status_code == 200
    assert changes(store)[-1][3] == "Potassium was 3.9."


@pytest.mark.parametrize(
    ("status", "text", "item"),
    [
        ("edited", None, "d-1"),
        ("edited", "  ", "d-1"),
        ("accepted", "sneaky", "d-1"),
        ("dismissed", None, "d-1"),
        ("accepted", None, "gap-0"),
        ("signed", None, "d-1"),
        ("edited", "x" * 2001, "d-1"),
    ],
)
def test_decisions_that_make_no_sense_are_refused(connect, store, status, text, item):
    assert put(connect(), status, 0, text, f"/api/admissions/ADM-001/decisions/{item}").status_code == 422
    assert changes(store) == []


def test_unknown_items_and_extra_fields_are_refused(connect):
    c = connect()
    assert put(c, "accepted", url="/api/admissions/ADM-001/decisions/d-99").status_code == 404
    assert c.get("/api/admissions/ADM-999/decisions").status_code == 404
    assert (
        c.put(
            D1, json={"status": "accepted", "version": 0, "shown": "Potassium was 2.6.", "before_text": "forged"}
        ).status_code
        == 422
    )


def test_gap_can_be_dismissed_and_restored(connect, store):
    c, url = connect(), "/api/admissions/ADM-001/decisions/gap-0"
    put(c, "open", put(c, "dismissed", url=url).json()["version"], url=url)
    assert [x[1] for x in changes(store)] == ["dismissed", "undone"]


def test_the_log_cannot_be_changed_through_the_database(connect, store):
    put(connect(), "accepted")
    with sqlite3.connect(store.path) as db:
        for sql in ("UPDATE audit SET name = 'x'", "DELETE FROM audit"):
            with pytest.raises(sqlite3.IntegrityError, match="cannot be changed"):
                db.execute(sql)


def tamper(store, *sql):
    db = sqlite3.connect(store.path)
    db.execute("DROP TRIGGER audit_no_update")
    db.execute("DROP TRIGGER audit_no_delete")
    for s in sql:
        db.execute(s)
    db.commit()
    db.close()


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE audit SET name = 'Someone Else' WHERE seq = 2",
        "UPDATE audit SET after_text = 'x' WHERE seq = 2",
        "UPDATE audit SET at = '2020-01-01' WHERE seq = 3",
        "DELETE FROM audit WHERE seq = 2",
    ],
)
def test_tampering_with_the_file_is_detected(connect, store, sql):
    v = put(connect(), "accepted").json()["version"]
    put(connect("omar"), "removed", v)
    store.verify()
    tamper(store, sql)
    with pytest.raises(ValueError, match="changed|missing"):
        store.verify()


def test_a_shortened_or_rebuilt_log_is_caught_only_with_an_earlier_head(connect, store):
    put(connect(), "accepted")
    head = store.verify()
    put(connect("omar"), "removed", head[0])
    assert store.verify(head)[0] > head[0]
    tamper(store, f"DELETE FROM audit WHERE seq >= {head[0]}")
    store.verify()
    with pytest.raises(ValueError, match="cut short"):
        store.verify(head)
    row = store.entries()[0] | {"name": "Someone Else"}
    tamper_sql = f"UPDATE audit SET name = 'Someone Else', hash = '{entry_hash(row['previous'], row)}' WHERE seq = 1"
    db = sqlite3.connect(store.path)
    db.executescript("DROP TRIGGER IF EXISTS audit_no_update; DROP TRIGGER IF EXISTS audit_no_delete;")
    db.execute("DELETE FROM audit WHERE seq > 1")
    db.execute(tamper_sql)
    db.commit()
    db.close()
    store.verify()
    with pytest.raises(ValueError, match="rebuilt"):
        store.verify(head)


def test_nothing_is_served_without_signing_in(connect):
    c = connect(None)
    for path in ("/", "/ADM-001/", "/ADM-001/index.txt", "/anything"):
        assert (r := c.get(path)).status_code == 303 and r.headers["location"] == "/sign-in"
    for path in ("/api/me", "/api/admissions/ADM-001/decisions", "/api/admissions/ADM-001/history"):
        assert c.get(path).status_code == 401
    assert put(c, "accepted").status_code == 401
    assert c.get("/_next/static/a.js").status_code == 200
    assert c.get("/_next/static/../../ADM-001/index.txt").status_code in (303, 404)
    assert c.get("/_next/static/%2e%2e/%2e%2e/ADM-001/index.txt").status_code in (303, 404)


def test_files_outside_the_site_are_not_served(connect):
    for path in (
        "/../secret.txt",
        "/%2e%2e/secret.txt",
        "/..%2fsecret.txt",
        "/_next/static/%2e%2e/%2e%2e/%2e%2e/secret.txt",
    ):
        assert "secret" not in connect().get(path).text.replace("secret.txt", "")


def test_requests_from_other_sites_are_refused(connect, store):
    c = connect()
    assert (
        c.put(
            D1,
            json={"status": "accepted", "version": 0, "shown": "Potassium was 2.6."},
            headers={"origin": "http://evil.example"},
        ).status_code
        == 403
    )
    assert c.get("/api/me", headers={"host": "evil.example:8000"}).status_code == 400
    del c.headers["origin"]
    assert put(c, "accepted").status_code == 403
    assert changes(store) == []


def test_session_cookie_and_sign_out(connect, store):
    c = connect(None)
    r = c.post("/api/sign-in", content=f"username=DANA&password={PASSWORD}")
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    token = c.cookies[COOKIE]
    assert token not in store.path.read_bytes().decode("latin-1") and PASSWORD.encode() not in store.path.read_bytes()
    assert c.get("/api/me").json() == {"name": "Dana Lee"}
    c.post("/api/sign-out")
    c.cookies.set(COOKIE, token)
    assert c.get("/api/me").status_code == 401


@pytest.mark.parametrize("wait", [timedelta(minutes=31), timedelta(hours=9)])
def test_sessions_end(connect, monkeypatch, wait):
    c, later = connect(), st.now() + wait
    monkeypatch.setattr(st, "now", lambda: later)
    assert c.get("/api/me").status_code == 401


def test_repeated_wrong_passwords_lock_the_name_for_a_while(store, monkeypatch):
    assert store.sign_in("nobody", PASSWORD) is None
    assert [store.sign_in("dana", "wrong") for _ in range(5)] == [None] * 5
    assert store.sign_in("dana", PASSWORD) is None
    later = st.now() + timedelta(minutes=6)
    monkeypatch.setattr(st, "now", lambda: later)
    assert store.sign_in("dana", PASSWORD)
    rows = store.entries()
    assert rows[0]["username"] is None and sum(r["action"] == "sign-in failed" for r in rows) == 7


def test_opening_and_copying_a_record_are_logged_once(connect, store):
    c = connect()
    c.get("/ADM-001/")
    c.get("/ADM-001/index.txt")
    assert c.post("/api/admissions/ADM-001/copied", json={"note": "discharge"}).status_code == 200
    assert [(r["action"], r["item"]) for r in store.entries("ADM-001")] == [
        ("opened record", None),
        ("copied note", "discharge"),
    ]
    assert [r["action"] for r in c.get("/api/admissions/ADM-001/history").json()] == ["copied note", "opened record"]


def test_responses_are_not_cached_and_the_file_is_private(connect, store):
    r = connect().get("/ADM-001/")
    assert r.headers["referrer-policy"] == "same-origin"  # stricter, and browsers hide the origin of the sign-in form
    assert r.headers["cache-control"] == "no-store" and "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert stat.S_IMODE(store.path.stat().st_mode) == 0o600


def test_weak_or_duplicate_users_are_refused(store):
    for args in (
        ("new", "New Person", "short"),
        ("dana", "Dana Two", PASSWORD),
        ("a b", "Name", PASSWORD),
        ("new", " ", PASSWORD),
    ):
        with pytest.raises(ValueError):
            store.add_user(*args)


def test_commands(store, tmp_path):
    user = {"username": "dana", "name": "Dana Lee"}
    store.decide(user, "ADM-001", "d-1", "x", digest("x"), "edited", "=1+1", 0)

    def run(*args):
        return subprocess.run(
            [sys.executable, "-m", "server", "--db", str(store.path), *args], capture_output=True, text=True
        )

    done = run("verify")
    assert done.returncode == 0 and "1 entries" in done.stdout
    head = done.stdout.strip().rsplit(" ", 1)[1]
    assert run("verify", "--head", head).returncode == 0
    assert run("audit", "--csv", str(tmp_path / "log.csv")).returncode == 0
    assert "'=1+1" in (tmp_path / "log.csv").read_text()
    tamper(store, "UPDATE audit SET name = 'x'")
    assert run("verify").returncode == 1


def test_a_database_serves_one_hospital(store):
    assert store.belongs_to("hospital-a") == "hospital-a"
    assert store.belongs_to("hospital-b") == "hospital-a"

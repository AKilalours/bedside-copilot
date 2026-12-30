"""Shared scoring helpers: load a split, lock the held-out set to one run, confidence intervals."""

import hashlib
import json
import random
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

DATA, RESULTS = Path("data"), Path("results")


def load(split: str) -> dict[str, dict[str, bytes]]:
    """{admission: {file name: bytes}}, checked against the frozen manifest."""
    frozen = json.loads((DATA / "manifest.json").read_text())["admissions"]
    out = {}
    for adm, row in sorted(frozen.items()):
        if row["split"] != split:
            continue
        root = DATA / "generated" / split / adm
        files = {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}
        h = hashlib.sha256()
        for name in sorted(files):
            h.update(name.encode() + b"\0" + files[name] + b"\0")
        if h.hexdigest() != row["sha256"]:
            sys.exit(f"{adm} does not match data/manifest.json. Run `make data`.")
        out[adm] = files
    return out


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()


def result_path(phase: str, split: str) -> Path:
    """Dev can be scored any time. Held-out needs committed code and is refused once a result exists."""
    path = RESULTS / f"{phase}_{split}.json"
    if split == "heldout":
        if path.exists():
            sys.exit(f"{path} exists: the held-out set was already scored and is scored once only.")
        if git("status", "--porcelain"):
            sys.exit("Commit everything first, so the held-out score belongs to one version of the code.")
    return path


def save(path: Path, result: dict) -> None:
    RESULTS.mkdir(exist_ok=True)
    head = {"commit": git("rev-parse", "HEAD"), "scored_at": datetime.now(UTC).isoformat(timespec="seconds")}
    with path.open("x" if "heldout" in path.name else "w") as f:
        f.write(json.dumps((head if "heldout" in path.name else {}) | result, indent=1) + "\n")
    print(json.dumps(result, indent=1))


def wilson(hit: int, n: int, z: float = 1.96) -> list[float]:
    p, d = hit / n, 1 + z * z / n
    mid, half = (p + z * z / (2 * n)) / d, z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return [round(max(0, mid - half), 3), round(min(1, mid + half), 3)]


def rate(pairs: list[tuple[int, int]]) -> dict:
    """(hits, total) per admission -> rate with a 95% interval, as fixed in docs/eval-plan.md."""
    hit, n = sum(a for a, _ in pairs), sum(b for _, b in pairs)
    if not n:
        return {"value": None, "hits": 0, "of": 0}
    if n < 30:
        ci, how = wilson(hit, n), "wilson"
    else:
        rng, vals = random.Random(1), []
        for _ in range(2000):
            draw = rng.choices(pairs, k=len(pairs))
            total = sum(b for _, b in draw)
            if total:
                vals.append(sum(a for a, _ in draw) / total)
        vals.sort()
        ci, how = [round(vals[int(len(vals) * 0.025)], 3), round(vals[int(len(vals) * 0.975) - 1], 3)], "bootstrap"
    return {"value": round(hit / n, 4), "hits": hit, "of": n, "ci95": ci, "ci": how}

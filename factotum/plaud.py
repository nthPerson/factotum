"""The Plaud CLI as a source (SPEC.md §6 "Plaud"). Transcripts and summaries come to disk through
`plaud … -o`, never through a tool result, so the 40 KB MCP spill cannot happen.

    locate(cfg, subject, date)         -> Recording | None   (plaud search, within ±1 day of the mail or the title's MM-DD;
                                                             `taken=` refuses a keyword hit already spoken for)
    details(cfg, id)                   -> {name, start_at, created_at, duration, …}
    fetch_files(cfg, id, dest_dir)     -> Files(summary, transcript)
"""
from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from . import config as C

_LINE = re.compile(r"^\s*(?P<id>\S+)\s{2,}(?P<name>.+?)\s{2,}(?P<date>\d{4}-\d{2}-\d{2})\s{2,}(?P<dur>\S+)\s*$")
_KV = re.compile(r"^\s*(?P<k>[a-z_]+):\s*(?P<v>.*?)\s*$")
_ID = re.compile(r"^[A-Za-z0-9_\-]{6,64}$")   # Plaud ids look like of_<32 hex>; anything else never reaches the CLI


def _checked_id(rec_id: str) -> str:
    if not _ID.match(rec_id or "") or rec_id.startswith("-"):
        raise PlaudError(f"not a Plaud recording id: {rec_id!r}")
    return rec_id


class PlaudError(RuntimeError):
    pass


@dataclass
class Recording:
    id: str
    name: str
    date: str


@dataclass
class Files:
    summary: Path
    transcript: Path


def _cli(cfg: dict) -> str:
    return str(C.get(cfg, "sources.plaud.cli", "plaud"))


def _run(cfg: dict, args: list[str], run_=subprocess.run, timeout: int = 120) -> str:
    try:
        res = run_([_cli(cfg)] + args, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError as e:
        raise PlaudError(f"plaud CLI not found ({e}): the service runs with systemd's minimal PATH, so set sources.plaud.cli "
                         "in config to the absolute path (`which plaud`); docs/SETUP.md §9") from e
    except subprocess.TimeoutExpired as e:
        raise PlaudError(f"plaud {args[0]} timed out after {timeout}s") from e
    if res.returncode != 0:
        raise PlaudError(f"plaud {args[0]} exited {res.returncode}: {(res.stderr or res.stdout or '')[-300:]}")
    return res.stdout or ""


def subject_prefixes(cfg: dict) -> list[str]:
    """`sources.plaud.subject_prefix` as a list, longest first: a string or a list of strings, since Plaud
    renamed its mail from "[Plaud-AutoFlow] …" to "[Plaud] …" on 2026-12-10. Empty means no prefix check."""
    raw = C.get(cfg, "sources.plaud.subject_prefix", "") or ""
    items = raw if isinstance(raw, (list, tuple)) else [raw]
    return sorted({str(p).strip() for p in items if str(p or "").strip()}, key=len, reverse=True)


def matching_prefix(cfg: dict, subject: str) -> str | None:
    """The configured prefix the subject starts with (case ignored), "" when none is configured, else None."""
    prefixes = subject_prefixes(cfg)
    if not prefixes:
        return ""
    s = (subject or "").lower()
    return next((p for p in prefixes if s.startswith(p.lower())), None)


def strip_subject(cfg: dict, subject: str) -> str:
    s = re.sub(r"\s+", " ", subject or "").strip()
    prefix = matching_prefix(cfg, s)
    if prefix:
        s = s[len(prefix):].strip()
    return s


def parse_search(out: str) -> list[Recording]:
    recs = []
    for line in out.splitlines():
        m = _LINE.match(line)
        if m and not line.lstrip().startswith("-"):
            recs.append(Recording(m["id"], m["name"].strip(), m["date"]))
    return recs


TITLE_DAY_REACH = 7           # how many days before its mail a recording's title day may lie and still widen the search (2026-12-10)
_TITLE_DAY = re.compile(r"^(\d{2})-(\d{2})\b")


def title_day(title: str, received_date: str) -> date | None:
    """The day a title's leading MM-DD names, in the year that puts it on or before the mail's day, when it
    lies at most TITLE_DAY_REACH days before it; else None. Plaud names a recording by its own day, and its
    mail can come days later (2026-12-10: three 12-08 recordings were mailed on 12-10)."""
    m = _TITLE_DAY.match(title or "")
    if not m:
        return None
    d = date.fromisoformat(received_date[:10])
    for year in (d.year, d.year - 1):
        try:
            day = date(year, int(m[1]), int(m[2]))
        except ValueError:
            return None
        if day <= d:
            return day if (d - day).days <= TITLE_DAY_REACH else None
    return None


def locate(cfg: dict, subject: str, received_date: str, run_=subprocess.run, taken=None) -> Recording | None:
    """The recording a Plaud mail announces: same title, within a day of the mail, or of the day the title
    names when the mail came late. Plaud's mail never carries the id, so the title is the join (the id
    becomes the durable key from here on). Returns None rather than guessing when nothing matches.
    When no title matches exactly, a hit of the title's longest words is taken, the newest: that finds a
    recording Plaud renamed after mailing. `taken` (optional, a callable on a Recording; the trigger passes
    `sync_file.spoken_for`) refuses such a fallback hit when the recording is spoken for; a keyword whose
    hits are all refused counts as no hit. An exact title match is never refused. Without `taken`, as before."""
    title = strip_subject(cfg, subject)
    d = date.fromisoformat(received_date[:10])
    start = min(d, title_day(title, received_date) or d)
    lo, hi = (start - timedelta(days=1)).isoformat(), (d + timedelta(days=1)).isoformat()
    keywords = [title]
    words = sorted((w for w in re.findall(r"[A-Za-z][A-Za-z\-']{4,}", title)), key=len, reverse=True)
    keywords += words[:2]
    # The subject is attacker-controlled mail text: never let it start a CLI flag.
    keywords = [k for k in (re.sub(r"^[\s\-]+", "", kw) for kw in keywords) if k and not k.startswith("-")]
    for kw in keywords:
        recs = [r for r in parse_search(_run(cfg, ["search", kw, "--from", lo, "--to", hi, "--max", "50"], run_)) if lo <= r.date <= hi]
        if not recs:
            continue
        exact = [r for r in recs if r.name.lower() == title.lower()]
        pool = exact or ([r for r in recs if not taken(r)] if taken is not None else recs)
        if not pool:
            continue
        pool.sort(key=lambda r: r.date, reverse=True)
        return pool[0]
    return None


_DUR = re.compile(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?")


def duration_seconds(text) -> int | None:
    """Plaud's length as seconds: "1m39s" -> 99, "9h05m" -> 32700, "90" -> 90; a form not known -> None."""
    if not isinstance(text, str) or not text.strip() or len(text) > 20:
        return None
    t = text.strip()
    if t.isascii() and t.isdigit():
        return int(t)
    m = _DUR.fullmatch(t)
    if not m or not any(m.groups()):
        return None
    h, mi, sec = (int(g) if g else 0 for g in m.groups())
    return h * 3600 + mi * 60 + sec


def details(cfg: dict, rec_id: str, run_=subprocess.run) -> dict:
    out = _run(cfg, ["file", _checked_id(rec_id)], run_)
    d: dict = {}
    for line in out.splitlines():
        m = _KV.match(line)
        if m:
            d[m["k"]] = m["v"]
    if "id" not in d:
        raise PlaudError(f"plaud file {rec_id}: no details in output: {out[-200:]}")
    return d


def fetch_files(cfg: dict, rec_id: str, dest: Path, run_=subprocess.run) -> Files:
    rec_id = _checked_id(rec_id)
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    summary, transcript = dest / "summary.md", dest / "transcript.md"
    _run(cfg, ["summary", rec_id, "-o", str(summary)], run_)
    _run(cfg, ["transcript", rec_id, "-o", str(transcript)], run_, timeout=300)
    for p in (summary, transcript):
        if not p.exists():
            raise PlaudError(f"plaud did not write {p.name}")
    return Files(summary, transcript)

"""Task stats stage 2: what leaves the machine (design §13.3, §13.4, §14). The preview, Confirm, Publish, Download, the folder
writer, the zip, the `stats_publishes` record and the staleness reminder.

    current(conn, cfg, today)        the bundle as it would be published now (stats_public.bundle), or None with nothing visible
    overview(conn, cfg, today)       GET /api/stats/public (and GET /api/settings' `stats_public`): read only
    preview(conn, cfg, today)        GET /api/stats/public/preview: the bundle's hash, sizes, what is withheld, new, changed
    confirm(w, cfg, b, sha=, how=)   POST …/confirm: ONE caller, its route; a single-use token bound to the hash, how and folder
    take(w, cfg, b, token, how=)     the publish and download routes: the token checked and used, the `egress` row written
    write_folder(cfg, b)             ONE caller, the publish route: the files into the owner's folder, through one descriptor
    zip_bytes(b)                     ONE caller, the download route: the four files as a deterministic zip
    record(w, cfg, b, how=, …)       one `stats_publishes` row: what was public when
    stale / stale_job / brief_line / later   the reminder (§14)

What leaves is the bundle's bytes only, and only after the owner's two taps: Confirm mints a token (only its SHA-256 kept, five
minutes, single use, bound to the bundle's hash, the how and the folder); Publish or Download takes it, writes the `egress`
row and COMMITS before the first byte is written or handed out (a failed row writes nothing). Factotum never runs `git` or
any program, never commits and never pushes: it writes files into a folder of his site's clone, and his own commit and push
are the boundary. Nothing here is reachable by a model (no tool, no voice turn, no chat proposal, no connector).

The folder is opened once (`O_DIRECTORY | O_NOFOLLOW`); every read, write, rename and removal is relative to that
descriptor and never follows a link; every target is checked before anything is written; each file is written to a
temporary name (`O_CREAT | O_EXCL | O_NOFOLLOW`, 0644, synced) and renamed into place; data first, pages next, removals, the
manifest last; only a file the previous manifest lists, with the hash it recorded, that this build no longer makes is
removed. A crash between files leaves a folder the next Publish repairs.

An `aggregate` project's internal name is said to him only in the preview's `private` and `changed` keys and in the
overview (his Settings); never in the confirmation, a file, the zip, the egress row, a push or the brief's line."""
from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import re
import secrets
import stat
import threading
import zipfile
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import config as C, definitions, egress, highlights, notify, stats, stats_public as SP, visibility as V
from .db import begin_write, get_settings, now_iso, set_setting

TOKEN_S, TOKEN_KEY = 300, "state.stats.publish_token"   # {hash, sha, how, folder, exp}: only the token's SHA-256; a newer confirm replaces it
PUBLISHED_KEY, TOLD_KEY = "state.stats.published", "state.stats.stale_told"   # {at, sha, fp, label} / {sha, fp, at, until}
HOWS, TAG, PATH, TTL = ("folder", "download"), "stats", "/stats/publish", 86400
DEFAULT_LABEL = "publish folder"                         # dest when stats.publish.label is absent
CLOCK_SLACK_S = 60                                       # a token dated this far in the future is still read as fresh
STALE_MIN = 7                                            # config.MINIMA["stats.publish.stale_days"]
MANIFEST_MAX = 65_536                                    # a manifest larger than this is not one Factotum wrote
READ_MAX = 4_000_000                                     # a file read back to compare is read at most this far
TMP_PREFIX = ".factotum-tmp-"                            # the writer's temporary names: this prefix and 16 hex (`_put`)
TMP_RE = re.compile(r"\.factotum-tmp-[0-9a-f]{16}")
OWN = frozenset(SP.PAGES) | {SP.DATA}                    # the bundle's own file names beside the manifest
PREVIEW_FILES = {"index.html": "text/html; charset=utf-8", "card.html": "text/html; charset=utf-8",
                 "stats.json": "application/json; charset=utf-8"}
PREVIEW_HEADERS = {"Content-Security-Policy": "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:",
                   "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"}
ZIP_TIME = (1980, 1, 1, 0, 0, 0)
SNIPPET = ('<iframe src="stats/card.html" title="Work record at a glance" loading="lazy"\n'
           '        style="width:100%;height:260px;border:0"></iframe>\n'
           '<p><a href="stats/">The full work record</a></p>')

# Every fixed sentence of this module (D: the design's line; the rest the planner's), read by the forbidden-words test.
WORDS = {
    "stale": "The numbers changed since your preview.",                                           # D 2488
    "no_title": "Set stats.public.title in your config file before publishing.",
    "no_folder": "Set stats.publish.folder in your config file to publish into a folder.",
    "nothing_visible": "No project is set to detail or aggregate, so there is nothing to publish.",
    "refused": "The page cannot be built now; open the preview to see why.",
    "bad_sha": "sha is the hash the preview showed.",
    "bad_how": "how is folder or download.",
    "bad_token": "token is the confirmation's token.",
    "token": "That confirmation was used or replaced; confirm again.",
    "lapsed": "That confirmation is more than five minutes old; confirm again.",
    "busy": "Another Publish or Download is under way; try again in a moment.",
    "foreign": "This folder holds files Factotum did not write.",                                 # D 2531
    "partial": "An earlier Publish stopped part way; empty this folder, then publish again.",
    "not_in_repo": "The folder is not inside stats.publish.repo.",
    "repo_not_absolute": "stats.publish.repo must be an absolute path.",
    "bad_manifest": "This folder's .factotum-publish.json is not one Factotum wrote.",
    "newer": "This folder was written by a newer Factotum; this one will not overwrite it.",
    "check_build": "This folder holds a check build; empty it before publishing there.",
    "not_plain": "A file Factotum writes in this folder is a link or not a plain file; nothing was written.",
    "no_safe_calls": "This system cannot write the folder safely: it lacks {what}; nothing was written.",
    "moved": "The folder changed while it was being opened; nothing was written.",
    # the confirmation
    "where_folder": "Publish writes {files} into {path}.",
    "where_download": "Download hands a zip to this browser holding {files}.",
    "no_git": "Factotum does not commit or push. Everything in this folder becomes public when you push it.",
    "versions": "Your repository keeps every version of this page.",
    "zip_public": "Everything in the zip becomes public where you put it.",
    "named": "Shown by name: {labels}.",
    "named_none": "No project is shown by name.",
    "unnamed": "Counted without a name: {n} projects.",
    "unnamed_one": "Counted without a name: 1 project.",
    "not_counted": "Not counted: {n} projects.",
    "not_counted_one": "Not counted: 1 project.",
    "first_time": "Appearing for the first time: {names}.",
    "data_on": "The data file stats.json is written too, because the page may be indexed.",
    "data_off": "The data file is left out because the page is not to be indexed. Download holds it.",   # D 2396
    "data_zip": "The zip holds the data file stats.json too.",
    # after a Publish
    "nothing": "Nothing changed: there is nothing to commit.",                                     # D 2541
    "written": "Written: {files}.",
    "removed": "Removed: {files}.",
    "unchanged": "Unchanged: {files}.",
    "next": "Look at the changes in your repository, then add, commit and push. Your host may take some minutes.",
    "snippet": "Paste this once into your own page:",
    # the reminder
    "push_title": "Your public work record",
    "push_body": "It is {days} days old and its numbers have changed. Tap to preview it.",
    "push_body_one": "It is 1 day old and its numbers have changed. Tap to preview it.",
    "brief": "Your public work record is {days} days old and its numbers have changed. Preview it: {link}.",   # D 2579
    "brief_one": "Your public work record is 1 day old and its numbers have changed. Preview it: {link}.",
    "log_pushed": "public work record stale ({why}, {days} days): told by {how}",
    "log_nothing": "nothing delivered: {why} (public work record stale, {why_code}, {days} days)",
    "no_ntfy": "ntfy is off or has no topic",
    "no_app": "the app has no device that took it",
    "no_provider": "no provider chosen",
}
WHYS = ("withdrawn", "unnamed", "changed")               # stale's reasons, in the order they are said


class Busy(Exception):
    """Another Publish or Download holds the process's one hold."""


class Refused(Exception):
    """A refusal said to him: `status` 400 or 409, `why` a code, the message a sentence of WORDS (or a folder reason of
    stats_public.WORDS)."""

    def __init__(self, why: str, status: int = 409, text: str | None = None):
        super().__init__(text if text is not None else WORDS[why])
        self.why, self.status = why, status


_HOLD = threading.Lock()


@contextmanager
def held():
    """One Publish or Download at a time in this process: a second raises Busy (the route answers 409 busy)."""
    if not _HOLD.acquire(blocking=False):
        raise Busy()
    try:
        yield
    finally:
        _HOLD.release()


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(d: datetime) -> str:
    return d.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _when(v) -> datetime | None:
    if not isinstance(v, str):
        return None
    try:
        d = datetime.fromisoformat(v)
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---- reading -------------------------------------------------------------------------------------------------------------------

def _setting(conn, key: str):
    r = conn.execute("SELECT value_json FROM settings WHERE key = ?", (key,)).fetchone()
    if r is None:
        return None
    try:
        return json.loads(r[0])
    except (TypeError, ValueError):
        return None


def _drop(w, key: str) -> None:
    w.execute("DELETE FROM settings WHERE key = ?", (key,))


def _str(cfg, key: str) -> str | None:
    v = C.get(cfg or {}, key, None)
    return v.strip() if isinstance(v, str) and v.strip() else None


def folder_path(cfg) -> str | None:
    return _str(cfg, "stats.publish.folder")


def label(cfg) -> str:
    """How the owner names the folder (stats.publish.label), else DEFAULT_LABEL: an egress row's `dest`, never the path."""
    return _str(cfg, "stats.publish.label") or DEFAULT_LABEL


def stale_days(cfg) -> int:
    v = C.value(cfg, "stats.publish.stale_days")
    return max(STALE_MIN, v) if isinstance(v, int) and not isinstance(v, bool) else C.DEFAULTS["stats.publish.stale_days"]


def _visible(cfg) -> bool:
    return any(s.setting in ("detail", "aggregate") for s in V.of(cfg, "public").values())


def current(conn, cfg, today: date) -> SP.Bundle | None:
    """The bundle Publish would write now, or None when no project is detail or aggregate (nothing is built then)."""
    if not V.problems(cfg, "public") and not _visible(cfg):
        return None
    return SP.bundle(conn, cfg, today)


def _task_projects(conn) -> list[str]:
    return sorted({r["project"] for r in stats._select(conn, "SELECT DISTINCT project FROM tasks WHERE project IS NOT NULL")
                   if isinstance(r["project"], str) and r["project"].strip()})


def _split(conn, cfg) -> tuple[list[tuple[str, str]], list[str], list[str]]:
    """(named [(internal name, public label)], unnamed [internal names], not counted [internal names]) for the public page:
    every configured project, and every project a task names that the config does not list (not counted)."""
    shown = V.of(cfg, "public")
    named = sorted((n, s.label) for n, s in shown.items() if s.setting == "detail" and s.label)
    unnamed = sorted(n for n, s in shown.items() if s.setting == "aggregate" or (s.setting == "detail" and not s.label))
    gone = sorted(n for n, s in shown.items() if s.setting == "none")
    gone += [p for p in _task_projects(conn) if p not in shown]
    return named, unnamed, sorted(set(gone))


def _visibility(cfg) -> dict:
    """Every configured project's two settings, as kept with a Publish."""
    pub, res = V.of(cfg, "public"), V.of(cfg, "resume")
    return {n: {"public": pub[n].setting, "resume": res[n].setting if n in res else "none"} for n in sorted(pub)}


def _row(r) -> dict:
    d = dict(r)
    for k in ("files_json", "bundle_json", "visibility_json"):
        try:
            d[k[:-5]] = json.loads(d.get(k) or "null")
        except (TypeError, ValueError):
            d[k[:-5]] = None
    return d


def _last(conn, how: str | None = None) -> dict | None:
    """The newest `stats_publishes` row (of `how` when named), its JSON parsed, or None. Never reads its egress row."""
    sql = "SELECT * FROM stats_publishes" + (" WHERE how = ?" if how else "") + " ORDER BY id DESC LIMIT 1"
    try:
        cur = conn.execute(sql, (how,) if how else ())
    except Exception:                                   # noqa: BLE001: an older copy without the table reads as none
        return None
    r = cur.fetchone()
    return None if r is None else _row(dict(zip([d[0] for d in cur.description], tuple(r))))


def _highlight_texts(tree) -> set[str]:
    out: set[str] = set()
    for p in ((tree or {}).get("periods") or {}).values():
        for ln in ((p.get("goals") or {}).get("lines") or []):
            if isinstance(ln.get("highlight"), str):
                out.add(ln["highlight"])
        for pr in (p.get("projects") or {}).values():
            out |= {t for t in (pr.get("highlights") or []) if isinstance(t, str)}
    return out


def _labels_named(tree) -> set[str]:
    return {v.get("label") for v in ((tree or {}).get("named") or {}).values() if isinstance(v, dict) and isinstance(v.get("label"), str)}


def _new(b: SP.Bundle, last: dict | None) -> dict:
    """What is new since the last Publish or Download: projects named and tag names appearing for the first time, highlights
    added and withdrawn, panels switched (public words only)."""
    old = (last or {}).get("bundle") or {}
    old_names = {v for v in (old.get("names") or {}).values() if isinstance(v, str)}
    now_h, old_h = _highlight_texts(b.tree), _highlight_texts(old)
    off_now, off_old = set(b.tree.get("switched_off") or []), set(old.get("switched_off") or [])
    return {"named": sorted(_labels_named(b.tree) - _labels_named(old)),
            "tag_names": sorted(set(b.new_names) - old_names),
            "highlights_added": len(now_h - old_h), "highlights_withdrawn": len(old_h - now_h),
            "panels": sorted(off_now ^ off_old) if last else []}


def _changed(cfg, last: dict | None) -> list[dict]:
    """Each project whose public setting differs from the one kept with the last Publish (internal names: to him only)."""
    if not last or not isinstance(last.get("visibility"), dict):
        return []
    then = {n: (v or {}).get("public", "none") for n, v in last["visibility"].items() if isinstance(v, dict)}
    now = {n: s.setting for n, s in V.of(cfg, "public").items()}
    return [{"project": n, "from": then.get(n, "none"), "to": now.get(n, "none")}
            for n in sorted(set(then) | set(now)) if then.get(n, "none") != now.get(n, "none")]


def _indexable(cfg) -> bool:
    return C.get(cfg or {}, "stats.public.indexable", V.INDEXABLE) is True


def _targets(cfg, b: SP.Bundle) -> list[str]:
    """The files the folder gets, in the order they are written: data first (only while indexable), pages, the manifest."""
    return ([SP.DATA] if _indexable(cfg) else []) + list(SP.PAGES) + [SP.MANIFEST]


def _hl_counts(conn, cfg) -> dict:
    """The highlights' counts per group (the page reads the rows from GET /api/stats/highlights): no task name, no draft."""
    try:
        lst = highlights.listing(conn, cfg)
    except Exception:                                   # noqa: BLE001: an older copy without the table
        return {}
    return {k: (len(v) if isinstance(v, list) else v) for k, v in lst.items()}


# ---- the folder's rules (no write) --------------------------------------------------------------------------------------------

def _read_manifest(fd: int) -> dict | None | str:
    """The folder's manifest through its descriptor: a dict, None when absent, or a refusal code."""
    try:
        st = os.stat(SP.MANIFEST, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(st.st_mode) or st.st_size > MANIFEST_MAX:
        return "bad_manifest"
    mfd = os.open(SP.MANIFEST, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0), dir_fd=fd)
    try:
        data = os.read(mfd, MANIFEST_MAX + 1)
    finally:
        os.close(mfd)
    try:
        m = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return "bad_manifest"
    if not isinstance(m, dict) or type(m.get("format")) is not int or not isinstance(m.get("files"), dict):
        return "bad_manifest"
    if m["format"] > SP.FORMAT:
        return "newer"
    if m.get("check") is not None and m.get("check") is not False:
        return "check_build"
    known = set(SP.PAGES) | {SP.DATA}
    if not all(isinstance(k, str) and k in known and isinstance(v, str) and SP.SHA_RE.fullmatch(v) for k, v in m["files"].items()):
        return "bad_manifest"
    return m


def _path_problem(cfg) -> str | None:
    """The folder's problem from its PATH alone, a sentence, or None: no folder set, stats_public.folder_problem(check=False)
    (it looks at the path and its parents, never at an entry inside), then inside stats.publish.repo when that is set. Reads
    no file of the folder (the overview's, fix pass item 4)."""
    path = folder_path(cfg)
    if path is None:
        return WORDS["no_folder"]
    p = SP.folder_problem(path, cfg, check=False)
    if p:
        return p
    repo = _str(cfg, "stats.publish.repo")
    if repo is not None:
        if not Path(repo).is_absolute():
            return WORDS["repo_not_absolute"]
        rp, rr = Path(path).resolve(), Path(repo).resolve()
        if not (rp == rr or rr in rp.parents):
            return WORDS["not_in_repo"]
    return None


def _folder_problem(cfg) -> str | None:
    """Why Publish cannot write the configured folder now, a sentence, or None: stats_public.folder_problem(check=False), then
    inside stats.publish.repo when that is set, then empty for the first Publish, else holding a manifest Factotum wrote of
    this format or older and not a check build's. Reads only; follows no link."""
    p = _path_problem(cfg)
    if p:
        return p
    path = folder_path(cfg)
    try:
        fd = _open_dir(path)
    except Refused as e:
        return str(e)
    except OSError:
        return SP.WORDS["folder_link"]
    try:
        m = _read_manifest(fd)
        if isinstance(m, str):
            return WORDS[m]
        k = _entries_problem(fd, m)
        if k is not None:
            return WORDS[k]
    finally:
        os.close(fd)
    return None


def _temporaries(fd: int) -> list[str]:
    return sorted(n for n in os.listdir(fd) if TMP_RE.fullmatch(n))


def _entries_problem(fd: int, m) -> str | None:
    """What the folder's entries say beside its manifest `m` (a dict or None), a WORDS key or None. A temporary of the
    writer's own pattern that is not a regular file: `not_plain` (one that is, is removed at the next write). No manifest:
    nothing but such temporaries (a first Publish stopped before its marker) is empty; only the bundle's own names
    (with or without temporaries: a build before the marker manifest that stopped part way) is `partial`; anything else is
    `foreign`. The marker manifest (it lists no file: a first Publish under way or stopped): only the bundle's own names
    beside it, else `foreign`. A full manifest: other files are left alone."""
    for t in _temporaries(fd):
        st = os.stat(t, dir_fd=fd, follow_symlinks=False)
        if not stat.S_ISREG(st.st_mode):
            return "not_plain"
    names = [n for n in os.listdir(fd) if n != SP.MANIFEST and not TMP_RE.fullmatch(n)]
    if m is None:
        if not names:
            return None
        return "partial" if set(names) <= OWN else "foreign"
    if not m["files"] and not set(names) <= OWN:
        return "foreign"
    return None


def _platform() -> None:
    """Refuse where a call the writer needs is missing; never fall back to a plain path open."""
    missing = [n for n, ok in (("O_NOFOLLOW", hasattr(os, "O_NOFOLLOW")), ("O_DIRECTORY", hasattr(os, "O_DIRECTORY")),
                               ("open with dir_fd", os.open in os.supports_dir_fd),
                               ("stat with dir_fd", os.stat in os.supports_dir_fd),
                               ("stat without following links", os.stat in os.supports_follow_symlinks),
                               ("rename with dir_fd", os.rename in os.supports_dir_fd),
                               ("unlink with dir_fd", os.unlink in os.supports_dir_fd),
                               ("listdir of a descriptor", os.listdir in os.supports_fd)) if not ok]
    if missing:
        raise Refused("no_safe_calls", text=WORDS["no_safe_calls"].format(what=", ".join(missing)))


def _open_dir(path: str) -> int:
    """The folder's descriptor (`O_RDONLY | O_DIRECTORY | O_NOFOLLOW`), checked to be the directory the path names now."""
    _platform()
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0))
    try:
        a, b = os.fstat(fd), os.stat(path, follow_symlinks=False)
        if (a.st_dev, a.st_ino) != (b.st_dev, b.st_ino) or os.path.realpath(path) != os.path.normpath(path):
            raise Refused("moved")
    except BaseException:
        os.close(fd)
        raise
    return fd


# ---- the overview and the preview (read only) -----------------------------------------------------------------------------------

def overview(conn, cfg, today: date) -> dict:
    """GET /api/stats/public (and Settings → Stats, so every app start): each configured project's two settings (read-only:
    they live in the file), whether the title is set, the folder's label and its problem from the path alone (never the path),
    the last Publish, stale or not and why, the reminder's two keys, the highlights' counts and the highlights switch's two
    figures (`run_cents`, `day_usd`). It never builds a bundle and never reads a file of the folder (fix pass, item 4): stale
    is `_stale(build=False)`, the folder's problem `_path_problem`; the preview and the daily job are what build."""
    last = _last(conn)
    path = folder_path(cfg)
    s = _stale(conn, cfg, today, build=False)[0] if path else None
    return {"visibility": [{"project": n, **v} for n, v in _visibility(cfg).items()],
            "title_set": _str(cfg, "stats.public.title") is not None,
            "folder": {"set": path is not None, "label": label(cfg), "problem": _path_problem(cfg) if path else None},
            "last": {"at": last["at"], "how": last["how"], "label": last["label"]} if last else None,
            "stale": s, "remind": C.value(cfg, "stats.publish.remind") is True, "stale_days": stale_days(cfg),
            "highlights": dict(_hl_counts(conn, cfg), run_cents=highlights.run_cents(), day_usd=highlights.day_bound(cfg))}


def preview(conn, cfg, today: date) -> dict:
    """GET /api/stats/public/preview. Refused (visibility problems, said verbatim to him, or the walk's reasons, in public
    keys): {"state": "refused", "reasons", "private": {"conflicts": [{"slot", "name"}]}}, the conflicts the name slots that held
    a hidden name (empty for a visibility problem). No project detail or aggregate: {"state": "nothing_visible"}, nothing built.
    Else the bundle's hash, sizes and withheld codes, what is new, what changed (internal names), the private split
    (internal names), the data file, the folder (label and problem, never the path), the title and the highlights' counts."""
    probs = V.problems(cfg, "public")
    if probs:
        return {"state": "refused", "reasons": list(probs), "private": {"conflicts": []}}
    b = current(conn, cfg, today)
    if b is None:
        return {"state": "nothing_visible"}
    if b.reasons:                                       # the name slots that held a hidden name: to him only (fix pass, item 1)
        return {"state": "refused", "reasons": list(b.reasons),
                "private": {"conflicts": [{"slot": c["slot"], "name": c["name"]} for c in b.conflicts]}}
    last = _last(conn)
    named, unnamed, gone = _split(conn, cfg)
    path = folder_path(cfg)
    return {"state": "ok", "sha": b.sha, "sizes": {n: len(d) for n, d in sorted(b.files.items())}, "withheld": list(b.withheld),
            "new": _new(b, last), "changed": _changed(cfg, last),
            "private": {"named": [{"project": n, "label": l} for n, l in named], "unnamed": unnamed, "not_counted": gone},
            "data_file": _indexable(cfg),
            "folder": {"set": path is not None, "label": label(cfg), "problem": _folder_problem(cfg) if path else None},
            "title_set": _str(cfg, "stats.public.title") is not None, "highlights": _hl_counts(conn, cfg)}


def preview_file(conn, cfg, today: date, sha, name) -> bytes | None:
    """One file of the bundle for the preview's frame: only the three named files, only when the bundle built now has `sha`."""
    if name not in PREVIEW_FILES or not isinstance(sha, str) or not SP.SHA_RE.fullmatch(sha):
        return None
    b = current(conn, cfg, today)
    if b is None or b.reasons or not hmac.compare_digest(b.sha, sha):
        return None
    return b.files.get(name)


# ---- Confirm and take ---------------------------------------------------------------------------------------------------------

_ASK = object()                                          # `problem` not given: the gate reads the folder itself


def folder_check(cfg) -> str | None:
    """The folder's problem, a sentence, or None (`_folder_problem`): the routes read it BEFORE taking commit_lock and hand it
    to `confirm` and `take`, so no folder read runs under the write lock (`write_folder` checks again, the real guard)."""
    return _folder_problem(cfg)


def _gate(cfg, b: SP.Bundle | None, how: str, problem=_ASK) -> None:
    if how not in HOWS:
        raise Refused("bad_how", 400)
    if b is None:
        raise Refused("nothing_visible")
    if b.reasons:
        raise Refused("refused")
    if _str(cfg, "stats.public.title") is None:
        raise Refused("no_title")
    if how == "folder":
        problem = _folder_problem(cfg) if problem is _ASK else problem
        if problem is not None:
            raise Refused("no_folder" if problem == WORDS["no_folder"] else "folder", text=problem)


def _join(names) -> str:
    names = list(names)
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1] if names else ""


def confirm(w, cfg, b: SP.Bundle | None, *, sha, how, now=None, problem=_ASK) -> dict:
    """POST /api/stats/public/confirm {sha, how} (ONE caller: its route, under commit_lock after a build on a read
    connection): `stale` when the bundle built now is not the one previewed; refused without stats.public.title, and for
    `folder` on any folder problem; then ONE token (`secrets.token_urlsafe(32)`, only its SHA-256 kept with the hash, the
    how, the folder path and the expiry; any earlier token replaced) and the confirmation in fixed words. Counts, never
    names, for the unnamed and not-counted projects. `problem`: the folder's, read by the route before the lock (`folder_check`).
    Does not commit."""
    if not isinstance(sha, str) or not SP.SHA_RE.fullmatch(sha):
        raise Refused("bad_sha", 400)
    if how not in HOWS:
        raise Refused("bad_how", 400)
    if b is not None and not b.reasons and not hmac.compare_digest(b.sha, sha):
        raise Refused("stale")
    _gate(cfg, b, how, problem)
    t = now or _utcnow()
    token = secrets.token_urlsafe(32)
    begin_write(w)
    set_setting(w, TOKEN_KEY, {"hash": _sha(token), "sha": b.sha, "how": how, "folder": folder_path(cfg) if how == "folder" else None,
                               "exp": _iso(t + timedelta(seconds=TOKEN_S))})
    named, unnamed, gone = _split(w, cfg)
    new = _new(b, _last(w))
    files = _targets(cfg, b) if how == "folder" else sorted(b.files)
    words = [WORDS["where_folder"].format(files=_join(files), path=folder_path(cfg)) if how == "folder"
             else WORDS["where_download"].format(files=_join(files))]
    words += [WORDS["no_git"], WORDS["versions"]] if how == "folder" else [WORDS["zip_public"]]
    words.append(WORDS["named"].format(labels=_join([l for _, l in named])) if named else WORDS["named_none"])
    words.append(WORDS["unnamed_one"] if len(unnamed) == 1 else WORDS["unnamed"].format(n=len(unnamed)))
    words.append(WORDS["not_counted_one"] if len(gone) == 1 else WORDS["not_counted"].format(n=len(gone)))
    first = new["named"] + new["tag_names"]
    if first:
        words.append(WORDS["first_time"].format(names=_join(first)))
    words.append((WORDS["data_on"] if _indexable(cfg) else WORDS["data_off"]) if how == "folder" else WORDS["data_zip"])
    words.append(SP.WORDS["method"])
    return {"token": token, "words": words, "expires_at": _iso(t + timedelta(seconds=TOKEN_S)), "how": how}


def _panels(b: SP.Bundle) -> list[str]:
    off = set(b.tree.get("switched_off") or [])
    return [p for p in SP.PANELS if p not in off]


def take(w, cfg, b: SP.Bundle | None, token, *, how, now=None, problem=_ASK) -> int:
    """The publish and download routes' write, under commit_lock: the token's SHA-256 compared in constant time with the one
    kept, unexpired, bound to the same how and folder and to the bundle built now (else 409 token, lapsed or stale); the
    token deleted; the gate again (title, folder); then the `egress` row (kind publish, confirmed_by page_tap, dest the
    folder's label or "download", what the hash's first 12 characters, the file count and the panels' names, ref the
    hash). `problem`: the folder's, read by the route before the lock (`folder_check`). Returns the egress id. Does not
    commit: the caller commits BEFORE any byte is written or handed out."""
    if how not in HOWS:
        raise Refused("bad_how", 400)
    if not isinstance(token, str) or not token or len(token) > 200:
        raise Refused("bad_token", 400)
    begin_write(w)
    kept = _setting(w, TOKEN_KEY)
    if not isinstance(kept, dict) or not isinstance(kept.get("hash"), str) or not hmac.compare_digest(_sha(token), kept["hash"]):
        raise Refused("token")
    t, exp = now or _utcnow(), _when(kept.get("exp"))
    if exp is None or t > exp or exp - t > timedelta(seconds=TOKEN_S + CLOCK_SLACK_S):
        _drop(w, TOKEN_KEY)
        raise Refused("lapsed")
    if kept.get("how") != how or kept.get("folder") != (folder_path(cfg) if how == "folder" else None):
        raise Refused("stale")
    if b is None or b.reasons or not isinstance(kept.get("sha"), str) or not hmac.compare_digest(kept["sha"], b.sha):
        raise Refused("stale")
    _gate(cfg, b, how, problem)
    _drop(w, TOKEN_KEY)
    n = len(_targets(cfg, b)) if how == "folder" else len(b.files)
    return egress.write(w, kind="publish", dest=label(cfg) if how == "folder" else "download",
                        what=f"stats bundle {b.sha[:12]}, {n} files, panels: {', '.join(_panels(b))}", confirmed_by="page_tap", ref=b.sha)


# ---- the writer ----------------------------------------------------------------------------------------------------------------

def _plain_file(fd: int, name: str):
    """lstat of `name` in the folder: None when absent; Refused("not_plain") when it is a link or not a regular file."""
    try:
        st = os.stat(name, dir_fd=fd, follow_symlinks=False)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(st.st_mode):
        raise Refused("not_plain")
    return st


def _read_back(fd: int, name: str) -> bytes | None:
    """The file's bytes through the descriptor, never following a link (None when absent)."""
    try:
        rfd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0), dir_fd=fd)
    except FileNotFoundError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(rfd).st_mode):
            raise Refused("not_plain")
        chunks, size = [], 0
        while size <= READ_MAX:
            part = os.read(rfd, 65536)
            if not part:
                break
            chunks.append(part)
            size += len(part)
        return b"".join(chunks)
    finally:
        os.close(rfd)


def _put(fd: int, name: str, data: bytes) -> None:
    """`data` to a new temporary name (O_CREAT | O_EXCL | O_NOFOLLOW, 0644, synced), renamed over `name` on the same
    descriptor (a rename replaces a directory entry and never follows a link)."""
    tmp = f"{TMP_PREFIX}{secrets.token_hex(8)}"
    wfd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | getattr(os, "O_CLOEXEC", 0), 0o644, dir_fd=fd)
    try:
        try:
            os.fchmod(wfd, 0o644)
            view = memoryview(data)
            while view:
                view = view[os.write(wfd, view):]
            os.fsync(wfd)
        finally:
            os.close(wfd)
        _plain_file(fd, name)                              # again, just before the rename
        os.replace(tmp, name, src_dir_fd=fd, dst_dir_fd=fd)
    except BaseException:
        try:
            os.unlink(tmp, dir_fd=fd)
        except OSError:
            pass
        raise


def write_folder(cfg, b: SP.Bundle) -> dict:
    """ONE caller: the publish route, with no lock held, after its egress row is committed. The folder's rules again
    (`_folder_problem`), then the folder opened once and every target checked (a link or a non-regular file refuses all
    before anything is written); data first (stats.json only while indexable), pages next, the removals (only a file the
    previous manifest lists, with the hash it recorded, that this build no longer makes), the manifest last. A file whose
    bytes are already these is left as it is. Leftover temporaries of the writer's own pattern that are regular files are
    removed first (one that is not refuses all); a first Publish (no manifest) writes a MARKER manifest first, which lists no
    file, so a Publish stopped part way leaves a folder the next one repairs and the marker can never authorise a removal.
    {written, removed, unchanged}. Never runs a program."""
    problem = _folder_problem(cfg)
    if problem is not None:
        raise Refused("folder", text=problem)
    fd = _open_dir(folder_path(cfg))
    try:
        m = _read_manifest(fd)
        if isinstance(m, str):
            raise Refused(m)
        k = _entries_problem(fd, m)
        if k is not None:
            raise Refused("foreign" if k == "partial" else k, text=WORDS[k])
        targets = _targets(cfg, b)
        listed = dict((m or {}).get("files") or {})
        gone = [n for n in sorted(listed) if n not in targets]
        temps = _temporaries(fd)
        for name in targets + gone + temps:                 # every name touched, before anything is written or removed
            _plain_file(fd, name)
        for t in temps:                                     # a Publish stopped by a killed process left these
            os.unlink(t, dir_fd=fd)
        if m is None:                                       # a first Publish: the marker first, the full manifest last
            _put(fd, SP.MANIFEST, _marker(b))
        written, removed, unchanged = [], [], []
        for name in targets:
            if name == SP.MANIFEST:
                for g in gone:
                    st = _plain_file(fd, g)
                    if st is None:
                        continue
                    old = _read_back(fd, g)
                    if old is not None and hashlib.sha256(old).hexdigest() == listed[g]:
                        os.unlink(g, dir_fd=fd)
                        removed.append(g)
            if _read_back(fd, name) == b.files[name]:
                unchanged.append(name)
                continue
            _put(fd, name, b.files[name])
            written.append(name)
        os.fsync(fd)
    finally:
        os.close(fd)
    return {"written": written, "removed": removed, "unchanged": unchanged}


def _marker(b: SP.Bundle) -> bytes:
    """The marker manifest of a first Publish: this format, the built day, and no file (it authorises no removal)."""
    return (json.dumps({"built": b.tree.get("built"), "files": {}, "format": SP.FORMAT}, ensure_ascii=False, sort_keys=True,
                       indent=1) + "\n").encode("utf-8")


def zip_bytes(b: SP.Bundle) -> bytes:
    """ONE caller: the download route, after its egress row is committed. All four files (stats.json whatever indexable
    says), sorted, fixed timestamps and modes: the same bundle gives the same bytes."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name in sorted(b.files):
            info = zipfile.ZipInfo(name, date_time=ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            info.create_system = 3
            z.writestr(info, b.files[name], compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return buf.getvalue()


def record(w, cfg, b: SP.Bundle, *, how, egress_id, files) -> int:
    """One `stats_publishes` row: the tree (allowlisted only), every configured project's two settings in force, the files
    and the egress id (which may later be pruned: nothing reads it as if it must exist). Does not commit."""
    begin_write(w)
    cur = w.execute("INSERT INTO stats_publishes (at, how, sha, fp, format, label, files_json, bundle_json, visibility_json, egress_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (now_iso(), how, b.sha, b.fp, SP.FORMAT, label(cfg) if how == "folder" else "download",
                     json.dumps(files, sort_keys=True), json.dumps(b.tree, ensure_ascii=False, sort_keys=True),
                     json.dumps(_visibility(cfg), ensure_ascii=False, sort_keys=True), egress_id))
    return int(cur.lastrowid)


def published(w, cfg, b: SP.Bundle) -> None:
    """After a Publish into the folder: PUBLISHED_KEY (the dict itself) and the reminder's episode cleared. Does not commit."""
    set_setting(w, PUBLISHED_KEY, {"at": now_iso(), "sha": b.sha, "fp": b.fp, "label": label(cfg)})
    _drop(w, TOLD_KEY)


def _panel_changes(b: SP.Bundle, last: dict | None) -> dict:
    """Each panel: "new" (no earlier Publish), "same", "changed", "added" or "gone", by its JSON in every period."""
    old = (last or {}).get("bundle") or {}
    out = {}
    for p in SP.PANELS:
        now = [((b.tree.get("periods") or {}).get(k) or {}).get(p) for k in sorted(SP.PERIODS)]
        then = [((old.get("periods") or {}).get(k) or {}).get(p) for k in sorted(SP.PERIODS)]
        if not last:
            out[p] = "new"
        elif all(x is None for x in now) and any(x is not None for x in then):
            out[p] = "gone"
        elif all(x is None for x in then) and any(x is not None for x in now):
            out[p] = "added"
        else:
            out[p] = "same" if json.dumps(now, sort_keys=True) == json.dumps(then, sort_keys=True) else "changed"
    return out


def after(b: SP.Bundle, res: dict, last: dict | None) -> dict:
    """The Publish route's answer: what changed panel by panel, the files written, removed and unchanged, the next steps, and
    on the first Publish into the folder the snippet to paste once."""
    words = []
    if not res["written"] and not res["removed"]:
        words.append(WORDS["nothing"])
    else:
        for k in ("written", "removed", "unchanged"):
            if res[k]:
                words.append(WORDS[k].format(files=_join(res[k])))
        words.append(WORDS["next"])
    first = last is None
    if first:
        words.append(WORDS["snippet"])
    return {"published": True, "sha": b.sha, "panels": _panel_changes(b, last), **res, "words": words,
            "snippet": SNIPPET if first else None}


# ---- staleness (§14) ----------------------------------------------------------------------------------------------------------

def _stale(conn, cfg, today: date, *, need_fp: bool = False, build: bool = True) -> tuple[dict | None, str | None]:
    """(stale's answer, the fingerprint built now or None when no build was needed or it was refused). `build=False` (the
    overview, fix pass item 4) builds nothing: `withdrawn` and `unnamed` are read as ever, and `changed` is what the daily job
    last found, the told row (TOLD_KEY) of this published hash holding a fingerprint other than the published one."""
    pub = _setting(conn, PUBLISHED_KEY)
    if not isinstance(pub, dict) or not isinstance(pub.get("sha"), str):
        return None, None
    day = definitions.owner_day(pub.get("at"), cfg)
    days = max((today - day).days, 0) if day else 0
    try:
        cur = conn.execute("SELECT * FROM stats_publishes WHERE sha = ? AND how = 'folder' ORDER BY id DESC LIMIT 1", (pub["sha"],))
        got = cur.fetchone()
        row = _row(dict(zip([d[0] for d in cur.description], tuple(got)))) if got is not None else None
    except Exception:                                   # noqa: BLE001: an older copy without the table
        row = None
    why = None
    if row is not None:
        texts = _highlight_texts(row.get("bundle"))
        live = {r["text"] for r in stats._select(conn, "SELECT text FROM highlights WHERE state = 'approved' AND public_at IS NOT NULL "
                                                       "AND text IS NOT NULL")}
        if texts - live:
            why = "withdrawn"
        if why is None:
            now_detail = {s.slug for s in V.of(cfg, "public").values() if s.setting == "detail"}
            was = set(((row.get("bundle") or {}).get("named") or {}))
            then = {n for n, v in (row.get("visibility") or {}).items() if isinstance(v, dict) and v.get("public") == "detail"}
            still = {n for n, s in V.of(cfg, "public").items() if s.setting == "detail"}
            if (was - now_detail) or (then - still):
                why = "unnamed"
    fp = None
    if not build:
        told = _setting(conn, TOLD_KEY)
        if (why is None and days >= stale_days(cfg) and isinstance(told, dict) and told.get("sha") == pub["sha"]
                and isinstance(told.get("fp"), str) and told["fp"] != pub.get("fp")):
            why = "changed"
    elif (why is None and days >= stale_days(cfg)) or need_fp:
        b = current(conn, cfg, today)
        fp = b.fp if b is not None and not b.reasons else None
        if why is None and days >= stale_days(cfg) and fp is not None and fp != pub.get("fp"):
            why = "changed"
    return ({"days": days, "why": why} if why else None), fp


def stale(conn, cfg, today: date) -> dict | None:
    """{"days", "why"} when the published page is stale, else None: `changed` when the last Publish is at least
    stats.publish.stale_days of his days old and the fingerprint built now differs; `withdrawn` or `unnamed` at once when a
    highlight in the published tree was withdrawn for the public page or a project named in it is no longer detail. Never
    before a first Publish into the folder. Reads only."""
    return _stale(conn, cfg, today)[0]


def _days_words(key: str, days: int, **kw) -> str:
    return WORDS[key + "_one"].format(**kw) if days == 1 else WORDS[key].format(days=days, **kw)


def notice(days: int) -> dict:
    """The app's notification: no project name and no figure but the age; the path opens the preview."""
    return {"title": WORDS["push_title"], "body": _days_words("push_body", max(days, 1)), "path": PATH, "tag": TAG, "actions": [],
            "urgency": "normal", "ttl": TTL}


def stale_job(conn, cfg, today: date, *, device_push, push) -> str | None:
    """The daily `stats_stale` job (Scheduler._daily at notify.review_time; Python only): nothing without a folder, before a
    Publish, with stats.publish.remind off, or while TOLD_KEY holds this published hash and the fingerprint built now (or a
    `until` after today, or a push of this hash fewer than stale_days ago); else one push through notify.providers and
    send_each, as the review push sends (app first; ntfy with no Click unless notify.ntfy.tap_opens_app), TOLD_KEY written
    and committed. The Log line says "nothing delivered: …" when nothing took it."""
    if folder_path(cfg) is None or C.value(cfg, "stats.publish.remind") is not True:
        return None
    pub = _setting(conn, PUBLISHED_KEY)
    if not isinstance(pub, dict) or not isinstance(pub.get("sha"), str):
        return None
    told = _setting(conn, TOLD_KEY)
    told = told if isinstance(told, dict) else {}
    if isinstance(told.get("until"), str) and told["until"] > today.isoformat():
        return None
    s, fp = _stale(conn, cfg, today, need_fp=True)
    if s is None:
        return None
    if told.get("sha") == pub["sha"]:
        at = definitions.owner_day(told.get("at"), cfg)
        if told.get("fp") == fp or (at is not None and (today - at).days < stale_days(cfg)):
            return None
    n = notice(s["days"])
    base = str(C.get(cfg, "server.public_url", "")).rstrip("/")
    click = f"{base}{PATH}" if base and C.get(cfg, "notify.ntfy.tap_opens_app", False) else None
    chosen = notify.providers(cfg)
    sends = []
    if "app" in chosen:
        sends.append(("app", lambda: device_push(conn, cfg, dict(n))))
    if "ntfy" in chosen:
        sends.append(("ntfy", lambda: push(cfg, n["title"], n["body"], click=click)))
    delivered, _, errors = notify.send_each(sends)       # none delivered and one raised: it raises, and the job retries in an hour
    begin_write(conn)
    set_setting(conn, TOLD_KEY, {"sha": pub["sha"], "fp": fp, "at": now_iso()})
    conn.commit()
    if not delivered:
        failed = [p for p, _ in sends if not any(e.startswith(f"{p}: ") for e in errors)]
        why = errors + [WORDS["no_ntfy"] if p == "ntfy" else WORDS["no_app"] for p in failed]
        return WORDS["log_nothing"].format(why="; ".join(why) or WORDS["no_provider"], why_code=s["why"], days=s["days"])
    return WORDS["log_pushed"].format(why=s["why"], days=s["days"], how=", ".join(delivered))


def brief_line(conn, cfg, today: date) -> str | None:
    """The morning brief's one line while the episode the reminder told stays the published one's (TOLD_KEY's sha equals
    PUBLISHED_KEY's), "Remind me later" has not moved it past today, and the page is still stale (`stale`); {link} is
    server.public_url + PATH. Reads only."""
    pub, told = _setting(conn, PUBLISHED_KEY), _setting(conn, TOLD_KEY)
    if not isinstance(pub, dict) or not isinstance(told, dict) or not isinstance(pub.get("sha"), str) or told.get("sha") != pub["sha"]:
        return None
    if isinstance(told.get("until"), str) and told["until"] > today.isoformat():
        return None
    if stale(conn, cfg, today) is None:                    # taken back since (a highlight approved again, a project named again)
        return None
    day = definitions.owner_day(pub.get("at"), cfg)
    days = max((today - day).days, 1) if day else 1
    link = str(C.get(cfg, "server.public_url", "")).rstrip("/") + PATH
    return _days_words("brief", days, link=link)


def later(w, cfg, today: date) -> None:
    """"Remind me later" on the preview: TOLD_KEY.until = today + stats.publish.stale_days. Does not commit."""
    begin_write(w)
    told = _setting(w, TOLD_KEY)
    told = told if isinstance(told, dict) else {}
    told["until"] = (today + timedelta(days=stale_days(cfg))).isoformat()
    set_setting(w, TOLD_KEY, told)

"""Task stats stage 2: which projects each audience sees, read from the config file only (design §11.1). Pure: it reads the
config and nothing else, writes nothing, and never reaches the database.

Per project in `taxonomy.projects[]` the owner sets, in his file only, `public` (and, for stage 3, `resume`) to one of
SETTINGS. Absent is `none`. A task with no project, or whose project the config no longer lists, is `none`.

- `detail`: counted, and named by its own public words: `public_name` (never the internal name), `public_description`, and a
  slug (`public_slug`, else the public name slugified).
- `aggregate`: counted in every figure as it is done, named nowhere: its public key is the one constant OTHER (§11.2 step 3,
  §11.5, D35).
- `none`: not counted anywhere.

`problems` is fail-closed: every reason is a sentence to him, and a build refuses on any. Every other function here reads a
bad value as `none` (or, for a detail project whose slug cannot be used, as no slug), so nothing that is wrong can name a
project."""
from __future__ import annotations

import re
from dataclasses import dataclass

from . import config as C

AUDIENCES = ("public", "resume")
SETTINGS = ("detail", "aggregate", "none")
OTHER = "other"                                   # the one public key of unnamed work (§11.2 step 3)
RESERVED = ("other", "all", "last12", "index", "card", "stats", "method")   # never a slug
SLUG_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?")
SLUG_MAX = 40
TEXT_MAX = 200                                    # a public name or description, in characters

# The file-only keys of the public page (design §17), their literal defaults; the example, the starter and the test fixture
# carry the same values (tests/test_public_config.py). `stats.public.title`, `.intro` and `stats.publish.folder`, `.repo`,
# `.label`, `.site_url` are absent by default (no title: no Publish; no folder: no Publish and no reminder).
LANG = "en"                                       # stats.public.lang
INDEXABLE = False                                 # stats.public.indexable
PANEL_SWITCHES = {"glance": True, "effort": True, "kinds": True, "skills": True, "follow_through": True, "goals": True,
                  "signals": True, "months": True, "projects": True}     # stats.public.panels.<name>
# stats.publish.theme: colour and font tokens only, inlined into the page (§13.1). Task 2's `stats_public.THEME`, byte-equal.
THEME = {"bg": "#ffffff", "fg": "#1f2328", "muted": "#59636e", "accent": "#0b6e4f", "line": "#d1d9e0",
         "font": "system-ui, -apple-system, Segoe UI, sans-serif",
         "dark": {"bg": "#0d1117", "fg": "#e6edf3", "muted": "#9198a1", "accent": "#3fb68b", "line": "#3d444d"}}

# Every sentence `problems` says to him, verbatim (§11.1 line 2116 for the first).
WORDS = {
    "no_name": "{project} is set to detail and has no public name.",
    "bad_setting": "{project} has {key}: {value}; use detail, aggregate or none.",
    "bad_slug": "{project}'s public slug {slug} cannot be used.",
    "no_slug": "{project}'s public name has no letter or digit a slug can use; give it a public_slug.",
    "same_slug": "{a} and {b} have the same public slug.",
    "too_long": "{project}'s {what} is over 200 characters.",
    "line_break": "{project}'s {what} holds a line break.",
    # stage 3: what the resume says in place of no_name, same_slug and no_slug (§11.1 line 2117 for the first)
    "no_name_resume": "{project} is set to resume: detail and has neither a resume_name nor a public_name.",
    "same_slug_resume": "{a} and {b} have resume names that read the same; give one of them a public_slug.",
    "no_slug_resume": "{project}'s resume name has no letter or digit Factotum can use as a key; give it a public_slug.",
    "bad_slug_resume": "{project}'s resume name gives the key {slug}, which cannot be used; give it a public_slug.",
}
WHAT = {"name": "public name", "description": "public description"}
WHAT_RESUME = {"name": "resume name", "description": "resume description"}


@dataclass(frozen=True)
class Shown:
    """One configured project as an audience sees it: `setting` one of SETTINGS (a bad value reads `none`); `label`,
    `description` and `slug` only for `detail` (else None)."""
    name: str
    setting: str
    label: str | None
    description: str | None
    slug: str | None


def slugify(text) -> str:
    """Lower case, each run of characters outside [a-z0-9] one "-", stripped of "-" at both ends, cut to 40 (and stripped
    again). Anything but a string is ""."""
    if not isinstance(text, str):
        return ""
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s[:SLUG_MAX].strip("-")


def _projects(cfg) -> list[dict]:
    raw = C.get(cfg or {}, "taxonomy.projects", None)
    return [p for p in raw if isinstance(p, dict) and isinstance(p.get("name"), str) and p["name"]] if isinstance(raw, list) else []


def _text(v) -> str | None:
    return v.strip() if isinstance(v, str) and v.strip() else None


def _raw(p: dict, audience: str) -> tuple[object, str | None, str | None, str | None]:
    """(the setting as written, label, description, slug as written) for the audience."""
    if audience == "public":
        return p.get("public"), _text(p.get("public_name")), _text(p.get("public_description")), _text(p.get("public_slug"))
    return (p.get("resume"), _text(p.get("resume_name")) or _text(p.get("public_name")),
            _text(p.get("resume_description")) or _text(p.get("public_description")), _text(p.get("public_slug")))


def _check(audience: str) -> None:
    if audience not in AUDIENCES:
        raise ValueError(f"no such audience: {audience!r}")


def usable_slug(slug) -> bool:
    return isinstance(slug, str) and bool(SLUG_RE.fullmatch(slug)) and slug not in RESERVED


def of(cfg, audience: str) -> dict[str, Shown]:
    """Every configured project by internal name, as the audience sees it. An absent or unknown setting is `none`."""
    _check(audience)
    out: dict[str, Shown] = {}
    for p in _projects(cfg):
        if p["name"] in out:
            continue                                  # the first entry of a name is the one the app reads
        value, label, desc, slug = _raw(p, audience)
        setting = value if isinstance(value, str) and value in SETTINGS else "none"
        if setting != "detail":
            out[p["name"]] = Shown(p["name"], setting, None, None, None)
            continue
        out[p["name"]] = Shown(p["name"], setting, label, desc, slug if slug is not None else (slugify(label) if label else None))
    return out


def setting(cfg, audience: str, project) -> str:
    """The project's setting for the audience: "none" for no project and for a project the config no longer lists."""
    if not isinstance(project, str):
        _check(audience)
        return "none"
    s = of(cfg, audience).get(project)
    return s.setting if s else "none"


def problems(cfg, audience: str) -> list[str]:
    """The reasons a build for the audience is refused, each a sentence to him; [] = buildable. The resume says its own words
    for a missing label, a key that cannot be made and two labels that read the same (stage 3)."""
    _check(audience)
    key = audience
    resume = audience == "resume"
    what_ = WHAT_RESUME if resume else WHAT
    no_name, no_slug, same_slug = (("no_name_resume", "no_slug_resume", "same_slug_resume") if resume
                                   else ("no_name", "no_slug", "same_slug"))
    out: list[str] = []
    seen: set[str] = set()
    slugs: dict[str, str] = {}
    for p in _projects(cfg):
        if p["name"] in seen:
            continue
        seen.add(p["name"])
        name = p["name"]
        value, label, desc, _slug = _raw(p, audience)
        if value is not None and not (isinstance(value, str) and value in SETTINGS):
            out.append(WORDS["bad_setting"].format(project=name, key=key, value=value))
            continue
        if value != "detail":
            continue
        if label is None:
            out.append(WORDS[no_name].format(project=name))
        for what, text in (("name", label), ("description", desc)):
            if text is None:
                continue
            if "\n" in text or "\r" in text or " " in text or " " in text:
                out.append(WORDS["line_break"].format(project=name, what=what_[what]))
            elif len(text) > TEXT_MAX:
                out.append(WORDS["too_long"].format(project=name, what=what_[what]))
        slug = of(cfg, audience)[name].slug
        if slug is None:
            continue                                  # no public name and no slug: said once above
        if slug == "":
            out.append(WORDS[no_slug].format(project=name))
        elif not usable_slug(slug):
            # a slug he set is said as his; one made from the resume label is said as the resume name's (fix round 1)
            made = resume and _text(p.get("public_slug")) is None
            out.append(WORDS["bad_slug_resume" if made else "bad_slug"].format(project=name, slug=slug))
        elif slug in slugs:
            out.append(WORDS[same_slug].format(a=slugs[slug], b=name))
        else:
            slugs[slug] = name
    return out


def public_key(cfg, audience: str, project) -> str | None:
    """The key a task of `project` carries for the audience: its detail slug, OTHER for aggregate (and, failing closed, for a
    detail project whose slug cannot be used), None for none."""
    s = of(cfg, audience).get(project) if isinstance(project, str) else None
    if s is None or s.setting == "none":
        return None
    if s.setting == "detail" and usable_slug(s.slug):
        return s.slug
    return OTHER

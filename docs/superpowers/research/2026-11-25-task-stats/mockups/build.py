"""Writes the Stats tab mockups (design 2026-11-25-task-stats §9) as static HTML beside this file.

A design aid, not product code: run it with any Python 3 (`python3 build.py`); it reads nothing and
writes five pages. Every figure, name and project below is made up (Project A to F, Person A to D),
in the proportions of a record of about 500 tasks over three months. The pages link the app's real
stylesheet by a relative path and add stats.css (the new rules) and a few mockup-only rules.
"""
from pathlib import Path
from html import escape as esc

HERE = Path(__file__).resolve().parent
APP_CSS = "../../../../../factotum/web/app.css"

MIC = '<svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><rect x="4.75" y="1" width="4.5" height="7.5" rx="2.25"/><path d="M2.5 6.5a4.5 4.5 0 0 0 9 0M7 11v2"/></svg>'
PAUSE = '<svg width="14" height="14" viewBox="0 0 14 14" fill="currentColor"><rect x="2.5" y="1.5" width="3.2" height="11" rx="0.8"/><rect x="8.3" y="1.5" width="3.2" height="11" rx="0.8"/></svg>'
TYPE = '<svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.3" stroke-linecap="round"><rect x="1" y="3.25" width="12" height="7.5" rx="1.3"/><path d="M3.6 5.9h.01M5.8 5.9h.01M8.2 5.9h.01M10.4 5.9h.01M4.6 8.3h4.8"/></svg>'

# Mockup scaffolding only (never lifted): what the app does in JS per width, done here with media queries.
SCAFFOLD = """
.ph-only { display: none; }
@media (max-width: 700px) { .ph-only { display: revert; } .dt-only { display: none !important; } }
.mocknote { position: fixed; right: 8px; bottom: 8px; z-index: 30; font: 11px/1.3 var(--mono); background: var(--fg); color: var(--bg); padding: 3px 7px; border-radius: 4px; opacity: .75; }
"""

# ---------------------------------------------------------------- chart helpers (pure, as app.js's would be)

def cols(values, labels, *, part=(), before=None, before_labels=(), label="", tall=None, short=False):
    """Columns over time: the period before (muted) left of a rule, then this period. short: the axis says the
    day of each week's Monday only (the caption names the months); the aria-label keeps the whole date."""
    def axl(x):
        return esc(x.split()[0] if short and " " in x else x)
    allv = list(values) + list(before or [])
    top = tall or max(allv) or 1
    def col(v, cls):
        h = max(2, round(v / top * 100)) if v else 0
        return f'<span class="stcol{cls}"><i style="height:{h}%"></i><span class="v" style="bottom:{h}%">{v}</span></span>'
    out, ax = [], []
    if before:
        for j, (v, l) in enumerate(zip(before, before_labels)):
            out.append(col(v, " before" + (" part" if j == len(before) - 1 else ""))); ax.append(f"<span>{axl(l)}</span>")
        out.append('<span class="stcol sep"></span>'); ax.append('<span class="sep"></span>')
    for i, (v, l) in enumerate(zip(values, labels)):
        out.append(col(v, " part" if i in part else "")); ax.append(f"<span>{axl(l)}</span>")
    words = ", ".join(f"{l} {v}" for v, l in zip(values, labels))
    if before:
        words = "before: " + ", ".join(f"{l} {v}" for v, l in zip(before, before_labels)) + "; this period: " + words
    return (f'<div class="stcols" role="img" aria-label="{esc(label)}: {esc(words)}">{"".join(out)}</div>'
            f'<div class="staxis" aria-hidden="true">{"".join(ax)}</div>')


def bars(rows, *, compare=False, label=""):
    """rows: (name, frac 0..1, value text, before frac, before text)."""
    out = []
    for r in rows:
        name, frac, val = r[0], r[1], r[2]
        if compare and len(r) > 3:
            tr = (f'<span class="tr two"><span><i style="width:{frac*100:.0f}%"></i></span>'
                  f'<span><i style="width:{r[3]*100:.0f}%;background:var(--line)"></i></span></span>')
            vtxt = f'{val} <span class="vs">against {r[4]}</span>'
        else:
            tr = f'<span class="tr"><i style="width:{frac*100:.0f}%"></i></span>'
            vtxt = val
        out.append(f'<span class="lb2">{name}</span>{tr}<span class="val">{vtxt}</span>')
    words = "; ".join(f"{esc(str(r[0]))} {esc(str(r[2]))}" for r in rows)
    return f'<div class="stbars" role="img" aria-label="{esc(label)}: {words}">{"".join(out)}</div>'


def share(parts, label, width=None):
    """A segmented bar of one base: parts are (class, name, n); width (0..1) draws it shorter, by its size."""
    tot = sum(n for _, _, n in parts) or 1
    seg = "".join(f'<i class="{c}" style="flex:{n} 1 0"></i>' for c, _, n in parts if n)
    keys = "".join(f'<li><i class="{c}"></i>{esc(name)} <b>{n}</b></li>' for c, name, n in parts if n)
    zero = [name for _, name, n in parts if not n]
    if zero:
        keys += f'<li class="z">none {esc(" or ".join(zero) if len(zero) < 3 else ", ".join(zero[:-1]) + " or " + zero[-1])}</li>'
    words = ", ".join(f"{name} {n}" for _, name, n in parts)
    w = f' style="width:{max(width, .04)*100:.0f}%"' if width is not None else ""
    return (f'<div class="stseg"{w} role="img" aria-label="{esc(label)}: {esc(words)}, of {tot}">{seg}</div>'
            f'<ul class="stkeys">{keys}</ul>')


def panel(key, title, base, body, *, era="", fhead="", phfold=False, folded=False):
    cls = "stp" + (" phfold" if phfold else "") + (" folded" if folded else "")
    return (f'<section class="{cls}" data-panel="{key}"><h3><button class="fold" aria-expanded="{str(not folded).lower()}">{esc(title)}</button>'
            f'<span class="base">{base}</span>{f"<span class=era>{era}</span>" if era else ""}</h3>'
            f'<div class="fhead">{fhead}</div><div class="stbody">{body}</div></section>')


def table_link(open_=False):
    return '<button class="btn small sttable" aria-expanded="false">Show the figures as a table</button>'


NONE = lambda since, what="": f'<p class="stnone"><b>Not enough records yet.</b> Kept since {since}.{(" " + what) if what else ""}</p>'

# ---------------------------------------------------------------- the panels

def p_flow(s):
    if s["thin"]:
        body = ('<div class="stfigs">'
                + "".join(f'<div class="stfig"><span class="n">{n}</span><span class="l">{l}</span></div>' for n, l in
                          [(270, "came in"), (41, "finished"), (12, "dropped"), (0, "let go"), ("~210", "open at the end")])
                + '</div>'
                + '<div class="stmult">'
                + "".join(f'<div><p class="sth">{t} <b>{tot}</b></p>{cols(v, ["31 Aug","7 Sep","14 Sep","21 Sep","28 Sep"], part=(0, 4), label=t + " per week", short=True)}</div>'
                          for t, tot, v in [("Came in", 270, [58, 71, 64, 59, 18]), ("Finished", 41, [7, 11, 9, 10, 4]), ("Dropped", 12, [2, 3, 4, 2, 1])])
                + '</div><p class="stcap">Weeks beginning Monday 31 August to 28 September.</p>'
                + '<p class="stnote">All of this period was imported from Notion. The open count at the end is rebuilt and approximate: '
                  'no nightly snapshot exists before 1 November 2026.</p>')
        return panel("flow", "Flow", "270 came in", body, fhead="270 came in · 41 finished · 12 dropped")
    cmp_ = s["compare"]
    W = ["26 Oct", "2 Nov", "9 Nov", "16 Nov", "23 Nov"]
    B = ["5 Oct", "12 Oct", "19 Oct", "26 Oct"]
    series = [("Came in", 110, 96, [9, 31, 28, 29, 13], [24, 27, 26, 19]),
              ("Finished", 84, 61, [6, 22, 24, 21, 11], [15, 17, 16, 13]),
              ("Dropped", 19, 14, [1, 5, 6, 4, 3], [3, 4, 4, 3])]
    def fig(n, l, b=None):
        vs = f'<span class="vs">against <b>{b}</b></span>' if (cmp_ and b is not None) else ""
        return f'<div class="stfig"><span class="n">{n}</span><span class="l">{l}</span>{vs}</div>'
    figs = ('<div class="stfigs">' + fig(110, "came in", 96) + fig(84, "finished", 61) + fig(19, "dropped", 14)
            + fig(3, "let go", 2) + fig(64, "open now", None) + fig("~72", "open on 1 Nov", 79) + '</div>')
    mult = '<div class="stmult">' + "".join(
        f'<div><p class="sth">{t} <b>{tot}</b>{f"<span>against {bt}</span>" if cmp_ else ""}</p>'
        f'{cols(v, W, part=(0, 4), before=bv if cmp_ else None, before_labels=B, label=t + " per week", short=True)}</div>'
        for t, tot, bt, v, bv in series) + '</div>'
    cap = ('<p class="stcap">' + ('Weeks beginning Monday 5 October to 23 November. ' if cmp_ else 'Weeks beginning Monday 26 October to 23 November. ') + '<span class="key"><i></i>a week</span><span class="key"><i class="part"></i>part of a week in the period</span>'
           + ('<span class="key"><i class="before"></i>the 26 days before (6 to 31 October)</span>' if cmp_ else '') + '</p>')
    split = ""
    if s["split"]:
        rows = [("Academics", 46, 38, 7, 21, 41, 29), ("Research", 31, 22, 6, 19, 25, 15), ("Work", 24, 17, 4, 15, 20, 12), ("Personal", 9, 7, 2, 9, 10, 5)]
        split = ('<div><p class="sub">By area</p><div class="stscroll"><table class="utable"><thead><tr><th>Area</th><th class="num">Came in</th><th class="num">Finished</th>'
                 '<th class="num">Dropped</th><th class="num">Open now</th></tr></thead><tbody>'
                 + "".join(f'<tr><td>{a}</td><td class="num" data-l="came in">{c}{f" <span class=zero>against {bc}</span>" if cmp_ else ""}</td>'
                           f'<td class="num" data-l="finished">{f}{f" <span class=zero>against {bf}</span>" if cmp_ else ""}</td><td class="num" data-l="dropped">{d}</td><td class="num" data-l="open">{o}</td></tr>'
                           for a, c, f, d, o, bc, bf in rows)
                 + '</tbody></table></div>'
                 + ('<p class="stnote">“Against”: the 26 days before.</p>' if cmp_ else '')
                 + '</div>')
    ages = bars([("Under a week", 19/22, "19"), ("1 to 4 weeks", 1, "22"), ("1 to 3 months", 11/22, "11"), ("Older", 5/22, "5")], label="Age of what is open")
    body = (figs + mult + cap
            + '<p class="stnote">1 November: <b>166</b> tasks sorted by the import and <b>65</b> closed at the changeover. Each is one marked count, never a bar. '
              'Open on 1 November is rebuilt and approximate (the nightly snapshot begins later).</p>'
            + split
            + f'<div><p class="sub">How old what is open is · 57 tasks</p>{ages}'
              '<p class="stnote" style="margin-top:6px">Apart from these: <b>6</b> multi-step tasks and <b>1</b> long-term goal, under Multi-step work.</p></div>')
    return panel("flow", "Flow", "110 came in", body, fhead="110 came in · 84 finished · 19 dropped · 64 open now")


def p_follow(s):
    cmp_ = s["compare"]
    if s["thin"]:
        a = ('<div><div class="stshare"><div class="sth"><b>Outside deadlines</b><span class="base">7 came due · 4 resolved</span></div>'
             + share([("c-ok", "on time", 3), ("c-day", "within a day", 1), ("c-late", "late", 0), ("c-miss", "missed", 0), ("c-aside", "set aside ahead", 0)], "Outside deadlines")
             + '<p class="stnote">Under 10 resolved: counts only, no rate.</p>'
             '<p class="stout">Not in the rate: <b>2</b> finished with the day unknown (closed at the changeover) · <b>1</b> finished, how unknown (a Canvas close whose state was never kept).</p></div></div>')
        b = ('<div><div class="stshare"><div class="sth"><b>Your own commitments</b></div>'
             + NONE("1 November 2026", "Who set a date, and when it moved, is known only from then.") + '</div></div>')
        body = (f'<div class="sttwo">{a}{b}</div>'
                '<p class="stnote">Undated commitments, by the day they closed: done <b>29</b> · dropped <b>12</b> · let go <b>0</b> · open <b>181</b>.</p>'
                '<p class="stnote">Imported from Notion: a close day here is the day it was recorded there.</p>')
        return panel("follow", "Follow-through", "7 came due", body, fhead="Outside deadlines: 3 of 4 on time (under 10, counts only)")
    outside = [("c-ok", "on time", 14), ("c-day", "within a day", 2), ("c-late", "late", 1), ("c-miss", "missed", 1), ("c-aside", "set aside ahead", 1)]
    outside.append(("c-after", "dropped after it passed", 0))
    own = [("c-ok", "on time", 5), ("c-day", "within a day", 1), ("c-late", "late", 0), ("c-aside", "set aside ahead", 3), ("c-after", "dropped after it passed", 0)]
    a = ('<div><div class="stshare"><div class="sth"><b>Outside deadlines</b><span class="big">14 of 19</span><span class="base">on time (74%) · and 2 within a day</span></div>'
         + share(outside, "Outside deadlines, 19 resolved")
         + (f'<p class="stvs">The 26 days before: <b>9 of 15</b> on time (60%), and 3 within a day (imported from Notion).</p>' if cmp_ else "")
         + '<p class="stout">Not in the rate: <b>3</b> finished with the day unknown · <b>1</b> finished, how unknown · <b>1</b> open and overdue.</p>'
         '<p class="stnote">The one late: 3 days late. The one missed: a Canvas item graded with no credit, nothing handed in.</p></div></div>')
    b = ('<div><div class="stshare"><div class="sth"><b>Your own commitments</b><span class="big">5 of 9</span><span class="base">on time · and 1 within a day</span></div>'
         + share(own, "Your own commitments, 9 resolved")
         + ('<p class="stvs">The 26 days before: not enough records yet (kept since 1 November 2026).</p>' if cmp_ else "")
         + '<p class="stnote">Under 10 resolved: counts only, no rate.</p>'
         '<p class="stout">Not in the rate: <b>2</b> open and ahead.</p></div></div>')
    split = ""
    if s["split"]:
        split = ('<div><p class="sub">By area · each figure on its own base</p><div class="stscroll"><table class="utable"><thead><tr><th>Area</th><th>Outside deadlines</th><th>Your own commitments</th></tr></thead><tbody>'
                 + "".join(f"<tr><td>{a_}</td><td>{o}</td><td>{w}</td></tr>" for a_, o, w in
                           [("Academics", "11 of 14 on time, 2 within a day", "2 of 3"), ("Research", "2 of 3", "1 of 2"), ("Work", "1 of 2", "2 of 3"), ("Personal", "none came due", "0 of 1")])
                 + '</tbody></table></div><p class="stnote">Under 10 resolved in a row: counts only.</p></div>')
    body = (f'<div class="sttwo">{a}{b}</div>{split}'
            '<p class="stnote">Never added together: outside deadlines are mostly coursework judged by the day a sweep saw them.</p>'
            '<details class="stmore"><summary>Dates moved, undated commitments, why dropped</summary><div>'
            '<div class="stfigs">'
            '<div class="stfig"><span class="n">4</span><span class="l">dates moved ahead of time</span></div>'
            '<div class="stfig"><span class="n">2</span><span class="l">moved after they passed</span></div>'
            '<div class="stfig"><span class="n">6</span><span class="l">dates heard, not taken on</span></div></div>'
            '<p class="stnote">Undated commitments, by the day they closed: done <b>53</b> · dropped <b>13</b> · let go <b>3</b> · open <b>45</b>.</p>'
            '<p class="stnote">Why dropped, by your answers: not needed any more <b>7</b> · no time for it <b>4</b> · not sure <b>2</b> · not answered <b>6</b>.</p>'
            '</div></details>')
    return panel("follow", "Follow-through", "24 came due", body, fhead="Outside deadlines 14 of 19 on time · your own 5 of 9")


def p_where(s):
    cmp_, split = s["compare"], s["split"]
    if split:
        x = '<span class="x"> + </span>'
        rows = [("Academics", .41, f"41% of 31 tasks{x}2 L", .48, "48%"), ("Research", .29, f"29% of 23{x}3 L", .22, "22%"),
                ("Work", .22, f"22% of 17{x}1 L", .21, "21%"), ("Personal", .08, "8% of 7", .09, "9%")]
        head = "Share of estimated effort, by area"
    else:
        x = '<span class="x"> + </span>'
        rows = [("Project A", .34, f"34% of 22 tasks{x}2 L", .30, "30%"), ("Project B", .22, f"22% of 19{x}1 L", .27, "27%"),
                ("Project C", .17, "17% of 14", .14, "14%"), ("Project D", .12, f"12% of 10{x}3 L", .11, "11%"),
                ("Project E", .09, "9% of 8", .12, "12%"), ("Project F", .06, "6% of 5", .06, "6%")]
        head = "Share of estimated effort, by project"
    if s["thin"]:
        x = '<span class="x"> + </span>'
        rows = [("Project A", .38, f"38% of 13 tasks{x}2 L"), ("Project B", .25, f"25% of 9{x}1 L"), ("Project C", .14, "14% of 6"),
                ("Project D", .11, "11% of 4"), ("Project E", .08, "8% of 3"), ("Project F", .04, "4% of 2")]
        body = ('<p class="stnote"><b>Estimated from task sizes, not yet checked against your answers.</b> Among the 37 finished tasks sized below large.</p>'
                f'<div><p class="sub">{head}</p>{bars(rows, label=head)}</div>'
                '<p>About <b>30 to 55 hours</b> over XS, S and M, plus <b>4 large tasks</b>, from a few days to several weeks each, not in the hours.</p>'
                '<p class="stnote">Recorded meetings: <b>not enough records yet</b>, their length is kept since the record began (stage 1a).</p>')
        return panel("where", "Where it went", "37 tasks below large", body, fhead="Most to Project A, then Project B · estimated from sizes", phfold=True)
    mix = share([("sz1", "XS", 13), ("sz2", "S", 36), ("sz3", "M", 29), ("sz4", "L", 6)], "Finished tasks by size")
    body = (f'<p class="stnote"><b>Estimated from task sizes, not yet checked against your answers</b> (5 answers a size are needed; you have given 3). '
            'Among the 78 finished tasks sized below large.</p>'
            f'<div><p class="sub">{head}</p>{bars(rows, compare=cmp_, label=head)}'
            '<p class="stcap">Each share is of the estimated hours, over the finished tasks below large it names; “+ 2 L”: large tasks counted beside it, not in it.</p>'
            + ('<p class="stcap"><span class="key"><i></i>this month</span><span class="key"><i class="before"></i>the 26 days before</span></p>' if cmp_ else '')
            + '</div>'
            '<p>About <b>70 to 120 hours</b> over XS, S and M, plus <b>6 large tasks</b>, from a few days to several weeks each, not in the hours.</p>'
            f'<div><p class="sub">Finished tasks by size · 84</p>{mix}</div>'
            '<p class="stnote">Recorded meetings: <b>14 hours</b> (Project B 6, Project A 4, Project D 3, others 1). Their length, not time spent on the tasks; never added in.</p>'
            '<p class="stnote">Claude Code ran <b>3 hours</b> on your tasks (2 hand-offs). Claude\'s time, never yours.</p>')
    return panel("where", "Where it went", "78 tasks below large", body,
                 fhead="Most to Project A, then Project B · estimated from sizes", phfold=True)


def p_multi(s):
    if s["thin"]:
        body = NONE("10 November 2026", "That is when steps were first linked to their tasks.")
        return panel("multi", "Multi-step work and long-term goals", "", body, fhead="Not enough records yet", phfold=True)
    rows = [("Task-341", "Project C data pipeline rewrite", 5, 3, False, False, "at least 19 days · recorded 4 Nov · first step linked 10 Nov", True),
            ("Task-388", "Grant report, all sections", 6, 6, True, False, "reached 21 Nov · 17 days from the first step · recorded 3 Nov", False),
            ("Task-402", "Conference poster and abstract", 3, 1, False, False, "at least 9 days · recorded 12 Nov", False),
            ("Task-417", "Course project deliverables", 4, 4, True, False, "reached 25 Nov · recorded and reached within 6 days", False)]
    def r(code, nm, n, d, reached, _, fx, lt):
        pct = d / n * 100
        chip = ' <span class="chip lt">Long-term</span>' if lt else ""
        return (f'<div class="ms{" reached" if reached else ""}"><span class="nm"><span class="code">{code}</span>{esc(nm)}{chip}</span>'
                f'<span class="pr"><span class="bar"><span style="width:{pct:.0f}%"></span></span>{d} of {n} steps{" · reached" if reached else ""}</span>'
                f'<span class="fx">{esc(fx)}</span></div>')
    body = ('<div class="stfigs"><div class="stfig"><span class="n">8</span><span class="l">tasks with steps</span></div>'
            '<div class="stfig"><span class="n">2</span><span class="l">reached this month</span></div>'
            '<div class="stfig"><span class="n">5 of 24</span><span class="l">steps closed this month</span></div>'
            '<div class="stfig"><span class="n">1</span><span class="l">marked Long-term</span></div></div>'
            + '<div class="stms">' + "".join(r(*x) for x in rows) + '</div>'
            '<p class="stnote"><button class="linkish">4 more tasks with steps</button> · Long-term goals without steps: <b>1</b>, in progress (<span class="code">Task-215</span> Finish the thesis proposal).</p>'
            '<p class="stnote">Kept since 10 November 2026, when steps were first linked.</p>')
    return panel("multi", "Multi-step work and long-term goals", "8 tasks with steps", body,
                 fhead="2 reached this month · 8 with steps, 1 marked Long-term", phfold=True)


def p_sources(s):
    top = 211 if s["thin"] else 82
    def row(name, f, d, l, o):
        n = f + d + l + o
        return (f'<div><div class="stshare"><div class="sth"><b>{name}</b><span class="base">{n} tasks</span></div>'
                + share([("c-ok", "finished", f), ("c-aside", "dropped", d), ("c-let", "let go", l), ("c-open", "open", o)], name, n / top) + '</div></div>')
    if s["thin"]:
        body = row("Recordings", 30, 9, 0, 172) + row("Canvas", 9, 2, 0, 11) + row("Mail", 2, 1, 0, 9)
    else:
        body = (row("Recordings", 41, 11, 2, 28) + row("Canvas", 11, 1, 0, 2) + row("Mail", 4, 3, 0, 2)
                + '<p class="stnote">Also: Claude (chat, a connector) 3 tasks, the calendar 1, by hand 1.</p>'
                '<p class="stnote">Per recording: <b>19</b> recordings made <b>82</b> tasks, half of them 3 or fewer; the most from one, 11, of which 6 are finished.</p>'
                '<p class="stnote">Not a real task, by your answers: <b>4</b>, all from recordings.</p>')
    return panel("sources", "Sources", "110 tasks" if not s["thin"] else "270 tasks", body,
                 fhead="Recordings 82 tasks, 41 finished · Canvas 14, 11 finished", phfold=True)


def p_days(s):
    rows = [("XS", 1, 4, "half in <b>1</b> day, 4 in 5 in <b>4</b>"), ("S", 2, 6, "half in <b>2</b>, 4 in 5 in <b>6</b>"),
            ("M", 4, 11, "half in <b>4</b>, 4 in 5 in <b>11</b>"), ("L", 9, 30, "half in <b>9</b>, 4 in 5 not yet")]
    tr = "".join(f'<span>{sz}</span><span class="tr"><span class="r" style="left:{a/30*100:.1f}%;width:{(b-a)/30*100:.1f}%"></span>'
                 f'<span class="d" style="left:{a/30*100:.1f}%"></span></span><span class="val">{t}</span>' for sz, a, b, t in rows)
    ax = '<span></span><span class="tk" aria-hidden="true"><span style="left:0">0</span><span style="left:33.3%">10</span><span style="left:66.7%">20</span><span style="left:100%">30 days</span></span><span></span>'
    body = ('<p class="stnote">For the 110 tasks you learned of this month; open ones are kept in as still open. In days only, never hours.</p>'
            f'<div class="strange-rows" role="img" aria-label="Days from asked to finished, by size: XS half in 1 day, 4 in 5 in 4; S 2 and 6; M 4 and 11; L half in 9, 4 in 5 not yet">{ax}{tr}</div>'
            '<p class="stcap"><span class="key"><i style="border-radius:50%"></i>half took this long or less</span><span class="key"><i style="background:var(--accent-soft);border:1px solid var(--accent)"></i>to where 4 in 5 had finished</span></p>'
            '<p class="stnote">Still open after 14 days: <b>18 of 110</b>. A close is recorded when a sweep or your next Review sees it. Left out: <b>2</b> closes with no day.</p>')
    if s["thin"]:
        body = ('<p class="stnote">For the 270 tasks learned of in September. Left out: <b>65</b> closed at the changeover and <b>8</b> with no close day.</p>'
                f'<div class="strange-rows">{ax}{tr}</div>')
    return panel("days", "Days from asked to finished", "110 learned of", body,
                 fhead="Half of the M tasks in 4 days or less", phfold=True)


def p_rhythm(s):
    wd = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    if s["thin"]:
        body = ('<div><p class="sub">When closes were recorded</p>' + NONE("1 November 2026", "Imported closes carry Notion\'s day, not the moment they were recorded.") + '</div>'
                f'<div><p class="sub">When recordings happened · 31 recordings</p>{cols([6, 5, 7, 4, 5, 2, 2], wd, label="Recordings by weekday")}</div>'
                '<div><p class="sub">Review sittings</p>' + NONE("20 November 2026") + '</div>'
                '<div><p class="sub">Voice sessions</p>' + NONE("19 November 2026") + '</div>')
        return panel("rhythm", "Rhythm", "", body, fhead="31 recordings · the rest not yet kept", phfold=True)
    hours = [0, 0, 0, 0, 0, 0, 0, 1, 3, 6, 8, 7, 4, 5, 9, 8, 6, 4, 3, 5, 7, 4, 2, 2]
    hstrip = ('<div class="sthours" role="img" aria-label="Closes by hour of the day, most between 14:00 and 15:00 and between 10:00 and 11:00">'
              + "".join(f'<i style="height:{v/9*100:.0f}%"></i>' for v in hours)
              + '</div><div class="sthaxis" aria-hidden="true"><span>0:00</span><span>6:00</span><span>12:00</span><span>18:00</span><span>24:00</span></div>'
              '<p class="stnote" style="margin-top:4px">Most between 14:00 and 15:00 (<b>9</b>) and between 10:00 and 11:00 (<b>8</b>).</p>')
    body = (f'<div><p class="sub">When closes were recorded, by weekday · 84</p>{cols([14, 12, 18, 9, 11, 10, 10], wd, label="Closes by weekday")}'
            '<p class="stcap">When a close was recorded (a tap, a sweep, a Review), not when the work was done.</p></div>'
            f'<div><p class="sub">By hour</p>{hstrip}</div>'
            f'<div><p class="sub">When recordings happened · 19</p>{cols([4, 3, 5, 2, 3, 1, 1], wd, label="Recordings by weekday")}</div>'
            '<div class="stfigs">'
            '<div class="stfig"><span class="n">4</span><span class="l">Review sittings a week</span><span class="vs">since 20 Nov</span></div>'
            '<div class="stfig"><span class="n">12</span><span class="l">items a sitting, half</span><span class="vs">or fewer</span></div>'
            '<div class="stfig"><span class="n">9 · 19</span><span class="l">Review aloud · Talk sessions</span><span class="vs">since 19 Nov</span></div>'
            '<div class="stfig"><span class="n">11 of 58</span><span class="l">Applies by voice</span><span class="vs">the rest by hand</span></div></div>'
            '<p class="stnote">Follow-up questions on Review: asked <b>23</b>, answered <b>15</b>, not sure <b>2</b>, let pass <b>6</b>.</p>')
    return panel("rhythm", "Rhythm", "84 closes", body, fhead="Closes spread over all seven days · 4 Review sittings a week", phfold=True)


def p_people(s):
    rows = [("Person A", 1, "5 tasks · 3 finished"), ("Person B", .6, "3 · 2 finished"), ("Person C", .4, "2 · 1 open"), ("Person D", .4, "2 · 2 finished")]
    body = ('<div class="stfigs"><div class="stfig"><span class="n">9</span><span class="l">people you owe work to</span><span class="vs">3 new</span></div>'
            '<div class="stfig"><span class="n">4</span><span class="l">you wait on</span></div>'
            '<div class="stfig"><span class="n">17</span><span class="l">tasks owed</span><span class="vs">9 finished · 2 dropped · 6 open</span></div></div>'
            f'<div><p class="sub">Most tasks owed to</p>{bars(rows, label="Tasks owed, by person")}</div>'
            '<p class="stnote">Names as the records wrote them; private, never in a public page or the resume.</p>')
    if s["thin"]:
        body = '<p class="stnote">Owed to <b>6</b> people, <b>11</b> tasks (imported: the field was filled by the import\'s reading).</p>'
    return panel("people", "People", "9 people", body, fhead="Owe work to 9 people, wait on 4", phfold=True)


def p_claude(s):
    if s["thin"]:
        return panel("claude", "What Claude proposed", "", NONE("1 November 2026", "Who proposed and who accepted is recorded from then."),
                     fhead="Not enough records yet", phfold=True)
    rows = [("Mail suggestions", 21, 9, 11, 1), ("Recording proposals", 14, 10, 4, 0), ("Planner proposals", 6, 4, 2, 0),
            ("Link suggestions", 18, 7, 11, 0), ("Filing", 12, 10, 2, 1), ("Ripples", 9, 8, "—", 1)]
    tb = ('<div class="stscroll"><table class="utable"><thead><tr><th>Kind</th><th class="num">Offered</th><th class="num">Accepted</th><th class="num">Dismissed</th><th class="num">Undone</th></tr></thead><tbody>'
          + "".join(f'<tr><td>{k}</td><td class="num" data-l="offered">{a}</td><td class="num" data-l="accepted">{b}</td><td class="num" data-l="dismissed">{c}</td><td class="num" data-l="undone">{d}</td></tr>' for k, a, b, c, d in rows)
          + '</tbody></table></div>')
    body = (tb + '<div><p class="sub">The assistant · since 19 November</p>'
            '<p class="stnote">Cards: made <b>6</b>, accepted <b>3</b>, discarded <b>2</b>, expired <b>1</b>. Rows the voice model staged that you applied: <b>4</b>. '
            'Web lookups: none yet. What left the machine: <b>9</b> (see Log, What left).</p>'
            '<p class="stnote">Hand-offs: drafted <b>6</b>, copied <b>2</b>, sent <b>3</b>; approved <b>2</b>, refused by you <b>1</b>; finished <b>2</b>.</p>'
            '<p class="stnote">All counts: too few for any rate.</p></div>')
    return panel("claude", "What Claude proposed", "80 offered", body, fhead="80 offered, 48 accepted · the assistant: 6 cards", phfold=True)


def p_estimates(s):
    if s["thin"]:
        return panel("estimates", "Your estimates", "", NONE("your first answer"), fhead="Not enough records yet", phfold=True)
    body = ('<p class="stnote">Line by line as your answers arrive. Your answers set these ranges; nothing else changes.</p>'
            '<ul style="margin:0;padding-left:18px;display:flex;flex-direction:column;gap:4px">'
            '<li>Small tasks: <b>2</b> answers, both “about an hour”; the capture prompt means about an hour by S.</li>'
            '<li>Large tasks: <b>1</b> answer, “a few days”. Five are needed before large tasks get a range.</li>'
            '<li>Your longest answered task, <span class="code">Task-388</span>: “a week or more”, finished 17 days after you learned of it. Two different things.</li></ul>')
    return panel("estimates", "Your estimates", "3 answers", body, fhead="3 answers so far", phfold=True)


def p_curio(s):
    if s["thin"]:
        return ""
    body = ('<ul style="margin:0;padding-left:18px;display:flex;flex-direction:column;gap:4px">'
            '<li>Longest-lived task finished: <span class="code">Task-118</span>, <b>71</b> days from asked to finished.</li>'
            '<li>Fastest firm turnaround: <span class="code">Task-455</span>, finished the day it was asked.</li>'
            '<li>Most-mentioned: <span class="code">Task-341</span>, in <b>7</b> recordings.</li>'
            '<li>The recording with the most actions: <b>11</b>, of which <b>6</b> are finished.</li>'
            '<li>Firm tasks finished on the very day: <b>4 of 19</b>.</li></ul>')
    return panel("curio", "Curiosities", "", body, fhead="Longest-lived finished task: 71 days", phfold=True)


def p_kinds(s):
    kinds = [("Writing", 1, "24 tasks · 31% of effort"), ("Analysis", 17/24, "17 · 26%"), ("Coordination", 15/24, "15 · 11%"),
             ("Coursework", 12/24, "12 · 17%"), ("Coding", 9/24, "9 · 12%"), ("Admin", 7/24, "7 · 3%")]
    skills = [("Data analysis", "11", "7 Oct", "24 Nov", "A, C"), ("Technical writing", "9", "2 Sep", "25 Nov", "A, B, D"),
              ("Python", "8", "16 Sep", "21 Nov", "C"), ("Presenting", "4", "9 Oct", "19 Nov", "B, D"), ("Statistics", "4", "1 Oct", "18 Nov", "A")]
    grid_rows = [("Data analysis", [5, 0, 4, 2, 0, 0]), ("Technical writing", [4, 3, 0, 2, 0, 0]), ("Python", [0, 0, 8, 0, 0, 0]),
                 ("Presenting", [0, 3, 0, 1, 0, 0]), ("Statistics", [4, 0, 0, 0, 0, 0])]
    def cls(v): return "z" if v == 0 else "s1" if v <= 1 else "s2" if v <= 3 else "s3" if v <= 5 else "s4"
    grid = ('<div class="stscroll"><table class="stgrid" aria-label="Finished tasks, skill by project"><thead><tr><th></th>'
            + "".join(f"<th>{p}</th>" for p in "ABCDEF") + '</tr></thead><tbody>'
            + "".join(f'<tr><th>{n}</th>' + "".join(f'<td class="{cls(v)}">{v if v else "·"}</td>' for v in vs) + '</tr>' for n, vs in grid_rows)
            + '</tbody></table></div><p class="stcap">Projects A to F across; each cell is finished tasks.</p>')
    sk = ('<div class="stscroll"><table class="utable"><thead><tr><th>Skill</th><th class="num">Finished</th><th>First seen</th><th>Last seen</th><th>Projects</th></tr></thead><tbody>'
          + "".join(f'<tr><td>{a}</td><td class="num" data-l="finished">{b}</td><td data-l="first">{c}</td><td data-l="last">{d}</td><td data-l="">{e}</td></tr>' for a, b, c, d, e in skills)
          + '</tbody></table></div>')
    body = ('<p class="stnote"><b>61 of 84</b> finished tasks tagged; these count only those. A task with several skills counts once under each.</p>'
            f'<div><p class="sub">Finished tasks by kind, and share of estimated effort</p>{bars(kinds, label="Finished tasks by kind")}</div>'
            f'<div><p class="sub">Skills</p>{sk}<p class="stnote"><button class="linkish">14 more skills</button></p></div>'
            f'<div><p class="sub">Skill by project</p>{grid}</div>'
            '<p class="stnote">Dropped, by kind: Coordination <b>6</b>, Admin <b>4</b>, Writing <b>3</b>, others <b>3</b>.</p>')
    return panel("kinds", "Kinds and skills", "61 of 84 tagged", body, fhead="Most finished: Writing 24, Analysis 17", phfold=True)


def p_signals(s):
    counted = [("Someone was waiting", 1, "23"), ("Outside deadline", 19/23, "19"), ("Step toward a goal", 9/23, "9")]
    read = [("Planning", 6/23, "6"), ("Leading", 4/23, "4"), ("Presenting", 3/23, "3"), ("Teaching", 2/23, "2")]
    body = ('<p class="stnote">Of the <b>84</b> finished tasks. Read by the model: over the <b>61</b> tagged only, checked by Check tags.</p>'
            f'<div><p class="sub">Counted from the record · of 84</p>{bars(counted, label="Signals counted from the record")}</div>'
            f'<div><p class="sub">Read by the model · of 61 tagged</p>{bars(read, label="Signals read by the model")}</div>'
            '<p>Leading, teaching, presenting and planning: about <b>1 in 8</b> of the estimated effort (from sizes, not yet checked).</p>')
    return panel("signals", "Signals", "61 tagged", body, fhead="Someone was waiting on 23 · leading and teaching 6", phfold=True)


def time_block(s):
    tasks = [("Task-471", "Revise the poster draft", "finished Tue 24 Nov"), ("Task-466", "Write up the lab notes for Project C", "finished Sat 21 Nov"),
             ("Task-459", "Reply to the reviewers on the abstract", "finished Thu 19 Nov")]
    ans = ["under 30 min", "about an hour", "a few hours", "about a day", "a few days", "a week or more"]
    t = "".join(f'<div class="sttask{" ph-more" if i >= 2 else ""}"><div class="tt"><span class="code">{c}</span><span class="name">{esc(n)}</span><span class="when">{w}</span></div>'
                f'<div class="stans" role="group" aria-label="About how much of your own time did {c} take?">'
                + "".join(f'<button class="schip">{a}</button>' for a in ans) + '<button class="schip ns">Not sure</button></div></div>' for i, (c, n, w) in enumerate(tasks))
    return ('<section class="sttime"><h3>How long did these take?</h3>'
            '<p class="hint">4 finished tasks you have not answered for. About how much of your own time each took; one tap saves it, with Undo.</p>'
            + t + '<p class="stnote" style="margin:8px 0 0;font-size:12px;color:var(--muted)"><button class="linkish dt-only">1 more</button><button class="linkish ph-only">2 more</button> · answers you gave can be changed here too.</p></section>')


def question_box(s):
    q = "Which project had the most deadlines that went past their day this month?"
    a = ("<p>So far this month. Outside deadlines: <b>2 of the 3</b> that went past their day were Project A's (1 late, 1 missed). "
         "Your own commitments: none went past; 3 were set aside ahead of time.</p>"
         "<p>Both figures are on the Follow-through panel; split it by project to see each one.</p>")
    return ('<div class="ptoday pstats"><div class="place"><div class="phead"><span>Ask about these stats</span><span class="spacer"></span>'
            '<span class="phint">the same figures as the panels · a turn is a Claude run</span></div>'
            f'<div class="pmsg user">{esc(q)}</div><div class="pmsg ai">{a}</div>'
            '<div class="preply"><textarea class="grow" rows="1" placeholder="Ask a follow-up" aria-label="Ask about these stats"></textarea><button class="btn">Ask</button></div>'
            '<div class="pchips"><span class="chip">$0.04</span><span class="chip">9 s</span><a href="#">Also kept as a thread in Chat</a></div></div>'
            '<button class="btn small pclose">Close</button></div>')

# ---------------------------------------------------------------- the page

def pickers(s):
    per = "Custom range" if s["thin"] else "This month"
    opts = "".join(f"<option{' selected' if o == per else ''}>{o}</option>" for o in
                   ["This week", "Last week", "This month", "Last month", "The last 12 months", "All time", "Custom range"])
    splits = ["Nothing", "Project", "Area", "Source"] + (["Type", "Skill", "Signal"] if s["tags"] else [])
    cur = "Area" if s["split"] else "Nothing"
    sp = "".join(f"<option{' selected' if o == cur else ''}>{o}</option>" for o in splits)
    rng = ('<span class="strange"><input type="date" value="2026-09-01" aria-label="From"> to <input type="date" value="2026-09-30" aria-label="To"></span>' if s["thin"] else "")
    word = "month" if not s["thin"] else "30 days"
    return (f'<div class="stbar"><label class="stl per">Period <select class="stperiod">{opts}</select></label>{rng}'
            f'<label class="stcmp"><input type="checkbox"{" checked" if s["compare"] else ""}> Compare with the {word} before</label>'
            f'<label class="stl spl">Split by <select>{sp}</select></label></div>')


def said(s):
    if s["thin"]:
        return ('<p class="stsaid"><b>1 to 30 September 2026.</b> All of it imported from Notion: history is kept since 1 November 2026, '
                'so panels that need it say so.</p>')
    c = ", compared with the 26 days before (6 to 31 October)" if s["compare"] else ""
    sp = ", split by area" if s["split"] else ""
    return (f'<p class="stsaid"><b>1 to 26 November 2026{c}{sp}.</b> History since 1 November 2026; before that, imported from Notion.</p>')


def stats_page(s):
    p = [p_flow(s), p_follow(s), p_where(s)]
    if s["tags"]:
        p += [p_kinds(s), p_signals(s)]
    p += [p_multi(s), p_sources(s), p_days(s), p_rhythm(s), p_people(s), p_claude(s), p_estimates(s), p_curio(s)]
    return (f'<div class="stats">{pickers(s)}{said(s)}{"".join(p)}'
            f'{"" if s["thin"] else time_block(s)}{question_box(s) if not s["thin"] else ""}</div>')


RAIL = """<h2><span class="lbl">Top <span>5 of 7</span></span><button class="tog" aria-expanded="true" aria-label="Fold the Top list"></button></h2>
<ol>
<li class="crit"><span class="rank">1</span><span class="tb"><span class="t">Submit the methods section draft</span><span class="m"><span class="code">Task-462</span><span>Project A</span><span class="due crit">yesterday · hard</span></span></span></li>
<li class="warn"><span class="rank">2</span><span class="tb"><span class="t">Send the budget sheet for review</span><span class="m"><span class="code">Task-470</span><span>Project D</span><span class="due warn">tomorrow</span></span></span></li>
<li><span class="rank">3</span><span class="tb"><span class="t">Read the two papers for the reading group</span><span class="m"><span class="code">Task-448</span><span>Project B</span><span class="due">Tue 1 Dec</span></span></span></li>
<li><span class="rank">4</span><span class="tb"><span class="t">Fix the import step of the pipeline</span><span class="m"><span class="code">Task-455</span><span>Project C</span><span class="due">no date</span></span></span></li>
<li><span class="rank">5</span><span class="tb"><span class="t">Book the room for the workshop</span><span class="m"><span class="code">Task-473</span><span>Project E</span><span class="due">Sat 5 Dec</span></span></span></li>
</ol><div class="drop">Drag a row here, or press <b>t</b></div>"""

TABS = ["today", "timeline", "projects", "review", "search", "chat", "log", "settings", "stats"]


def header(s):
    names = {"today": "Today", "timeline": "Timeline", "projects": "Projects", "review": "Review", "search": "Search", "chat": "Chat", "log": "Log", "settings": "Settings", "stats": "Stats"}
    n = {"today": '<span class="n">12</span>', "review": '<span class="n">9</span>'}
    tabs = "".join(f'<button role="tab" data-tab="{t}" aria-selected="{str(t == "stats").lower()}">{names[t]}{n.get(t, "")}</button>' for t in TABS)
    talk = (f'<button class="btn small talk" data-aloud="talk"><span class="ai" aria-hidden="true">{MIC}</span><span>Talk</span></button>'
            if s["talk_button"] else "")
    return (f'<header class="bar"><div class="brand"><span class="dot"></span>Factotum <small>· Thu, Nov 26</small></div>'
            f'<nav class="tabs" role="tablist" id="tabs">{tabs}</nav><span class="talkslot">{talk}</span>'
            '<a class="vhelp" href="#">What can I say?</a><div class="spacer"></div>'
            '<div class="remind"><span>Review at</span><span class="pill">18:00</span></div></header>')


def aloud_bar(s):
    if not s["talk_live"]:
        return '<div class="aloud" id="aloud" hidden><div id="aloud-row"></div></div>'
    btn = lambda icon, label: f'<button class="ab" aria-label="{label}" title="{label}"><span class="ai" aria-hidden="true">{icon}</span><span class="al">{label}</span></button>'
    return ('<div class="aloud st-speaking claude" id="aloud"><div id="aloud-row"><span class="adot" aria-hidden="true"></span><b class="aword" role="status">Answering</b>'
            '<span class="atext" aria-hidden="true">So far this month. Outside deadlines, most that went past their day were for Project A, two of three.</span>'
            f'<span class="abtns">{btn(MIC, "Listen")}{btn(TYPE, "Type")}{btn(PAUSE, "Pause")}{btn("✕", "Stop")}</span></div></div>')


def stack(s):
    if not s["talk_live"]:
        return '<section class="assist" id="assist" aria-label="Assistant" hidden></section>'
    ex = [("how was my week", "Since Monday. You finished eleven, and dropped two. Fourteen came in. Sixty-four are open now, three of them overdue. More on the Stats tab.", []),
          ("which project slipped most", "So far this month. Outside deadlines, most that went past their day were for Project A, two of three. Your own commitments, none went past their day. More on the Stats tab.", [])]
    strip = "".join(f'<li class="ax"><div class="aheard"><b>You</b> {esc(h)}</div><div class="asaid"><b>Factotum</b> {esc(t)}</div></li>' for h, t, _ in ex)
    return ('<section class="assist" id="assist" aria-label="Assistant">'
            '<div class="ablock dt-only"><h3 class="ahead"><button class="afold" aria-expanded="true">Conversation</button><a class="athread" href="#">The whole session in Chat</a></h3>'
            f'<ul class="astrip">{strip}</ul></div>'
            '<div class="ablock folded ph-only"><h3 class="ahead"><button class="afold" aria-expanded="false">Conversation</button><a class="athread" href="#">The whole session in Chat</a></h3></div>'
            '</section>')


def page(name, s, note):
    body_cls = " ".join(c for c in ["assist-on" if s["talk_live"] else "", "aloud-on aloud-aok" if s["talk_live"] else ""] if c)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>Stats mockup: {esc(note)}</title>
<link rel="stylesheet" href="{APP_CSS}">
<link rel="stylesheet" href="stats.css">
<style>/* mockup scaffolding only, never lifted */{SCAFFOLD}</style>
</head>
<body class="{body_cls}">
<div class="app">
{header(s)}
{aloud_bar(s)}
<main>
<aside class="rail" id="rail">{RAIL}</aside>
{stack(s)}
<div class="panel" id="panel">{stats_page(s)}</div>
</main>
</div>
<div class="mocknote">{esc(name)}</div>
<script>
/* The state switch, and what app.js does per width: the header's height, the Top list's fold (#rail-min), the theme (#dark / #light), the selected tab in view on a phone. */
(function () {{
  var h = location.hash;
  if (h.indexOf('rail-min') >= 0 || (h.indexOf('rail-open') < 0 && window.matchMedia('(max-width: 860px)').matches)) {{ document.getElementById('rail').classList.add('collapsed'); document.querySelector('main').classList.add('rail-min'); }}
  if (h.indexOf('dark') >= 0) document.documentElement.setAttribute('data-theme', 'dark');
  if (h.indexOf('light') >= 0) document.documentElement.setAttribute('data-theme', 'light');
  var bar = document.querySelector('header.bar'); document.documentElement.style.setProperty('--bar-h', bar.offsetHeight + 'px');
  if (window.matchMedia('(max-width: 700px)').matches) {{ var t = document.querySelector('#tabs [aria-selected=true]'); if (t) t.scrollIntoView({{ block: 'nearest', inline: 'center' }}); window.scrollTo(0, 0); }}
}})();
</script>
</body>
</html>
"""


STATES = {
    "1-stage-1s": dict(compare=False, split=False, tags=False, talk_button=False, talk_live=False, thin=False, note="stage 1s, this month"),
    "2-split-compare": dict(compare=True, split=True, tags=False, talk_button=False, talk_live=False, thin=False, note="split by area, compare on"),
    "3-stage-1b-tags": dict(compare=False, split=False, tags=True, talk_button=True, talk_live=False, thin=False, note="stage 1b, kinds and signals"),
    "4-talk-live": dict(compare=False, split=False, tags=False, talk_button=False, talk_live=True, thin=False, note="stage 1v, a Talk session live"),
    "5-too-little-data": dict(compare=False, split=False, tags=False, talk_button=False, talk_live=False, thin=True, note="September, imported era only"),
}

if __name__ == "__main__":
    for name, s in STATES.items():
        (HERE / f"stats-{name}.html").write_text(page(name, s, s["note"]), encoding="utf-8")
        print("wrote", f"stats-{name}.html")

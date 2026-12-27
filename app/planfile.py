"""Hand-made plans: a planning brief to write one from, a plan file to load it, and catch-up instead of rebuilding.

A plan file (format "ibgod-plan", version 1) is JSON:
  {"format": "ibgod-plan", "version": 1, "title": "...", "note": "...",
   "settings": {"content_deadline": "YYYY-MM-DD" | null},                    optional
   "days": {"YYYY-MM-DD": {"minutes": 420, "note": "Holiday"}},              optional, sets those days' study time
   "tasks": [{"date": "YYYY-MM-DD", "subject": "physics" | null, "kind": "learn", "title": "...", "minutes": 60,
              "detail": "...", "topic_code": "B.4",                              optional
              "paper": {"component": "Paper 1", "sitting": "May 2025 TZ1"},   for kind paper / paper_review
              "event": 12,                                                      a Key dates id this task prepares for
              "meta": {"n": 2}}]}                                               optional extras

Loading one replaces every unfinished task except the ones the user added by hand, and switches the user to the hand-made
plan mode: re-planning then only moves missed sessions forward ("catch up") instead of rebuilding the plan.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import date, datetime, timedelta

from . import access, catalog, clock, db, planner

KINDS = ("learn", "practice", "review", "mixed", "prep", "paper", "paper_review", "coursework", "final", "custom")
MAX_TASKS = 3000
MAX_DAYS = 400
PHASE = {"learn": "content", "practice": "content", "review": "review", "mixed": "practice", "prep": "event", "paper": "papers",
         "paper_review": "papers", "coursework": "coursework", "final": "final", "custom": "custom"}


class PlanError(ValueError):
    """The plan file cannot be loaded; .errors lists every problem found."""

    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors[:5]))
        self.errors = errors


def _sittings(con: sqlite3.Connection, username: str, profile: dict) -> dict[tuple[str, str], dict[str, dict]]:
    """(subject, "Paper 1") -> {"May 2025 TZ1": sitting}, for papers this user can open and has not attempted."""
    out = {}
    for s in profile["subjects"]:
        for num, groups in planner._paper_sittings(con, username, s).items():
            out[(s["subject"], f"Paper {num}")] = {planner._sitting_label(g): g for g in groups}
    return out


def brief(con: sqlite3.Connection, username: str, today: date | None = None) -> dict:
    """Everything needed to write a plan by hand: time available per day, subjects, checklist, unused papers and key dates."""
    today = today or planner.today_local()
    access.bind(con, username)
    profile = planner.load_profile(con, username)
    ends = {s["subject"]: planner.subject_end(profile, s) for s in profile["subjects"]}
    last = max([today, *ends.values(), *(planner.parse_date(e["date"]) or today for e in profile["events"])])
    cap = planner.capacity_map(con, username, profile, today, last)
    notes = {r["date"]: r["note"] for r in db.rows(con, "SELECT date, note FROM day_overrides WHERE username=? AND date>=?", (username, today.isoformat()))}
    sit = _sittings(con, username, profile)
    subjects = []
    for s in profile["subjects"]:
        c = catalog.get_subject(s["subject"]) or {}
        subjects.append({
            "subject": s["subject"], "name": c.get("short") or s["subject"], "level": s["level"],
            "current_grade": s["current_grade"], "target_grade": s["target_grade"], "revision_ends": ends[s["subject"]].isoformat(),
            "components": [{"name": x["name"], "minutes": x["minutes"], "weight": x["weight"]} for x in c.get("assessment", {}).get(s["level"], [])],
            "topics": [{"code": t["code"], "name": t["name"], "unit": t["unit_name"], "coverage": t["coverage"], "confidence": t["confidence"]}
                       for t in planner.active_topics(profile, s)],
            "papers": {comp: [{"sitting": k, "markscheme": bool(g["markschemes"]), "previous_syllabus": g["legacy"]} for k, g in groups.items()]
                       for (sub, comp), groups in sit.items() if sub == s["subject"]},
        })
    done = db.rows(con, "SELECT kind, COUNT(*) n, SUM(minutes) m FROM tasks WHERE username=? AND status='done' GROUP BY kind", (username,))
    return {
        "format": "ibgod-brief", "version": 1, "user": username, "today": today.isoformat(),
        "settings": {k: profile["settings"].get(k) for k in ("session_month", "session_year", "weekly_minutes", "exam_start", "content_deadline", "plan_mode")},
        "days": [{"date": d.isoformat(), "minutes": m, **({"note": notes[d.isoformat()]} if d.isoformat() in notes else {})} for d, m in sorted(cap.items())],
        "subjects": subjects,
        "events": [{"id": e["id"], "date": e["date"], "kind": e["kind"], "subject": e["subject"], "title": e["title"], "note": e["note"], "prep_minutes": e["prep_minutes"]}
                   for e in profile["events"]],
        "done": {r["kind"]: {"tasks": r["n"], "minutes": r["m"]} for r in done},
        "plan_file": {"format": "ibgod-plan", "version": 1, "kinds": list(KINDS),
                      "help": (__doc__ or "").split("\n\n")[1]},
    }


def export(con: sqlite3.Connection, username: str) -> dict:
    """The current unfinished plan as a plan file, ready to edit and load again."""
    info = db.get_meta(con, f"plan:{username}", {}) or {}
    out = []
    for t in db.rows(con, "SELECT * FROM tasks WHERE username=? AND status='todo' ORDER BY date, sort, id", (username,)):
        meta = json.loads(t["meta"] or "{}")
        x = {"date": t["date"], "subject": t["subject"], "kind": t["kind"], "title": t["title"], "minutes": t["minutes"], "detail": t["detail"] or ""}
        if t["topic_code"]:
            x["topic_code"] = t["topic_code"]
        if t["kind"] in ("paper", "paper_review") and meta.get("component") and meta.get("sitting"):
            x["paper"] = {"component": meta["component"], "sitting": meta["sitting"]}
        if meta.get("event"):
            x["event"] = meta["event"]
        if meta.get("n"):
            x["meta"] = {"n": meta["n"]}
        if t["origin"] == "manual":
            x["added_by_hand"] = True
        out.append(x)
    return {"format": "ibgod-plan", "version": 1, "title": info.get("title") or "Exported plan", "note": info.get("note") or "", "exported_at": clock.now().isoformat(timespec="seconds"), "tasks": out}


def check(con: sqlite3.Connection, username: str, plan: dict, today: date | None = None) -> dict:
    """Validate a plan file. Returns {"errors": [...], "warnings": [...], "rows": [...], "days": {...}, "summary": {...}}."""
    today = today or planner.today_local()
    errors: list[str] = []
    warnings: list[str] = []
    if not isinstance(plan, dict) or plan.get("format") != "ibgod-plan" or plan.get("version") != 1:
        raise PlanError(['Not an IB God plan file (expected "format": "ibgod-plan", "version": 1).'])
    tasks = plan.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        raise PlanError(["The plan has no tasks."])
    if len(tasks) > MAX_TASKS:
        raise PlanError([f"Too many tasks ({len(tasks)}); the limit is {MAX_TASKS}."])
    access.bind(con, username)
    profile = planner.load_profile(con, username)
    subs = {s["subject"] for s in profile["subjects"]}
    topics = {s["subject"]: {t["code"] for t in planner.active_topics(profile, s)} for s in profile["subjects"]}
    events = {e["id"]: e for e in profile["events"]}
    sit = _sittings(con, username, profile)

    days: dict[str, dict] = {}
    raw_days = plan.get("days") or {}
    if not isinstance(raw_days, dict) or len(raw_days) > MAX_DAYS:
        errors.append("days must be an object of at most 400 dates.")
        raw_days = {}
    for ds, v in raw_days.items():
        d = planner.parse_date(ds)
        m = v.get("minutes") if isinstance(v, dict) else None
        if not d:
            errors.append(f"days: {ds!r} is not a date.")
        elif not isinstance(m, int) or not 0 <= m <= 720:
            errors.append(f"days {ds}: minutes must be 0 to 720.")
        elif d >= today:
            days[ds] = {"minutes": m, "note": str(v.get("note") or "")[:120] or None}
    settings = plan.get("settings") or {}
    if settings.get("content_deadline") and not planner.parse_date(settings["content_deadline"]):
        errors.append("settings.content_deadline is not a date.")

    rows = []
    used_papers: dict[tuple, int] = {}
    for n, t in enumerate(tasks, 1):
        where = f"task {n}"
        if not isinstance(t, dict):
            errors.append(f"{where}: not an object.")
            continue
        d = planner.parse_date(t.get("date"))
        kind, sub, title, mins = t.get("kind"), t.get("subject"), (t.get("title") or "").strip(), t.get("minutes")
        where = f"task {n} ({t.get('date')}, {title[:40] or 'no title'})"
        if not d:
            errors.append(f"{where}: bad date.")
            continue
        if d < today:
            errors.append(f"{where}: the date is in the past.")
        if kind not in KINDS:
            errors.append(f"{where}: kind must be one of {', '.join(KINDS)}.")
        if sub is not None and sub not in subs:
            errors.append(f"{where}: {sub!r} is not one of your subjects.")
        if not title or len(title) > 200:
            errors.append(f"{where}: title must be 1 to 200 characters.")
        if not isinstance(mins, int) or not 5 <= mins <= 600:
            errors.append(f"{where}: minutes must be 5 to 600.")
        code = t.get("topic_code")
        if code and sub in topics and not (code in topics[sub] or str(code).startswith("unit:")):
            warnings.append(f"{where}: topic {code} is not in the {sub} checklist.")
        meta = {"phase": PHASE.get(kind, "custom"), "hand": True}
        if isinstance(t.get("meta"), dict) and isinstance(t["meta"].get("n"), int):
            meta["n"] = t["meta"]["n"]
        ev = t.get("event")
        if ev is not None:
            e = events.get(ev)
            if not e:
                errors.append(f"{where}: event {ev} is not in your Key dates.")
            else:
                meta.update(event=ev, event_date=e["date"])
                if t.get("date", "") >= e["date"]:
                    warnings.append(f"{where}: it is on or after {e['title']} ({e['date']}).")
        if kind in ("paper", "paper_review"):
            p = t.get("paper") or {}
            comp, label = p.get("component"), p.get("sitting")
            g = sit.get((sub, comp), {}).get(label)
            if not comp or not label:
                errors.append(f"{where}: a {kind} needs paper.component and paper.sitting.")
            elif not g:
                errors.append(f"{where}: no unused {comp} from {label} for {sub} in the library.")
            else:
                meta.update(component=comp, sitting=label, resources=g["resources"][:6], markschemes=g["markschemes"][:6], legacy=g["legacy"])
                if kind == "paper_review":
                    meta["part"] = 0
                else:
                    used_papers[(sub, comp, label)] = used_papers.get((sub, comp, label), 0) + 1
        rows.append({"date": d.isoformat(), "subject": sub, "kind": kind, "title": title[:200], "detail": str(t.get("detail") or "")[:600],
                     "topic_code": (str(code)[:40] if code else None), "minutes": mins, "meta": meta})
    for (sub, comp, label), k in used_papers.items():
        if k > 1:
            warnings.append(f"{sub} {comp} {label} is planned {k} times.")

    # Days fuller than the time available (after this file's own day changes).
    if rows and not errors:
        first, last = min(r["date"] for r in rows), max(r["date"] for r in rows)
        cap = planner.capacity_map(con, username, profile, planner.parse_date(first), planner.parse_date(last))
        cap = {d.isoformat(): m for d, m in cap.items()}
        cap.update({k: v["minutes"] for k, v in days.items()})
        kept = db.rows(con, "SELECT date, SUM(minutes) m FROM tasks WHERE username=? AND status='todo' AND origin='manual' GROUP BY date", (username,))
        load = {r["date"]: r["m"] for r in kept}
        for r in rows:
            load[r["date"]] = load.get(r["date"], 0) + r["minutes"]
        for ds in sorted(load):
            c = cap.get(ds)
            if c is not None and load[ds] > c + 10:
                warnings.append(f"{ds}: {load[ds]} minutes planned but only {c} available.")
    mins = sum(r["minutes"] for r in rows)
    summary = {"tasks": len(rows), "minutes": mins, "first": min((r["date"] for r in rows), default=None), "last": max((r["date"] for r in rows), default=None),
               "papers": sum(used_papers.values()), "days_changed": len(days)}
    return {"errors": errors, "warnings": warnings, "rows": rows, "days": days, "settings": settings, "summary": summary}


def load(con: sqlite3.Connection, username: str, plan: dict, today: date | None = None) -> dict:
    """Validate and load a plan file in the caller's transaction. Raises PlanError if anything is wrong."""
    today = today or planner.today_local()
    res = check(con, username, plan, today)
    if res["errors"]:
        raise PlanError(res["errors"])
    removed = con.execute("DELETE FROM tasks WHERE username=? AND status='todo' AND origin<>'manual'", (username,)).rowcount
    for ds, v in res["days"].items():
        con.execute("INSERT INTO day_overrides(username, date, minutes, note) VALUES(?,?,?,?) ON CONFLICT(username, date) DO UPDATE SET minutes=excluded.minutes, note=excluded.note",
                    (username, ds, v["minutes"], v["note"]))
    now = clock.now().isoformat(timespec="seconds")
    con.executemany("INSERT INTO tasks(username,subject,kind,title,detail,topic_code,date,minutes,status,pinned,origin,meta,sort,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    [(username, r["subject"], r["kind"], r["title"], r["detail"], r["topic_code"], r["date"], r["minutes"], "todo", 0, "custom", json.dumps(r["meta"]), i, now)
                     for i, r in enumerate(res["rows"])])
    settings = json.loads(con.execute("SELECT settings FROM users WHERE username=?", (username,)).fetchone()[0] or "{}")
    settings["plan_mode"] = "custom"
    if "content_deadline" in res["settings"]:
        settings["content_deadline"] = res["settings"]["content_deadline"] or None
    con.execute("UPDATE users SET settings=? WHERE username=?", (json.dumps(settings), username))
    info = {"mode": "custom", "title": str(plan.get("title") or "Hand-made plan")[:120], "note": str(plan.get("note") or "")[:600], "loaded_at": now,
            "generated_at": now, "start": today.isoformat(), "subjects": {}, "tasks": len(res["rows"]), "dropped": 0}
    db.set_meta(con, f"plan:{username}", info)
    return {**res["summary"], "removed": removed, "warnings": res["warnings"]}


def set_mode(con: sqlite3.Connection, username: str, mode: str) -> None:
    settings = json.loads(con.execute("SELECT settings FROM users WHERE username=?", (username,)).fetchone()[0] or "{}")
    settings["plan_mode"] = mode
    con.execute("UPDATE users SET settings=? WHERE username=?", (json.dumps(settings), username))


def catch_up(con: sqlite3.Connection, username: str, today: date | None = None) -> dict:
    """Hand-made plan mode's re-plan: keep every session where it is and move only missed ones (in their order) to the next day
    with room, never past the test or deadline they prepare for or the subject's exams."""
    today = today or planner.today_local()
    profile = planner.load_profile(con, username)
    ends = {s["subject"]: planner.subject_end(profile, s) for s in profile["subjects"]}
    horizon = max([today, *ends.values()])
    cap = planner.capacity_map(con, username, profile, today, horizon)
    used = {d: 0 for d in cap}
    for r in db.rows(con, "SELECT date, SUM(minutes) m FROM tasks WHERE username=? AND status='todo' AND date>=? GROUP BY date", (username, today.isoformat())):
        d = planner.parse_date(r["date"])
        if d in used:
            used[d] = r["m"]
    overdue = db.rows(con, "SELECT * FROM tasks WHERE username=? AND status='todo' AND date<? AND origin<>'manual' ORDER BY date, sort, id", (username, today.isoformat()))
    moved, stuck = 0, []
    for t in overdue:
        meta = json.loads(t["meta"] or "{}")
        limit = horizon
        if t["subject"] in ends:
            limit = min(limit, ends[t["subject"]])
        if meta.get("event_date"):
            limit = min(limit, (planner.parse_date(meta["event_date"]) or horizon) - timedelta(days=1))
        spot = next((d for d in sorted(used) if d <= limit and cap[d] > 0 and used[d] + t["minutes"] <= cap[d] + 10), None)
        if spot is None:
            stuck.append(t["id"])
            continue
        used[spot] += t["minutes"]
        con.execute("UPDATE tasks SET date=?, pinned=0 WHERE id=?", (spot.isoformat(), t["id"]))
        moved += 1
    info = db.get_meta(con, f"plan:{username}", {}) or {}
    todo = con.execute("SELECT COUNT(*) FROM tasks WHERE username=? AND status='todo'", (username,)).fetchone()[0]
    info.update(mode="custom", generated_at=clock.now().isoformat(timespec="seconds"), start=today.isoformat(), tasks=todo, dropped=len(stuck), moved=moved, unplaced=len(stuck))
    info.setdefault("subjects", {})
    db.set_meta(con, f"plan:{username}", info)
    return info


def main(argv: list[str]) -> int:
    """Operator use inside the container:  python -m app.planfile brief|export|check|load USER [FILE]"""
    import sys
    if len(argv) < 2 or argv[0] not in ("brief", "export", "check", "load"):
        print(main.__doc__)
        return 2
    cmd, user = argv[0], argv[1]
    with db.tx() as con:
        if not con.execute("SELECT 1 FROM users WHERE username=?", (user,)).fetchone():
            print(f"No user {user!r}")
            return 1
        clock.use_last_known(con, user)
        if cmd == "brief":
            json.dump(brief(con, user), sys.stdout, ensure_ascii=False, indent=1)
            return 0
        if cmd == "export":
            json.dump(export(con, user), sys.stdout, ensure_ascii=False, indent=1)
            return 0
        plan = json.load(open(argv[2]) if len(argv) > 2 else sys.stdin)
        if cmd == "check":
            res = check(con, user, plan)
            print(json.dumps({k: res[k] for k in ("errors", "warnings", "summary")}, indent=1, ensure_ascii=False))
            return 1 if res["errors"] else 0
        try:
            print(json.dumps(load(con, user, plan), indent=1, ensure_ascii=False))
        except PlanError as e:
            print(json.dumps({"errors": e.errors}, indent=1, ensure_ascii=False))
            raise SystemExit(1)
    return 0


if __name__ == "__main__":
    import sys
    raise SystemExit(main(sys.argv[1:]))

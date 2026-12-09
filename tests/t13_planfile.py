"""Hand-made plans: planning brief, plan file check and load, export round trip, catch-up instead of rebuild, back to automatic.
Run against the dev copy (deploy/dev-up.sh devtest)."""
from datetime import date, timedelta
from client import get, post, call, reset

ok = fail = 0


def check(label, cond, extra=""):
    global ok, fail
    if cond:
        ok += 1
        print("  ok  ", label)
    else:
        fail += 1
        print("  FAIL", label, extra)


reset()
today = date.today()
D = lambda n: (today + timedelta(days=n)).isoformat()
subs = [{"subject": "physics", "level": "HL", "current_grade": 6, "target_grade": 7},
        {"subject": "business_management", "level": "SL", "current_grade": 6, "target_grade": 7}]
s, r = post("/api/setup", {"display_name": "Plan File Tester", "session_month": "May", "session_year": today.year + 1, "weekly_minutes": [120] * 5 + [300, 300], "subjects": subs})
check("setup builds an automatic plan", s == 200 and r["plan"]["tasks"] > 0, r)
s, ev = post("/api/events", {"date": D(10), "kind": "test", "title": "Units A and B", "subject": "physics"})
s, man = post("/api/tasks", {"date": D(3), "title": "My own task", "minutes": 30})
check("manual task added", s == 200, man)

# brief
s, h, raw = call("GET", "/api/plan/brief", raw=True)
import json
b = json.loads(raw)
check("brief downloads as a file", s == 200 and "attachment" in h.get("content-disposition", h.get("Content-Disposition", "")), h)
check("brief lists days with minutes", b["days"][0]["date"] == today.isoformat() and all("minutes" in d for d in b["days"][:5]))
phys = next(x for x in b["subjects"] if x["subject"] == "physics")
check("brief lists topics and components", phys["topics"] and phys["components"] and "coverage" in phys["topics"][0])
p1 = phys["papers"].get("Paper 1") or []
check("brief lists unused papers by sitting", p1 and "sitting" in p1[0], list(phys["papers"]))
check("brief lists key dates with ids", any(e["id"] == ev["event"]["id"] for e in b["events"]))
check("brief explains the plan file", "ibgod-plan" in b["plan_file"]["help"])

sitting = next(p["sitting"] for p in p1 if p["markscheme"])
plan = {"format": "ibgod-plan", "version": 1, "title": "Test plan", "note": "made in t13",
        "days": {D(2): {"minutes": 400, "note": "Free day"}},
        "tasks": [
            {"date": D(1), "subject": "physics", "kind": "learn", "title": "Learn: thermodynamics", "minutes": 60, "topic_code": "B.4", "detail": "First law."},
            {"date": D(1), "subject": "physics", "kind": "prep", "title": "Prepare for test: A and B", "minutes": 45, "event": ev["event"]["id"]},
            {"date": D(2), "subject": "physics", "kind": "paper", "title": "Timed paper: P1", "minutes": 120, "paper": {"component": "Paper 1", "sitting": sitting}},
            {"date": D(2), "subject": "physics", "kind": "paper_review", "title": "Mark: P1", "minutes": 60, "paper": {"component": "Paper 1", "sitting": sitting}},
            {"date": D(4), "subject": None, "kind": "coursework", "title": "EE polish", "minutes": 60},
            {"date": D(5), "subject": "business_management", "kind": "review", "title": "Review: marketing", "minutes": 20, "topic_code": "4.1", "meta": {"n": 2}},
        ]}

# check (dry run)
s, dr = post("/api/plan/import?dry_run=true", plan)
check("dry run passes a good file", s == 200 and dr["ok"] and dr["summary"]["tasks"] == 6 and dr["summary"]["papers"] == 1, dr)
check("dry run says how much it replaces", dr["summary"]["replaces"] > 0, dr["summary"])
s, chk = get("/api/plan?days=14")
check("dry run changes nothing", any(t["origin"] == "auto" for t in chk["tasks"]))

bad = json.loads(json.dumps(plan))
bad["tasks"] += [{"date": D(-1), "subject": "physics", "kind": "learn", "title": "past", "minutes": 30},
                 {"date": D(3), "subject": "chemistry", "kind": "learn", "title": "not my subject", "minutes": 30},
                 {"date": D(3), "subject": "physics", "kind": "nap", "title": "bad kind", "minutes": 30},
                 {"date": D(3), "subject": "physics", "kind": "paper", "title": "no such paper", "minutes": 120, "paper": {"component": "Paper 1", "sitting": "May 1999 TZ9"}},
                 {"date": D(3), "subject": "physics", "kind": "learn", "title": "too long", "minutes": 900},
                 {"date": D(3), "subject": "physics", "kind": "prep", "title": "unknown event", "minutes": 30, "event": 999999},
                 {"date": D(20), "subject": "physics", "kind": "prep", "title": "after its test", "minutes": 30, "event": ev["event"]["id"]}]
s, dr = post("/api/plan/import?dry_run=true", bad)
check("dry run reports every problem", s == 200 and not dr["ok"] and dr["error_count"] == 6, dr.get("errors"))
check("prep after its test is a warning", any("on or after" in w for w in dr["warnings"]), dr.get("warnings"))
s, r = post("/api/plan/import", bad)
check("a bad file is refused with a readable message", s == 422 and isinstance(r["detail"], str) and "problems" in r["detail"], r)
s, r = post("/api/plan/import", {"format": "something", "tasks": []})
check("a non-plan file is refused", s == 422, r)
s, r = call("POST", "/api/plan/import", None, headers={"Content-Type": "application/json"})
check("an empty body is refused", s == 422, r)

over = json.loads(json.dumps(plan))
over["tasks"].append({"date": D(1), "subject": "physics", "kind": "practice", "title": "too much", "minutes": 600})
s, dr = post("/api/plan/import?dry_run=true", over)
check("an over-full day is a warning, not an error", dr["ok"] and any(D(1) in w for w in dr["warnings"]), dr)

# load
s, ld = post("/api/plan/import", plan)
check("load", s == 200 and ld["ok"] and ld["summary"]["tasks"] == 6, ld)
check("load switches to the hand-made mode", ld["me"]["settings"]["plan_mode"] == "custom")
s, pl = get(f"/api/plan?start={today.isoformat()}&days=14")
todo = [t for t in pl["tasks"] if t["status"] == "todo"]
check("only the plan's tasks and the manual one remain", len(todo) == 7 and {t["origin"] for t in todo} == {"custom", "manual"}, [(t["origin"], t["title"]) for t in todo])
check("summary carries the title", pl["summary"].get("mode") == "custom" and pl["summary"].get("title") == "Test plan", pl["summary"])
check("day study time set from the file", next(d for d in pl["days"] if d["date"] == D(2))["capacity"] == 400)
pt = next(t for t in todo if t["kind"] == "paper")
check("paper task links to the library papers and markscheme", pt["resources"] and pt["markschemes"], pt)
prep = next(t for t in todo if t["kind"] == "prep")
check("no missing-prep issue for the linked test", not any(i["title"].startswith("Nothing planned for: Units A") for i in pl["issues"]))

# re-plan = catch up; nothing missed yet
s, rp = post("/api/plan/replan", {"keep_pinned": True})
check("re-plan in hand-made mode does not rebuild", s == 200 and rp["summary"]["mode"] == "custom" and rp["summary"]["moved"] == 0, rp.get("summary"))
s, pl2 = get(f"/api/plan?start={today.isoformat()}&days=14")
check("plan unchanged after re-plan", sorted((t["date"], t["title"]) for t in pl2["tasks"]) == sorted((t["date"], t["title"]) for t in pl["tasks"]))
# other actions that used to rebuild the plan leave it alone too
s, r = call("PUT", "/api/settings", {"weekly_minutes": [150] * 5 + [300, 300]})
s, r = post("/api/plan/replan", {"keep_pinned": False})
s, pl3 = get(f"/api/plan?start={today.isoformat()}&days=14")
check("still hand-made after settings change and re-plan", all(t["origin"] in ("custom", "manual") for t in pl3["tasks"]))

# missed sessions move forward (simulate: move a task into the past)
learn = next(t for t in pl3["tasks"] if t["kind"] == "learn")
s, r = call("PATCH", f"/api/tasks/{learn['id']}", {"date": D(-2)})
check("moved a task into the past", s == 200, r)
s, rp = post("/api/plan/replan", {"keep_pinned": True})
check("catch-up moves the missed session", rp["summary"]["moved"] == 1, rp["summary"])
s, pl4 = get(f"/api/plan?start={today.isoformat()}&days=14")
moved = next(t for t in pl4["tasks"] if t["id"] == learn["id"])
check("to today or later", moved["date"] >= today.isoformat(), moved["date"])
s, r = call("PATCH", f"/api/tasks/{prep['id']}", {"date": D(-1)})
s, rp = post("/api/plan/replan", {"keep_pinned": True})
s, pl5 = get(f"/api/plan?start={today.isoformat()}&days=14")
mp = next(t for t in pl5["tasks"] if t["id"] == prep["id"])
check("missed prep lands before its test", today.isoformat() <= mp["date"] < D(10), mp["date"])

# export round trip
s, h, raw = call("GET", "/api/plan/export", raw=True)
ex = json.loads(raw)
check("export is a plan file", s == 200 and ex["format"] == "ibgod-plan" and ex["title"] == "Test plan" and len(ex["tasks"]) == 7)
check("export keeps paper and event links", any(t.get("paper") for t in ex["tasks"]) and any(t.get("event") for t in ex["tasks"]))
check("export marks the hand-added task", sum(1 for t in ex["tasks"] if t.get("added_by_hand")) == 1)
ex["tasks"] = [t for t in ex["tasks"] if not t.get("added_by_hand")]
s, dr = post("/api/plan/import?dry_run=true", ex)
check("an export loads back", dr["ok"], dr.get("errors"))

# back to automatic
s, r = post("/api/plan/mode", {"mode": "auto"})
check("switch to automatic rebuilds", s == 200 and r["me"]["settings"]["plan_mode"] == "auto" and r["summary"]["tasks"] > 6, r.get("summary"))
s, pl6 = get(f"/api/plan?start={today.isoformat()}&days=14")
check("automatic plan replaced the hand-made one", not any(t["origin"] == "custom" for t in pl6["tasks"]) and any(t["origin"] == "manual" for t in pl6["tasks"]))
s, r = post("/api/plan/mode", {"mode": "weird"})
check("unknown mode refused", s == 422)

print(f"\n{ok} passed, {fail} failed")
raise SystemExit(1 if fail else 0)

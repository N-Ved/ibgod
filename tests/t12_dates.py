"""Key dates: tests and deadlines get preparation before them, exam papers end a subject's revision, edits and deletes clean up.
Run against the dev copy (deploy/dev-up.sh devtest)."""
import json, sys
from datetime import date, timedelta
from client import get, post, call, reset, q

ok = fail = 0


def check(label, cond, extra=""):
    global ok, fail
    if cond:
        ok += 1
        print("  ok  ", label)
    else:
        fail += 1
        print("  FAIL", label, extra)


def tasks_between(a, b):
    out = []
    d = a
    while d <= b:
        s, r = get(f"/api/plan?start={d.isoformat()}&days=60")
        out += r["tasks"]
        d += timedelta(days=60)
    return out


reset()
today = date.today()
week = [120, 240, 180, 180, 120, 300, 300]
subs = [{"subject": "physics", "level": "HL", "current_grade": 6, "target_grade": 7},
        {"subject": "math_aa", "level": "HL", "current_grade": 5, "target_grade": 7},
        {"subject": "business_management", "level": "SL", "current_grade": 6, "target_grade": 7}]
s, r = post("/api/setup", {"display_name": "Dates Tester", "session_month": "May", "session_year": today.year + 1, "weekly_minutes": week, "subjects": subs})
check("setup", s == 200, r)

t1 = today + timedelta(days=12)
dl = today + timedelta(days=20)
ex_math = date(today.year + 1, 5, 13)
s, a = post("/api/events", {"date": t1.isoformat(), "kind": "test", "title": "Units A and B", "subject": "physics"})
check("add test", s == 200 and a["event"]["prep_minutes"] == 90, a)
s, b = post("/api/events", {"date": dl.isoformat(), "kind": "deadline", "title": "EE final draft", "prep_minutes": 240})
check("add core deadline (no subject)", s == 200 and b["event"]["subject"] is None, b)
s, c = post("/api/events", {"date": ex_math.isoformat(), "kind": "exam", "title": "Paper 1", "subject": "math_aa"})
check("add exam paper", s == 200 and c["replan_suggested"], c)
s, bad = post("/api/events", {"date": t1.isoformat(), "kind": "test", "title": "x", "subject": "chemistry"})
check("subject you do not take is refused", s == 404, bad)
s, bad = post("/api/events", {"date": "2027-02-30", "kind": "test", "title": "x"})
check("invalid date refused", s == 422, bad)
s, bad = post("/api/events", {"date": t1.isoformat(), "kind": "party", "title": "x"})
check("unknown kind refused", s == 422)

s, iss = get(f"/api/plan?start={today.isoformat()}&days=7")
check("missing preparation is flagged before re-plan", any(i["title"].startswith("Nothing planned for") for i in iss["issues"]), [i["title"] for i in iss["issues"]][:5])

s, rp = post("/api/plan/replan", {"keep_pinned": True})
check("re-plan", s == 200, rp)
ts = tasks_between(today, date(today.year + 1, 6, 1))
prep = [t for t in ts if t["kind"] == "prep"]
check("test prep scheduled", len(prep) == 2 and sum(t["minutes"] for t in prep) == 90, [(t["date"], t["minutes"]) for t in prep])
check("test prep before the test and within 12 days", all(today.isoformat() <= t["date"] < t1.isoformat() for t in prep), [t["date"] for t in prep])
cw = [t for t in ts if t["kind"] == "coursework" and "EE final draft" in t["title"]]
check("deadline blocks scheduled", len(cw) == 4 and sum(t["minutes"] for t in cw) == 240, [(t["date"], t["minutes"]) for t in cw])
check("deadline blocks before the date", all(t["date"] < dl.isoformat() for t in cw), [t["date"] for t in cw])
check("deadline blocks numbered in date order", [t["title"][-4:-1] for t in sorted(cw, key=lambda t: t["date"])] == ["1/4", "2/4", "3/4", "4/4"], [t["title"] for t in cw])
math = [t for t in ts if t["subject"] == "math_aa"]
check("maths revision runs to the day before its first paper", max(t["date"] for t in math) == (ex_math - timedelta(days=1)).isoformat(), max(t["date"] for t in math))
phys = [t for t in ts if t["subject"] == "physics"]
check("physics still ends before session start", max(t["date"] for t in phys) < ex_math.isoformat())
s, pl = get(f"/api/plan?start={t1.isoformat()}&days=1")
check("plan returns the date for its day", [e["title"] for e in pl["events"]] == ["Units A and B"], pl.get("events"))
check("exam dates show the paper for maths", pl["exam_dates"]["math_aa"] == ex_math.isoformat(), pl["exam_dates"])
s, dash = get("/api/dashboard")
check("dashboard lists dates in the next 3 weeks", {e["title"] for e in dash["events"]} == {"Units A and B", "EE final draft"}, dash["events"])
check("no prep issue after re-plan", not any(i["title"].startswith("Nothing planned for") for i in dash["issues"]), [i["title"] for i in dash["issues"]])

# Mark one prep session done, then move the test: done work stays, planned prep is dropped until a re-plan.
first = sorted(prep, key=lambda t: t["date"])[0]
s, _ = call("PATCH", f"/api/tasks/{first['id']}", {"status": "done"})
t2 = t1 + timedelta(days=3)
s, pa = call("PATCH", f"/api/events/{a['event']['id']}", {"date": t2.isoformat()})
check("move test", s == 200 and pa["replan_suggested"], pa)
ts = tasks_between(today, date(today.year + 1, 6, 1))
prep = [t for t in ts if t["kind"] == "prep"]
check("planned prep removed, done prep kept", [t["status"] for t in prep] == ["done"], [(t["status"], t["date"]) for t in prep])
post("/api/plan/replan", {"keep_pinned": True})
ts = tasks_between(today, date(today.year + 1, 6, 1))
prep = [t for t in ts if t["kind"] == "prep"]
check("re-plan adds only the missing session", len(prep) == 2 and sum(t["status"] == "todo" for t in prep) == 1, [(t["status"], t["date"], t["title"]) for t in prep])

# A prep session dragged past its date is flagged.
todo = [t for t in prep if t["status"] == "todo"][0]
s, mv = call("PATCH", f"/api/tasks/{todo['id']}", {"date": (t2 + timedelta(days=1)).isoformat()})
check("prep after the date is flagged", any(i["title"].startswith("Too late:") for i in mv["created"]), [i["title"] for i in mv["created"]])

s, pa = call("PATCH", f"/api/events/{b['event']['id']}", {"title": "EE final draft v2", "note": "Supervisor wants a printed copy"})
check("edit title/note keeps the plan", s == 200 and not pa["replan_suggested"] and pa["event"]["note"].startswith("Supervisor"), pa)
s, pa = call("PATCH", f"/api/events/{b['event']['id']}", {"subject": "physics"})
check("set a subject", s == 200 and pa["event"]["subject"] == "physics")
s, pa = call("PATCH", f"/api/events/{b['event']['id']}", {"clear_subject": True})
check("clear a subject", s == 200 and pa["event"]["subject"] is None)

s, dl_ = call("DELETE", f"/api/events/{b['event']['id']}")
check("delete deadline", s == 200)
ts = tasks_between(today, date(today.year + 1, 6, 1))
check("its planned blocks are gone", not [t for t in ts if t["kind"] == "coursework" and "EE final draft" in t["title"]])
s, _ = call("DELETE", f"/api/events/{c['event']['id']}")
post("/api/plan/replan", {"keep_pinned": True})
ts = tasks_between(today, date(today.year + 1, 6, 1))
math = [t for t in ts if t["subject"] == "math_aa"]
check("without the exam paper maths ends before the session start again", max(t["date"] for t in math) < ex_math.isoformat())
s, ev = get("/api/events")
check("list", s == 200 and [e["title"] for e in ev["events"]] == ["Units A and B"], ev)
s, ex = get("/api/export")
check("export includes dates", s == 200 and len(ex["events"]) == 1)
s, other = call("DELETE", "/api/events/999999")
check("unknown id is 404", s == 404)
# "Finish new content by": all learning and topic practice before it, papers after it.
s, me = call("PUT", "/api/settings", {"content_deadline": (today + timedelta(days=30)).isoformat()})
check("set content deadline", s == 200 and me["replan_suggested"] and me["me"]["settings"]["content_deadline"] == (today + timedelta(days=30)).isoformat(), me)
cd = (today + timedelta(days=30)).isoformat()
check("content after the deadline is flagged before re-plan", any("new-content session" in i["title"] for i in me["issues"]["issues"]), [i["title"] for i in me["issues"]["issues"]][:6])
s, rp = post("/api/plan/replan", {"keep_pinned": True})
ts = tasks_between(today, date(today.year + 1, 6, 1))
content = [t for t in ts if t["kind"] in ("learn", "practice") and t["status"] == "todo"]
check("there is new content to learn", len(content) > 20, len(content))
check("all new content is on or before the deadline", all(t["date"] <= cd for t in content), sorted(t["date"] for t in content)[-3:])
papers = [t for t in ts if t["kind"] == "paper"]
check("timed papers start after the deadline", papers and min(t["date"] for t in papers) > cd, min((t["date"] for t in papers), default=None))
check("revision continues after the deadline", sum(1 for t in ts if t["kind"] == "review" and t["date"] > cd) > 10)
s, pl = get(f"/api/plan?start={today.isoformat()}&days=7")
cdrop = rp["summary"].get("content_dropped", 0)
check("content that does not fit is reported, never silently lost",
      (cdrop == 0) or any(i["title"].startswith("The syllabus does not fit") and str(cdrop) in i["detail"] for i in pl["issues"]), (cdrop, [i["title"] for i in pl["issues"]]))
check("no content-after-deadline issue after re-plan", not any("new-content session" in i["title"] for i in pl["issues"]), [i["title"] for i in pl["issues"]])
# More time before the deadline: everything fits.
for k in range(30):
    call("PUT", f"/api/days/{(today + timedelta(days=k)).isoformat()}", {"minutes": 600})
s, rp = post("/api/plan/replan", {"keep_pinned": True})
check("with enough time nothing is dropped", rp["summary"].get("content_dropped", 0) == 0, rp["summary"].get("content_dropped"))
s, me = call("PUT", "/api/settings", {"clear_content_deadline": True})
check("clear content deadline", s == 200 and me["me"]["settings"].get("content_deadline") is None)
s, bad = call("PUT", "/api/settings", {"content_deadline": "2027-13-01"})
check("invalid content deadline refused", s == 422)
reset()
print(f"\n{ok} passed, {fail} failed")
sys.exit(1 if fail else 0)

"""Re-planning part-way through the course must not leave the coming weeks empty.

Finished topics used to keep their place in the syllabus order, so after a month of work a re-plan started the next topic weeks later and
crowded the rest into the end. Run against the dev copy (deploy/dev-up.sh devtest)."""
import sys
from datetime import date, timedelta
sys.path.insert(0, "tests")
from client import *
from t02_plan import SUBS, WEEK

ok = True
def expect(c, label, extra=""):
    global ok; print(("  PASS " if c else "  FAIL ") + label + (f"  [{extra}]" if extra and not c else "")); ok = ok and bool(c)

me = reset(); today = date.fromisoformat(me[1]["today"])
s, r = post("/api/setup", {"display_name": "Dev Tester", "session_month": "May", "session_year": today.year + (2 if today.month > 1 else 1), "weekly_minutes": WEEK, "subjects": SUBS}); assert s == 200, r


def next_two_weeks():
    p = get(f"/api/plan?start={today.isoformat()}&days=14")[1]
    return [sum(t["minutes"] for t in p["tasks"] if t["date"] == d["date"] and t["status"] == "todo") for d in p["days"]]


fresh = next_two_weeks()
# Finish everything planned for the first six weeks, as if the student had worked ahead, then re-plan.
for t in get(f"/api/plan?start={today.isoformat()}&days=42")[1]["tasks"]:
    if t["status"] == "todo":
        s, r = call("PATCH", f"/api/tasks/{t['id']}", {"status": "done"}); assert s == 200, r
s, r = post("/api/plan/replan"); assert s == 200, r
after = next_two_weeks()
print("   minutes a day, fresh plan:", fresh); print("   minutes a day, re-planned:", after)
# About a third of the course is done and the rest is spread to the exams, so these weeks are lighter than in a fresh plan, but never near empty.
expect(sum(after) >= 0.4 * sum(fresh), "the next two weeks keep a steady workload", f"{sum(after)} of {sum(fresh)} min")
expect(sum(after[:7]) >= 0.4 * sum(fresh[:7]), "study starts again in the first week", f"{sum(after[:7])} of {sum(fresh[:7])} min")
expect(r["summary"]["dropped"] == 0, "no session is dropped", r["summary"]["dropped"])
reset(); print("ALL OK" if ok else "SOME CHECKS FAILED"); sys.exit(0 if ok else 1)

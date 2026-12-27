"""The student's device decides what "today" is, and changing time zone never moves the plan.
Run against the dev copy (deploy/dev-up.sh devtest)."""
import sys
from datetime import datetime, timedelta, timezone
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


def at(zone):
    return {"Cookie": f"ibgod_tz={zone}"}


def day(hours):
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).date()


# Always 26 hours apart, so their dates differ whenever this runs.
EAST, WEST = "Pacific/Kiritimati", "Etc/GMT+12"
server_day = get("/api/ping")[1]["today"]
reset()
check("ping follows the device (east)", get("/api/ping", headers=at(EAST))[1]["today"] == day(14).isoformat())
check("ping follows the device (west)", get("/api/ping", headers=at(WEST))[1]["today"] == day(-12).isoformat())
for bad in ("Not/AZone", "../../etc/passwd", "America", "x" * 300, "%00", ""):
    s, r = get("/api/ping", headers=at(bad))
    check(f"unusable time zone {bad[:20]!r} falls back to the server's clock", s == 200 and r["today"] == server_day, (s, r))
check("one request's time zone does not leak into the next", get("/api/ping")[1]["today"] == server_day)

subs = [{"subject": "physics", "level": "HL", "current_grade": 5, "target_grade": 7}, {"subject": "math_aa", "level": "HL", "current_grade": 5, "target_grade": 7}]
s, r = post("/api/setup", {"display_name": "Zone Tester", "session_month": "May", "session_year": day(0).year + 1, "weekly_minutes": [120] * 7, "subjects": subs}, headers=at(WEST))
check("setup", s == 200, r)
d = day(-12)  # today in the west, already past in the east
s, r = post("/api/tasks", {"date": d.isoformat(), "title": "Zone task", "minutes": 30, "subject": "physics"}, headers=at(WEST))
check("add a session for today", s == 200, r)


def plan(zone):
    r = get(f"/api/plan?start={d.isoformat()}&days=60", headers=at(zone))[1]
    return r["today"], sorted((t["id"], t["date"], t["minutes"], t["status"]) for t in r["tasks"])


west, east = get("/api/dashboard", headers=at(WEST))[1], get("/api/dashboard", headers=at(EAST))[1]
has = lambda tasks: any(t["title"] == "Zone task" for t in tasks)  # noqa: E731
check("due today in the west, not overdue", has(west["today"]) and not has(west["overdue"]))
check("overdue in the east", has(east["overdue"]) and not has(east["today"]))
(tw, pw), (te, pe) = plan(WEST), plan(EAST)
check("plan page uses the device's date", (tw, te) == (day(-12).isoformat(), day(14).isoformat()), (tw, te))
check("the plan itself is the same in both", bool(pw) and pw == pe)

tid = next(t["id"] for t in west["today"] if t["title"] == "Zone task")
call("PATCH", f"/api/tasks/{tid}", {"status": "done"}, headers=at(WEST))
check("finishing a session counts for the device's day", get("/api/dashboard", headers=at(WEST))[1]["stats"]["streak"] == 1)

reset()
print(f"\n{ok} ok, {fail} failed")
sys.exit(1 if fail else 0)

"""Input that must not slow down or stop the app for everybody: far-away dates, files that unpack to gigabytes, slow-to-parse pages.

Run against the dev copy (deploy/dev-up.sh devtest)."""
import io, sys, time, zipfile, urllib.error, urllib.parse, urllib.request
sys.path.insert(0, "tests")
from client import *
from t02_plan import SUBS, WEEK

ok = True
def expect(c, label, extra=""):
    global ok; print(("  PASS " if c else "  FAIL ") + label + (f"  [{extra}]" if extra and not c else "")); ok = ok and bool(c)

FAR = "9999-12-31"
reset()
body = {"display_name": "Dev Tester", "session_month": "May", "session_year": 2027, "weekly_minutes": WEEK, "subjects": SUBS}
s, r = post("/api/setup", {**body, "exam_start": FAR}); expect(s == 422, "setup: far exam start refused", s)
s, r = post("/api/setup", body); assert s == 200, r
s, r = post("/api/tasks", {"date": FAR, "title": "x", "minutes": 30}); expect(s == 422, "task: far date refused", s)
s, r = post("/api/events", {"date": FAR, "title": "x", "kind": "exam", "subject": "physics"}); expect(s == 422, "key date: far date refused", s)
s, r = call("PATCH", "/api/settings", {"exam_start": FAR}); expect(s in (405, 422), "settings: far exam start refused", s)
s, r = post("/api/tasks", {"date": "2027-03-01", "title": "x", "minutes": 30}); expect(s == 200, "task: normal date accepted", s)
s, r = get("/api/library/overview"); expect(s == 200 and "index" not in r, "library overview does not show indexer totals")

b = io.BytesIO()
with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z: z.writestr("mimetype", b"\0" * 50_000_000)
url = f"/api/subjects/{q('lang_a_ll:English')}/works?" + urllib.parse.urlencode({"title": "Bomb", "kind": "novel", "part": "paper2", "filename": "a.epub"})
req = urllib.request.Request(BASE + url, data=b.getvalue(), method="POST", headers={"X-IBGod": "1", "Content-Type": "application/octet-stream"})
try: code = urllib.request.urlopen(req, timeout=30).status
except urllib.error.HTTPError as e: code = e.code
expect(400 <= code < 500, "upload: file whose type entry unpacks to a huge size is refused", code)
s, r = get("/api/me"); expect(s == 200, "app still answers")

try:
    sys.path.insert(0, "."); from app import indexer
except ImportError as e:
    print("  SKIP text extraction checks:", e)
else:
    for name, page in (("<head ", "<head " * 300_000), ("<", "<" * 1_500_000), ("<title", "<title" * 300_000), ("Path:", "Path: " * 300_000)):
        t = time.time(); indexer.html_to_text(page); expect(time.time() - t < 5, f"text extraction stays fast on repeated {name!r}")
    title, h1, text = indexer.html_to_text("<head><title>A &amp; B</title></head><h1>C</h1><script>no()</script><p>yes</p><style>never closed")
    expect((title, h1, text) == ("A & B", "C", "C yes never closed"), "text extraction keeps the visible text", (title, h1, text))

try:
    import sqlite3, tempfile; from pathlib import Path; from app import config, search
except ImportError as e:
    print("  SKIP paging checks:", e)
else:
    with tempfile.TemporaryDirectory() as d:
        config.LIBRARY_ROOT = Path(d)
        con = sqlite3.connect(":memory:"); con.row_factory = sqlite3.Row
        con.execute("CREATE TABLE f(id INTEGER PRIMARY KEY, path TEXT)"); con.executemany("INSERT INTO f(path) VALUES(?)", [(f"{i:04}",) for i in range(1, 1001)])
        here = [i for i in range(1, 1001) if i != 4 and not 40 <= i <= 700]  # one file and one whole folder were moved since the last scan
        for i in here: (Path(d) / f"{i:04}").touch()
        got = []
        while True:
            page = search._page(con, "SELECT id, path FROM f ORDER BY id", (), 30, len(got)); got += [r["id"] for r in page]
            if len(page) < 30: break  # the Library page stops offering "Show more" here
        expect(got == here, "search pages stay complete when files were moved after the last scan", len(got))
reset()
print("ALL PASS" if ok else "SOME FAILED")

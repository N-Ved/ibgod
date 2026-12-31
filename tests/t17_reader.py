"""Big PDFs open in the book reader; the file itself is still served, whole or in parts, at ?raw=1."""
import sys, urllib.request, urllib.error
sys.path.insert(0, "tests")
from client import *

ok = True
def expect(c, label, extra=""):
    global ok; print(("  PASS " if c else "  FAIL ") + label + (f"  [{extra}]" if extra and not c else "")); ok = ok and bool(c)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a): return None
opener = urllib.request.build_opener(NoRedirect)
def fetch(path, **headers):
    try:
        with opener.open(urllib.request.Request(BASE + path, headers={k.replace("_", "-"): v for k, v in headers.items()}), timeout=60) as r: return r.status, r.headers, r.read(70_000)
    except urllib.error.HTTPError as e: return e.code, e.headers, b""

books = [b for b in get("/api/textbooks?subject=physics&level=HL")[1]["textbooks"] if b["ext"] == "pdf"]
big = next(b for b in books if b["size"] >= 5_000_000); url = f"/api/files/{big['id']}/open"
s, h, _ = fetch(url, Sec_Fetch_Mode="navigate")
expect(s == 302 and h["location"] == f"/read.html?id={big['id']}" and h["cache-control"] == "no-store", "opening a big PDF goes to the reader", (s, h["location"]))
s, h, body = fetch(url + "?raw=1", Sec_Fetch_Mode="navigate"); expect(s == 200 and body[:4] == b"%PDF", "'Full file' still opens the PDF itself", s)
s, h, _ = fetch(url); expect(s == 200 and h["content-type"] == "application/pdf", "a plain request still gets the file", s)
s, h, body = fetch(url + "?raw=1", Range="bytes=1000-1999"); expect(s == 206 and len(body) == 1000 and h["content-range"].startswith("bytes 1000-1999/"), "parts of the file can be fetched", s)
small = next((b for b in books if b["size"] < 5_000_000), None)
if small: s, h, _ = fetch(f"/api/files/{small['id']}/open", Sec_Fetch_Mode="navigate"); expect(s == 200, "a small PDF opens directly", s)
s, h, _ = fetch("/api/files/999999999/open", Sec_Fetch_Mode="navigate"); expect(s == 404, "an unknown file is refused, not sent to the reader", s)
s, h, _ = fetch("/read.html"); expect(s == 200 and "script-src 'self';" in h["content-security-policy"], "the reader page keeps the strict policy")
s, h, _ = fetch("/vendor/pdfjs/pdf.worker.mjs"); expect("wasm-unsafe-eval" in h["content-security-policy"] and h["content-type"].startswith("text/javascript"), "only the PDF worker may run WebAssembly")
print("ALL PASS" if ok else "SOME FAILED")
sys.exit(0 if ok else 1)

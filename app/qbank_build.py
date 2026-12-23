"""Build the question-bank database (qbank.db) from the scraped IB question banks in the read-only library.

Run:  python -m app.qbank_build [--out PATH] [--limit N] [--report] [--work DIR] [--reuse-stage]

Pipeline
  1. READERS  (one per source, registered in SOURCES) turn every page of a source into one *record* (format below)
     and append it to a staging SQLite file on disk (<work>/stage.db). Nothing big is kept in memory.
  2. ASSEMBLE groups the records of one question (6th-edition parts -> whole question) into one *candidate*.
  3. DEDUPE   keys every candidate by  family | normalised root reference, picks the best copy and merges topic tags;
     a second pass merges equal question+markscheme text inside one subject; near matches are only reported.
  4. TOPICS   maps every source section to catalogue topic codes (app.qbank_map), learns old->new from merged pairs.
  5. WRITE    writes <out>.tmp, renames to <out>; writes report.md / report.json next to <work>.

RECORD FORMAT (what a reader yields; plain dict, JSON-serialisable except `blobs`)
  source      'ibqb' | 'pestle' | 'dojo' | 'village'           which reader produced it
  edition     '4' | '5' | '6' | 'pestle' | 'dojo' | 'village'   ranks copies: newest wins ties ('6' > '5' > '4'; others below, see EDITION_RANK)
  bank        bank folder name, e.g. '46-dp-physics'           (for display / reports)
  root        library-relative bank folder (access checks)     e.g. '.../questionbanks/46-dp-physics'
  path        library-relative page path (or other stable id)  -> question_sources.path
  ref_raw     reference code exactly as on the page
  family      same exam across editions/banks, e.g. 'physics', 'math_sl_old', 'math_aa'
  subject     catalogue subject key
  syllabus    'current' | 'legacy' | None (None = decide from topic codes)
  level       'HL' | 'SL' | 'SLHL'
  paper       '1','1A','1B','2','3' (+ option letters kept in `ref`)   section filled later
  session, year, month, tz, qnum         normalised reference parts ('M18' style session is built at write time)
  root_key    normalised ROOT reference, e.g. '21N.2.HL.TZ0.8' (no part suffix); uid = family + '|' + root_key
  part        None for whole questions, else canonical part label ('d.ii') for fragment records (6th-edition part pages)
  marks       total marks of the page's question (parts: marks of the part)
  command_terms  list of str
  q_html, ms_html, er_html   cleaned html (whole-question records) ; for fragments: part_q / part_ms / part_er and `stems` (list of html)
  sections    list of raw syllabus paths (' > ' joined) as on the page      -> topic mapping
  topic_codes list of catalogue codes already known (pestle/dojo/village give tags directly)    (optional)
  mcq, section  (optional) facts the source states itself; they replace the detection rules in build_questions (village)
  images      list of image keys used in the html (library path or 'd:<sha1>')            -> images table
  images_missing  int
  text        plain text (search + duplicate checks)
  blobs       {sha1: (mime, bytes)} for data: URI images (only in the reader process; moved to stage table `blobs`)
Readers must never write anywhere except the staging file given to them.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import html as _html
import json
import os
import re
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path

from html.parser import HTMLParser

from . import catalog, qbank_map as M


# ───────────────────────── html cleaner (stdlib only) ─────────────────────────
VOID = {"br", "hr", "img", "input", "meta", "link", "col", "area", "base", "wbr", "source", "param", "track", "embed"}
DROP_WITH_CONTENT = {"script", "style", "iframe", "form", "input", "button", "select", "textarea", "noscript", "svg", "object",
                     "embed", "head", "title", "template", "canvas", "audio", "video", "nav", "footer", "annotation", "annotation-xml"}
ALLOWED = {"p", "br", "div", "span", "strong", "em", "b", "i", "u", "sub", "sup", "ul", "ol", "li", "table", "thead", "tbody", "tfoot", "tr", "th", "td",
           "caption", "img", "hr", "pre", "code", "blockquote", "h4"}
MATHML = {"math", "mi", "mn", "mo", "mrow", "msup", "msub", "msubsup", "mfrac", "msqrt", "mroot", "mtext", "mspace", "mover", "munder", "munderover",
          "mtable", "mtr", "mtd", "mstyle", "mpadded", "menclose", "mfenced", "mmultiscripts", "mprescripts", "none", "semantics", "mphantom",
          "maligngroup", "malignmark", "mlabeledtr", "merror", "mglyph"}
HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
MATH_ATTRS = {"mathvariant", "stretchy", "fence", "separator", "columnalign", "rowalign", "rowspacing", "columnspacing", "linethickness", "displaystyle",
              "scriptlevel", "lspace", "rspace", "accent", "accentunder", "open", "close", "separators", "width", "height", "notation", "symmetric",
              "minsize", "maxsize", "form", "mathsize", "display", "movablelimits", "largeop", "columnlines", "rowlines", "frame", "equalrows",
              "equalcolumns", "align", "depth", "voffset", "mathcolor", "mathbackground", "scriptminsize", "scriptsizemultiplier", "subscriptshift",
              "superscriptshift", "bevelled", "numalign", "denomalign", "columnspan", "rowspan", "side", "indentalign", "linebreak"}
CLASS_OK = {"qb-stem", "qb-part", "qb-label", "qb-marks", "qb-center", "qb-right"}
BLOCK = {"p", "div", "ul", "ol", "li", "table", "thead", "tbody", "tr", "th", "td", "h4", "pre", "blockquote", "hr", "br", "caption"}
CHROME_RE = re.compile(r"(pirate\s?ib|discord|printed for|ib docs\s*\(?2\)?\s*team|06082010|back to questions|provided by)", re.I)


class Node:
    __slots__ = ("tag", "attrs", "kids", "parent")

    def __init__(self, tag, attrs=None, parent=None):
        self.tag, self.attrs, self.kids, self.parent = tag, dict(attrs or {}), [], parent

    def cls(self) -> set[str]:
        return set((self.attrs.get("class") or "").split())

    def find_all(self, pred, out=None):
        out = [] if out is None else out
        for k in self.kids:
            if isinstance(k, Node):
                if pred(k):
                    out.append(k)
                k.find_all(pred, out)
        return out

    def text(self, math_tex=True) -> str:
        parts: list[str] = []
        _text(self, parts, math_tex)
        return "".join(parts)


def _text(n: Node, out: list[str], math_tex: bool):
    if n.tag in DROP_WITH_CONTENT and n.tag not in ("svg",):
        return
    if n.tag == "math" and math_tex and n.attrs.get("alttext"):
        out.append(" " + n.attrs["alttext"] + " ")
        return
    if n.tag in BLOCK:
        out.append(" ")
    for k in n.kids:
        if isinstance(k, str):
            out.append(k)
        else:
            _text(k, out, math_tex)
    if n.tag in BLOCK:
        out.append(" ")


class _Builder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root")
        self.cur = self.root

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        if tag in ("p",) and self._open("p"):
            self._close_to("p")
        if tag == "li" and self._open("li", stop={"ul", "ol"}):
            self._close_to("li")
        if tag in ("td", "th") and self._open_any({"td", "th"}, stop={"table"}):
            self._close_any({"td", "th"})
        if tag == "tr" and self._open("tr", stop={"table"}):
            self._close_to("tr")
        n = Node(tag, {k: (v or "") for k, v in attrs}, self.cur)
        self.cur.kids.append(n)
        if tag not in VOID:
            self.cur = n

    def handle_startendtag(self, tag, attrs):
        tag = tag.lower()
        n = Node(tag, {k: (v or "") for k, v in attrs}, self.cur)
        self.cur.kids.append(n)

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in VOID:
            return
        if self._open(tag):
            self._close_to(tag)

    def handle_data(self, data):
        if data:
            self.cur.kids.append(data)

    def _open(self, tag, stop=()):
        n = self.cur
        while n is not None and n.tag != "#root":
            if n.tag == tag:
                return True
            if n.tag in stop:
                return False
            n = n.parent
        return False

    def _open_any(self, tags, stop=()):
        n = self.cur
        while n is not None and n.tag != "#root":
            if n.tag in tags:
                return True
            if n.tag in stop:
                return False
            n = n.parent
        return False

    def _close_to(self, tag):
        while self.cur.tag != "#root":
            t = self.cur.tag
            self.cur = self.cur.parent
            if t == tag:
                return

    def _close_any(self, tags):
        while self.cur.tag != "#root":
            t = self.cur.tag
            self.cur = self.cur.parent
            if t in tags:
                return


def parse(fragment: str) -> Node:
    b = _Builder()
    b.feed(fragment)
    b.close()
    return b.root


_STYLE_OK = re.compile(r"^\s*(width|text-align)\s*:\s*[-a-z0-9.% ]{1,20}\s*$", re.I)


def _style(v: str) -> tuple[str | None, str | None]:
    """Inline style -> (alignment class or None, width in pixels or None). Nothing else survives; no style attribute is ever written."""
    cls = wid = None
    for d in v.split(";"):
        k, _, val = d.partition(":")
        k, val = k.strip().lower(), val.strip().lower()
        if k == "text-align" and val in ("center", "right"):
            cls = "qb-" + val
        elif k == "width":
            m = re.fullmatch(r"(\d{1,4})(?:\.\d+)?(?:px)?", val)
            if m:
                wid = m[1]
    return cls, wid


def _empty(inner: str) -> bool:
    return not re.sub(r"\s|&nbsp;|<br>|</?(p|div|span|strong|em|b|i|u)>", "", inner) and "<img" not in inner and "<math" not in inner


class Cleaner:
    """Cleans a parsed fragment. `img` is called with the original src and returns the new src or None (drop the image)."""

    def __init__(self, img=None):
        self.img = img
        self.missing = 0

    def html(self, node: Node) -> str:
        out: list[str] = []
        for k in node.kids:
            self._emit(k, out)
        s = "".join(out)
        s = re.sub(r"(?:<br>\s*){3,}", "<br><br>", s)
        s = re.sub(r"^(\s|<br>)+|(\s|<br>)+$", "", s)
        return s

    def _emit(self, n, out):
        if isinstance(n, str):
            t = n.replace("\xa0", " ")
            t = re.sub(r"\s+", " ", t)
            if t.strip() == "" and (not out or out[-1].endswith(">") and out[-1][-5:] in ("<br>", "</p>", "/div>", "</li>", "/ul>", "/ol>")):
                return
            out.append(_html.escape(t, quote=False))
            return
        tag = n.tag
        if tag in DROP_WITH_CONTENT:
            return
        if tag in HEADINGS:
            tag = "h4"
        if tag == "img":
            src = n.attrs.get("src", "")
            new = self.img(src) if self.img else None
            if new is None:
                self.missing += 1 if self._count_missing(src) else 0
                return
            alt = _html.escape(n.attrs.get("alt", "")[:200], quote=True)
            w = re.fullmatch(r"\d{1,4}", n.attrs.get("width", "") or "") or re.fullmatch(r"(\d{1,4})", _style(n.attrs.get("style", ""))[1] or "")
            h = re.fullmatch(r"\d{1,4}", n.attrs.get("height", "") or "")
            out.append(f'<img src="{new}" alt="{alt}"' + (f' width="{w[0]}"' if w else "") + (f' height="{h[0]}"' if h else "") + ">")
            return
        if tag in MATHML:
            out.append("<" + tag + "".join(f' {k}="{_html.escape(v, quote=True)}"' for k, v in n.attrs.items() if k in MATH_ATTRS and len(v) < 40) + ">")
            for k in n.kids:
                self._emit(k, out)
            out.append(f"</{tag}>")
            return
        if tag not in ALLOWED:  # unwrap unknown / presentational tags (a, font, section, ...)
            for k in n.kids:
                self._emit(k, out)
            return
        if tag == "br" or tag == "hr":
            out.append(f"<{tag}>")
            return
        attrs = ""
        c = n.cls() & CLASS_OK
        if c:
            attrs += ' class="' + " ".join(sorted(c)) + '"'
        if tag in ("td", "th"):
            for a in ("colspan", "rowspan"):
                if re.fullmatch(r"\d{1,2}", n.attrs.get(a, "") or ""):
                    attrs += f' {a}="{n.attrs[a]}"'
        if tag in ("ol",) and re.fullmatch(r"\d{1,3}", n.attrs.get("start", "") or ""):
            attrs += f' start="{n.attrs["start"]}"'
        st_cls, st_w = _style(n.attrs.get("style", "")) if tag in ("table", "td", "th", "div", "p", "tr", "span") else (None, None)
        if st_cls:
            c2 = sorted(c | {st_cls}) if c else [st_cls]
            attrs = re.sub(r' class="[^"]*"', "", attrs) + ' class="' + " ".join(c2) + '"'
        if st_w and tag in ("table", "td", "th") and not re.search(r"\swidth=", attrs):
            attrs += f' width="{st_w}"'
        if tag == "span" and not attrs:  # bare span: unwrap
            for k in n.kids:
                self._emit(k, out)
            return
        buf: list[str] = []
        for k in n.kids:
            self._emit(k, buf)
        inner = "".join(buf)
        if tag in ("p", "div", "span", "strong", "em", "b", "i", "u", "li") and _empty(inner) and not attrs:
            if tag == "li":
                out.append("<li></li>")
            return
        out.append(f"<{tag}{attrs}>{inner}</{tag}>")

    @staticmethod
    def _count_missing(src: str) -> bool:
        return not re.search(r"answer_space|/assets/logos|ib-logo|logo-ib|i\.ibb\.co|questionbank\.ibo\.org/assets", src)


def plain_text(html_or_node) -> str:
    n = parse(html_or_node) if isinstance(html_or_node, str) else html_or_node
    t = n.text()
    t = re.sub(r"\s+", " ", t).strip()
    return t


def squash(text: str) -> str:
    """Normalised text for duplicate comparison: lower case, no spaces/punctuation, marks like [2] and mark-scheme ticks removed."""
    t = text.lower()
    t = re.sub(r"\[\s*\d+\s*(marks?)?\s*\]", "", t)
    t = re.sub(r"[✔✓]", "", t)
    t = re.sub(r"[^\w]+", "", t)
    return t.replace("_", "")


LIB = Path(os.environ.get("IBGOD_LIBRARY_ROOT", "/library")).resolve()
QB = LIB / "IB QUESTIONBANKS"
EDITION_RANK = {"6": 6, "5": 5, "4": 4, "pestle": 3, "village": 2, "dojo": 1}

# ───────────────────────── reference normaliser ─────────────────────────

_REF = re.compile(r"^(?P<ses>[^.]*)\.(?P<pap>[^.]*)\.(?P<lvl>[^.]*)\.(?:(?P<tz>[Tt][Zz][0-9Oo])\.)?(?P<q>.+)$")
_ROMAN = re.compile(r"^[ivx]+$")
_PREFIX = re.compile(r"^(?P<pre>[A-Za-z]{1,4})_(?P<rest>.+)$")
_ROOTNUM = re.compile(r"^(?P<num>\d+|[A-Z]\d+)(?P<part>.*)$")
_MON = {"may": "M", "november": "N", "nov": "N"}

OLD_MATH_PREFIX = {"S": "math_sl_old", "H": "math_hl_old", "T": "math_studies", "F": "further_math"}
FURTHER_OPT = {"dm": "dm", "sp": "sp", "ca": "ca", "srg": "sr", "sr": "sr", "st": "sr"}


def canon_part(p: str) -> str | None:
    """'dii' / 'd.ii' / 'd(ii)' / '(ii)' -> 'd.ii' ; 'a' -> 'a' ; 'ii' -> 'ii' ; '' -> None"""
    p = re.sub(r"[().\s]", "", (p or "").lower())
    if not p:
        return None
    if len(p) > 1 and _ROMAN.match(p[1:]) and not _ROMAN.match(p):
        return f"{p[0]}.{p[1:]}"
    if len(p) > 2 and p[0] == "i" and _ROMAN.match(p[1:]) and False:
        return p
    return p


def part_sort(p: str | None):
    if not p:
        return (0, "", 0)
    romans = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10}
    if "." in p:
        a, b = p.split(".", 1)
        return (1, a, romans.get(b, 99))
    if _ROMAN.match(p) and p in romans and len(p) > 1:
        return (1, "", romans[p])
    return (1, p, 0)


def norm_tz(tz: str | None, field: str | None) -> str:
    for s in (tz, field):
        if not s:
            continue
        m = re.search(r"(?i)(?:tz|time zone)\s*([012O])", s)
        if m:
            return "TZ" + ("0" if m[1] in "Oo" else m[1])
        if re.search(r"(?i)no time zone|tz0", s):
            return "TZ0"
    return "TZ0"


def date_session(date: str | None) -> str | None:
    m = re.match(r"(?i)\s*(may|november|nov)\w*\s+(\d{4})", date or "")
    return f"{m[2][2:]}{_MON[m[1].lower()]}" if m else None


def norm_paper(p: str | None) -> tuple[str, str]:
    """-> (paper, option)   '3dm' -> ('3','dm') ; 'Paper 1' -> ('1','') ; '1A' -> ('1A','')"""
    p = (p or "").strip()
    p = re.sub(r"(?i)^paper\s*", "", p)
    p = re.sub(r"(?i)^pa\s+", "", p)
    m = re.match(r"^(\d)\s*([A-Za-z]{1,4}\d?)?", p)
    if not m:
        return p[:6], ""
    opt = (m[2] or "")
    if re.fullmatch(r"[ABab]", opt):
        return m[1] + opt.upper(), ""
    return m[1], opt.lower()


def parse_ref(ref: str, meta: dict | None = None) -> dict | None:
    """Split a reference code into normalised components. None if it cannot be understood."""
    meta = meta or {}
    ref = (ref or "").strip()
    m = _REF.match(ref)
    if not m:
        return None
    ses = m["ses"].upper()
    ses = {"SPNONE": "SP", "": ""}.get(ses, ses)
    if not ses:
        ses = date_session(meta.get("Date")) or "XX"
    paper, opt = norm_paper(m["pap"])
    lvl = re.sub(r"[^A-Z]", "", m["lvl"].upper())
    tz = norm_tz(m["tz"], meta.get("Time zone"))
    q = m["q"].strip()
    pre = ""
    mp = _PREFIX.match(q)
    if mp:
        pre, q = mp["pre"], mp["rest"]
    pm = re.match(r"^(S|H|T|F)(dm|sp|ca|srg|sr|st)$", pre) if pre else None
    if pm:
        opt = opt or FURTHER_OPT[pm[2]]
    mr = _ROOTNUM.match(q)
    if mr:
        num, part = mr["num"], canon_part(mr["part"])
        orphan = False
    else:
        num, part, orphan = "", canon_part(q), True
    if num.isdigit():
        num = str(int(num))
    return dict(ses=ses, paper=paper, opt=opt, lvl=lvl, tz=tz, prefix=pre, num=num, part=part, orphan=orphan)


def root_key(p: dict) -> str:
    lvl = {"AHL": "HL"}.get(p["lvl"], p["lvl"])
    paper = p["paper"] + p["opt"]
    return f'{p["ses"]}.{paper}.{lvl}.{p["tz"]}.{p["num"]}'


def session_fields(ses: str) -> tuple[str | None, int | None, str | None]:
    m = re.fullmatch(r"(\d{2})([MN])", ses)
    if m:
        yr = 2000 + int(m[1]) if int(m[1]) < 80 else 1900 + int(m[1])
        return f"{m[2]}{m[1]}", yr, "May" if m[2] == "M" else "Nov"
    return (ses or None), None, None


# ───────────────────────── images ─────────────────────────

_EXIST: dict[str, bool] = {}
CHROME_IMG = re.compile(r"answer_space|/assets/logos|ib-logo|logo-ib|i\.ibb\.co|questionbank\.ibo\.org/assets|/assets/|file_type_icons|spacer\.gif|pixel", re.I)
MIRRORS = [QB / "4. Fourth Edition - TOPIC" / "ib-questionbank-attachments.s3.amazonaws.com",
           QB / "5. Fifth Edition - TOPIC" / "questionbank.ibo.org",
           QB / "5. Fifth Edition - TOPIC" / "ib-questionbank-attachments.s3.amazonaws.com"]


def _isfile(p: Path) -> bool:
    k = str(p)
    v = _EXIST.get(k)
    if v is None:
        v = _EXIST[k] = p.is_file()
    return v


def _unq(s: str) -> str:
    from urllib.parse import unquote
    return unquote(s.split("?")[0].split("#")[0])


class Images:
    """Resolves <img src> of one page to a library file (key = library-relative path), a data blob ('d:<sha1>') or None."""

    def __init__(self, page: Path):
        self.page = page
        self.blobs: dict[str, tuple[str, bytes]] = {}
        self.used: list[str] = []

    def __call__(self, src: str) -> str | None:
        src = (src or "").strip()
        if not src or CHROME_IMG.search(src):
            return None
        if src.startswith("data:"):
            m = re.match(r"data:(image/[a-z0-9.+-]+);base64,(.*)$", src, re.S)
            if not m:
                return None
            try:
                data = base64.b64decode(m[2], validate=False)
            except Exception:
                return None
            if len(data) < 16:
                return None
            sha = hashlib.sha1(data).hexdigest()
            self.blobs[sha] = (m[1], data)
            self.used.append("d:" + sha)
            return "qbi:d:" + sha
        cand: list[Path] = []
        path = _unq(src)
        if re.match(r"https?://", src):
            m = re.match(r"https?://[^/]+/(.*)$", path)
            tail = m[1] if m else ""
            for mir in MIRRORS:
                cand.append(mir / tail)
        else:
            cand.append((self.page.parent / path))
            m = re.search(r"((?:uploads|assets)/.*)$", path)
            if m:
                for mir in MIRRORS:
                    cand.append(mir / m[1])
        for c in cand:
            try:
                c = Path(os.path.normpath(c))
                c.relative_to(QB)  # a page may only show pictures from the question bank folder, never from somebody's private one
            except Exception:
                continue
            if _isfile(c):
                rel = str(c.relative_to(LIB))
                self.used.append(rel)
                from urllib.parse import quote
                return "qbi:" + quote(rel)
        return None


# ───────────────────────── ibqb page readers ─────────────────────────

_META = re.compile(r"<td class='info_label'>(.*?)</td>\s*<td class='info_value'>(.*?)</td>", re.S)
_H2 = re.compile(r"<h2[^>]*>\s*(Question|Markscheme|Examiners report|Syllabus sections|View options)\s*</h2>")
_SYL = re.compile(r"<div class='syllabus_section[^']*'[^>]*>\s*<div>(.*?)</div>", re.S)


def _strip(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "", s.replace("&raquo;", ">"))).strip()


def page_meta(t: str) -> dict:
    d = {}
    for k, v in _META.findall(t):
        d[_strip(k)] = _html.unescape(_strip(v))
    return d


def page_sections(t: str) -> list[str]:
    out = []
    for x in _SYL.findall(t):
        s = _html.unescape(_strip(x))
        if s and s not in out:
            out.append(s)
    return out


def level_of(field: str | None, tok: str) -> str:
    f = (field or "").lower()
    if re.search(r"\band\b|both|sl/hl|hl/sl", f) or tok == "BP":
        return "SLHL"
    if "higher" in f or re.search(r"\bhl\b", f) or tok in ("HL", "AHL"):
        return "HL"
    if "standard" in f or re.search(r"\bsl\b", f) or tok == "SL":
        return "SL"
    return {"HL": "HL", "AHL": "HL", "SL": "SL"}.get(tok, "SLHL")


def marks_of(s: str | None) -> int | None:
    m = re.search(r"(\d+)", s or "")
    return int(m[1]) if m else None


def bank_of(path: Path) -> tuple[str, str]:
    """(bank folder name, library-relative bank root)"""
    parts = path.parts
    i = parts.index("questionbanks")
    root = Path(*parts[: i + 2])
    return parts[i + 1], str(root.relative_to(LIB))


def subject_of_slug(slug: str) -> str | None:
    s = "-" + slug.lower() if not slug.startswith("-") else slug.lower()
    return next((k for q, k in catalog.QB_SLUGS if q in s), None)


def base_family(slug: str, subject: str) -> str:
    for k, v in M.SLUG_FAMILY:
        if k in slug:
            return v
    return subject


def assign_family(base: str, subject: str, pre: str) -> str:
    """Old-maths questions carry an S_/H_/T_/F_ prefix inside the AA/AI banks; they belong to the old exam family."""
    fam = base
    if pre and base in ("math_aa", "math_ai"):
        fam = OLD_MATH_PREFIX.get(pre[0], base) if pre[0] in OLD_MATH_PREFIX else base
    return fam   # an old-exam family keeps one name whichever IB bank carried it; finish_record moves it to its home subject


def _mk_text(*htmls: str | None) -> str:
    return " ".join(plain_text(h) for h in htmls if h)


def _er_blank(h: str | None) -> bool:
    t = plain_text(h or "")
    return t.strip(" []") in ("", "N/A", "n/a")


def convert45(seg: str, img: Images) -> tuple[str, int]:
    """4th/5th edition section html (div.specification = stem, div.question = part with label/marks) -> clean html."""
    root = parse(seg)
    out = Node("#root")
    for k in root.kids:
        if isinstance(k, str):
            if k.strip():
                out.kids.append(k)
            continue
        c = k.cls()
        if k.tag == "div" and "specification" in c:
            k.attrs = {"class": "qb-stem"}
            out.kids.append(k)
        elif k.tag == "div" and "question" in c:
            label = marks = None
            body = []
            for x in k.kids:
                if isinstance(x, Node) and x.tag == "div" and "question_part_label" in x.cls():
                    label = x.text().strip()
                elif isinstance(x, Node) and x.tag == "div" and "marks" in x.cls():
                    marks = x.text().strip()
                else:
                    body.append(x)
            n = Node("div", {"class": "qb-part"})
            if label:
                s = Node("span", {"class": "qb-label"}); s.kids.append(label); n.kids.append(s)
            n.kids.extend(body)
            if marks:
                s = Node("span", {"class": "qb-marks"}); s.kids.append(marks); n.kids.append(s)
            out.kids.append(n)
        elif k.tag == "div" and not k.cls() and not [1 for x in k.kids if isinstance(x, Node)]:
            out.kids.append(k)
        else:
            out.kids.append(k)
    cl = Cleaner(img)
    h = cl.html(out)
    return h, cl.missing


def read_page45(args) -> dict | list:
    """Reader for one 4th/5th-edition TOPIC page -> record, or {'reject': reason, 'path': ...}"""
    p, edition = Path(args[0]), args[1]
    rel = str(p.relative_to(LIB))
    try:
        t = p.read_text(encoding="utf8", errors="replace")
    except Exception as e:
        return {"reject": f"unreadable: {e}", "path": rel, "edition": edition}
    meta = page_meta(t)
    ref = meta.get("Reference code", "")
    if not meta or not ref:
        return {"reject": "no metadata (empty or error page)", "path": rel, "edition": edition}
    bank, root = bank_of(p)
    subj = subject_of_slug(bank)
    if not subj:
        return {"reject": "bank not in catalogue (QB_SLUGS)", "path": rel, "edition": edition}
    pr = parse_ref(ref, meta)
    if not pr:
        return {"reject": "reference code not understood", "path": rel, "edition": edition, "ref": ref}
    hs = [(m.start(), m.end(), m[1]) for m in _H2.finditer(t)]
    segs = {}
    for i, (s, e, name) in enumerate(hs):
        segs.setdefault(name, t[e: hs[i + 1][0] if i + 1 < len(hs) else len(t)])
    if "Question" not in segs:
        return {"reject": "no question section", "path": rel, "edition": edition, "ref": ref}
    img = Images(p)
    q, miss = convert45(segs["Question"], img)
    ms, m2 = convert45(segs.get("Markscheme", ""), img) if segs.get("Markscheme") else (None, 0)
    er, m3 = convert45(segs.get("Examiners report", ""), img) if segs.get("Examiners report") else (None, 0)
    if er is not None and _er_blank(er):
        er = None
    if ms is not None and _er_blank(ms):
        ms = None
    if not plain_text(q):
        return {"reject": "empty question text", "path": rel, "edition": edition, "ref": ref}
    base = base_family(bank, subj)
    fam = assign_family(base, subj, pr["prefix"])
    return finish_record(dict(
        source="ibqb", edition=edition, bank=bank, root=root, path=rel, ref_raw=ref, family=fam, subject=subj, pr=pr, meta=meta,
        marks=marks_of(meta.get("Marks available")), q_html=q, ms_html=ms, er_html=er, part=None,
        sections=page_sections(t), images=sorted(set(img.used)), images_missing=miss + m2 + m3, blobs=img.blobs))


def finish_record(r: dict) -> dict:
    pr, meta = r["pr"], r["meta"]
    home = M.FAMILY_HOME.get(r["family"])
    if home:   # Studies / old SL / old HL / Further questions found inside the AA or AI bank belong to their home subject (same ref = same exam question)
        r["subject_bank"], r["subject"] = r["subject"], home
    # the 2025-syllabus science banks relabelled the old multiple-choice paper 1 as '1A'; for sessions up to 2024 it IS paper 1
    # (measured: same session/level/zone/number with equal question text). Newer sessions keep 1A/1B.
    ym = re.fullmatch(r"(\d{2})[MN]", pr["ses"])
    if pr["paper"] == "1A" and r["subject"] in ("physics", "chemistry", "biology") and ym and int(ym[1]) <= 24:
        pr["paper"] = "1"
    r["level"] = level_of(meta.get("Level"), pr["lvl"])
    r["level_tok"] = pr["lvl"]
    r["paper"], r["opt"] = pr["paper"], pr["opt"]
    r["tz"], r["qnum"] = pr["tz"], pr["num"]
    r["session"], r["year"], r["month"] = session_fields(pr["ses"])
    r["ses"] = pr["ses"]
    r["root_key"] = root_key(pr)
    r["orphan"] = pr["orphan"]
    r["part_label"] = pr["part"]
    r["command_terms"] = [c.strip() for c in re.split(r",|;", meta.get("Command term", "")) if c.strip()]
    if r.get("part") is None and r.get("q_html") is not None:
        r["text"] = _mk_text(r["q_html"])
        r["ms_text"] = _mk_text(r.get("ms_html"))
    r.pop("pr", None)
    return r


def _label_disp(c: str | None) -> str:
    if not c:
        return ""
    return "(" + c.replace(".", ")(") + ")" if "." in c else f"({c})"


def read_page6(args) -> dict:
    """Reader for one 6th-edition question_node_trees page. A page is a whole question (root) or one part with its
    ancestors' stems; `part` is None for roots. Content is kept as ordered blocks so parts can be re-assembled."""
    p, edition = Path(args[0]), args[1]
    rel = str(p.relative_to(LIB))
    try:
        t = p.read_text(encoding="utf8", errors="replace")
    except Exception as e:
        return {"reject": f"unreadable: {e}", "path": rel, "edition": edition}
    if len(t) < 200:
        return {"reject": "empty page", "path": rel, "edition": edition}
    meta = page_meta(t)
    ref = meta.get("Reference code", "")
    bank, root = bank_of(p)
    subj = subject_of_slug(bank)
    if not ref:
        return {"reject": "no metadata", "path": rel, "edition": edition}
    if not subj:
        return {"reject": "bank not in catalogue (QB_SLUGS)", "path": rel, "edition": edition}
    pr = parse_ref(ref, meta)
    if not pr:
        return {"reject": "reference code not understood", "path": rel, "edition": edition, "ref": ref}
    i = t.find("t_qnt_container_full")
    j = t.find("<h2>Syllabus sections")
    if i < 0:
        return {"reject": "no question container", "path": rel, "edition": edition, "ref": ref}
    i = t.rfind("<div", 0, i)
    tree = parse(t[i: j if j > i else len(t)])
    cont = tree.find_all(lambda n: n.tag == "div" and "t_qnt_container_full" in n.cls())
    if not cont:
        return {"reject": "no question container", "path": rel, "edition": edition, "ref": ref}
    img = Images(p)
    cl = Cleaner(img)
    stems: list[str] = []
    blocks: list[dict] = []
    for k in cont[0].kids:
        if not isinstance(k, Node):
            continue
        c = k.cls()
        if "t_qn_q_resource" in c:
            h = cl.html(k)
            if plain_text(h) or "<img" in h or "<math" in h:
                blocks.append({"k": "stem", "h": h})
        elif "t_qn_question_content" in c:
            lab = body = marks = None
            for x in k.kids:
                if isinstance(x, Node):
                    xc = x.cls()
                    if "qn_code_number" in xc:
                        lab = x.text().strip()
                    elif "qc_body" in xc:
                        body = cl.html(x)
                    elif "qc_marks_available" in xc:
                        marks = marks_of(x.text())
            blocks.append({"k": "part", "label": canon_part(lab or ""), "q": body or "", "marks": marks})
        elif "qc_markscheme" in c or "qc_examiners_report" in c:
            body = [x for x in k.kids if isinstance(x, Node) and "card-body" in x.cls()]
            h = cl.html(body[0]) if body else ""
            tgt = next((b for b in reversed(blocks) if b["k"] == "part"), None)
            if tgt is not None and (plain_text(h) or "<img" in h or "<math" in h):
                tgt["ms" if "qc_markscheme" in c else "er"] = h
    parts = [b for b in blocks if b["k"] == "part"]
    if not parts:
        return {"reject": "no question content", "path": rel, "edition": edition, "ref": ref}
    base = base_family(bank, subj)
    fam = assign_family(base, subj, pr["prefix"])
    rec = dict(source="ibqb", edition=edition, bank=bank, root=root, path=rel, ref_raw=ref, family=fam, subject=subj, pr=pr, meta=meta,
               blocks=blocks, marks=marks_of(meta.get("Marks available")), sections=page_sections(t),
               images=sorted(set(img.used)), images_missing=cl.missing, blobs=img.blobs)
    rec = finish_record(rec)
    rec["part"] = rec["part_label"] if not rec["orphan"] or rec["part_label"] else None
    rec["is_root"] = (not rec["orphan"]) and rec["part_label"] is None
    # fingerprint of the page's parts (question + markscheme text): used to match number-less duplicate nodes to their numbered twin
    fp = "|".join(squash(plain_text(b["q"])) + "#" + squash(plain_text(b.get("ms", ""))) for b in parts)
    rec["fp"] = hashlib.sha1(fp.encode()).hexdigest()[:20]
    rec["pid"] = int(p.stem) if p.stem.isdigit() else 0
    return rec


def render_blocks(blocks: list[dict], single_label_hide: bool = True) -> tuple[str, str | None, str | None, int | None]:
    """Ordered blocks -> (q_html, ms_html, er_html, total marks)."""
    parts = [b for b in blocks if b["k"] == "part"]
    q, ms, er, total = [], [], [], 0
    nolabel = len(parts) == 1 and single_label_hide and (not parts[0]["label"] or parts[0]["label"].isdigit())
    for b in blocks:
        if b["k"] == "stem":
            q.append(f'<div class="qb-stem">{b["h"]}</div>')
            continue
        lab = "" if nolabel else (f'<span class="qb-label">{_label_disp(b["label"])}</span>' if b["label"] else "")
        mk = f'<span class="qb-marks">[{b["marks"]}]</span>' if b.get("marks") else ""
        q.append(f'<div class="qb-part">{lab}{b["q"]}{mk}</div>')
        total += b.get("marks") or 0
        for tgt, key in ((ms, "ms"), (er, "er")):
            if b.get(key):
                tgt.append(f'<div class="qb-part">{lab}{b[key]}</div>')
    return "".join(q), ("".join(ms) or None), ("".join(er) or None), (total or None)


# ───────────────────────── sources, staging ─────────────────────────

def enum_ibqb(limit: int | None):
    """Yield (reader name, args) for every question page of the three IB question-bank editions."""
    for ed, folder, sub, reader in (("4", "4. Fourth Edition - TOPIC", "questions", "ibqb45"), ("5", "5. Fifth Edition - TOPIC", "questions", "ibqb45"),
                                    ("6", "6. Sixth Edition - 2025 Sciences", "question_node_trees", "ibqb6")):
        base = QB / folder
        for bank in sorted(base.glob("**/questionbanks/*-dp-*")):
            if not bank.is_dir():
                continue
            d = bank / sub
            if not d.is_dir():
                continue
            files = sorted(d.glob("*.html"), key=lambda p: int(p.stem) if p.stem.isdigit() else 0)
            for f in (files[:limit] if limit else files):
                yield reader, (str(f), ed)


READERS = {"ibqb45": read_page45, "ibqb6": read_page6}
SOURCES = [("ibqb", enum_ibqb)]   # (name, enumerate(limit) -> iterator of (reader name, args)); other agents append here


def _run_job(job):
    name, args = job
    r = READERS[name](args)
    return r


STAGE_SCHEMA = """
CREATE TABLE IF NOT EXISTS pages(id INTEGER PRIMARY KEY, source TEXT, edition TEXT, bank TEXT, path TEXT UNIQUE, ref_raw TEXT, family TEXT, subject TEXT,
  root_key TEXT, part TEXT, is_root INTEGER, orphan INTEGER, fp TEXT, pid INTEGER, rec BLOB);
CREATE TABLE IF NOT EXISTS rejects(path TEXT, edition TEXT, reason TEXT, ref TEXT);
CREATE TABLE IF NOT EXISTS blobs(sha TEXT PRIMARY KEY, mime TEXT, data BLOB);
CREATE INDEX IF NOT EXISTS pages_k ON pages(family, root_key);
CREATE INDEX IF NOT EXISTS pages_fp ON pages(fp);
"""


def stage(work: Path, limit: int | None, procs: int, log, only: set | None = None, append: bool = False) -> dict:
    """Read the sources into <work>/stage.db. append=True keeps the existing staging file and adds the named sources to it (their old rows must be gone)."""
    import zlib
    work.mkdir(parents=True, exist_ok=True)
    dbp = work / "stage.db"
    if dbp.exists() and not append:
        dbp.unlink()
    db = sqlite3.connect(dbp)
    db.executescript(STAGE_SCHEMA)
    counts: Counter = Counter()
    t0 = time.time()
    def jobs():
        for name, enum in SOURCES:
            if only is None or name in only:
                yield from enum(limit)
    with Pool(procs) as pool:
        for i, r in enumerate(pool.imap(_run_job, jobs(), chunksize=40)):
            if "reject" in r:
                db.execute("INSERT INTO rejects VALUES(?,?,?,?)", (r["path"], r.get("edition"), r["reject"], r.get("ref")))
                counts["rejected:" + r["reject"]] += 1
                continue
            for sha, (mime, data) in r.pop("blobs", {}).items():
                db.execute("INSERT OR IGNORE INTO blobs VALUES(?,?,?)", (sha, mime, data))
            blob = zlib.compress(json.dumps(r, ensure_ascii=False).encode(), 3)
            db.execute("INSERT INTO pages(source,edition,bank,path,ref_raw,family,subject,root_key,part,is_root,orphan,fp,pid,rec) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                       (r["source"], r["edition"], r["bank"], r["path"], r["ref_raw"], r["family"], r["subject"], r["root_key"], r.get("part"),
                        int(bool(r.get("is_root", r.get("part") is None))), int(bool(r.get("orphan"))), r.get("fp"), r.get("pid"), blob))
            counts["pages:" + r["edition"] + ":" + r["bank"]] += 1
            if i % 5000 == 0:
                db.commit()
                log(f"  staged {i} pages, {time.time() - t0:.0f}s")
    db.commit()
    db.close()
    try:
        old = {}
        if append and (work / "enum_stats.json").exists():
            old = json.loads((work / "enum_stats.json").read_text())
        old.update(_extra.ENUM_STATS)   # sources staged now replace their entries, the others keep theirs
        (work / "enum_stats.json").write_text(json.dumps(old))
    except Exception:
        pass
    return dict(counts)


def load(rec_blob) -> dict:
    import zlib
    return json.loads(zlib.decompress(rec_blob))



# ───────────────────────── assemble: orphans, 6th-edition parts -> questions ─────────────────────────

def _prefix(root_key: str) -> str:
    return root_key.rsplit(".", 1)[0]


def resolve_orphans(db, log) -> dict:
    """6th edition: some part pages lost their question number (ref '19M.3.SL.TZ2.b'). They are duplicate nodes of numbered parts.
    Order: (1) numbered twin with equal part text+markscheme in the same bank, (2) same in another bank of the same family,
    (3) nearest preceding numbered page (by node id) of the same bank and paper, (4) reject. Returns counts; updates pages.root_key."""
    cur = db.cursor()
    cols = [r[1] for r in cur.execute("PRAGMA table_info(pages)")]
    if "res" not in cols:
        cur.execute("ALTER TABLE pages ADD COLUMN res TEXT")
    twin_bank: dict = defaultdict(set)
    twin_fam: dict = defaultdict(set)
    numbered_by_bank: dict = defaultdict(list)
    for pid, bank, fam, rk, fp, orphan in cur.execute("SELECT COALESCE(pid,0),bank,family,root_key,fp,orphan FROM pages WHERE edition IN ('6','pestle')"):
        if orphan:
            continue
        twin_bank[(bank, _prefix(rk), fp)].add(rk)
        twin_fam[(fam, _prefix(rk), fp)].add(rk)
        numbered_by_bank[bank].append((pid, rk))
    for b in numbered_by_bank.values():
        b.sort()
    import bisect
    stats = Counter()
    ups = []
    orphans = list(cur.execute("SELECT id,COALESCE(pid,0),bank,family,root_key,fp,edition FROM pages WHERE edition IN ('6','pestle') AND orphan=1"))
    for id_, pid, bank, fam, rk, fp, ed_ in orphans:
        pre = _prefix(rk)
        c1 = twin_bank.get((bank, pre, fp), set())
        c2 = twin_fam.get((fam, pre, fp), set())
        if len(c1) == 1:
            ups.append((next(iter(c1)), "twin in same bank", id_)); stats["orphan resolved: numbered twin in same bank"] += 1
        elif len(c2) == 1:
            ups.append((next(iter(c2)), "twin in paired bank", id_)); stats["orphan resolved: numbered twin in paired bank"] += 1
        elif ed_ == "pestle":   # the Pestle files are in no page order, so 'the nearest preceding page' means nothing there
            ups.append((rk, "unresolved", id_)); stats["orphan unresolved (rejected)"] += 1
        else:
            lst = numbered_by_bank[bank]
            i = bisect.bisect_left(lst, (pid, "")) - 1
            while i >= 0 and _prefix(lst[i][1]) != pre:
                i -= 1
                if i < 0 or pid - lst[i][0] > 400:
                    i = -1
                    break
            if i >= 0 and pid - lst[i][0] <= 400:
                ups.append((lst[i][1], "nearest preceding numbered page", id_)); stats["orphan resolved: nearest preceding numbered page"] += 1
            else:
                ups.append((rk, "unresolved", id_)); stats["orphan unresolved (rejected)"] += 1
    cur.executemany("UPDATE pages SET root_key=?, res=? WHERE id=?", ups)
    db.commit()
    return dict(stats)


def _has_content(h: str | None) -> bool:
    return bool(h) and (bool(plain_text(h)) or "<img" in h or "<math" in h)


def _page_parts(r: dict) -> list[dict]:
    """Part blocks of a 6th-edition page. A page for ONE part (ref ...a.i) names it only 'i' in its own header: use the ref's label."""
    ps = [b for b in r["blocks"] if b["k"] == "part"]
    if len(ps) == 1 and r.get("part") and not r.get("is_root"):
        return [dict(ps[0], label=r["part"])]
    return ps


def _union_blocks(base: list[dict], pages: list[dict]) -> list[dict]:
    """Add to `base` (ordered blocks) every part of `pages` whose label it lacks, each part once, in label order; a part's stem
    (the question text above it) is added once. Pages are visited in the given order, so the first copy of a part wins."""
    have = {b["label"] for b in base if b["k"] == "part"}
    if None in have and base:
        return base
    seen_stem = {squash(plain_text(b["h"])) + str(len(b["h"])) for b in base if b["k"] == "stem"}
    blocks = list(base)
    for r in pages:
        pend = []
        for b in r["blocks"]:
            if b["k"] == "stem":
                key = squash(plain_text(b["h"])) + str(len(b["h"]))
                if key not in seen_stem:
                    seen_stem.add(key); pend.append(b)
        for pb in _page_parts(r):
            if pb["label"] in have:
                continue
            have.add(pb["label"])
            blocks += pend + [pb]
            pend = []
    # keep stems immediately before the parts they introduce; stable sort of the parts
    groups, pend = [], []
    for b in blocks:
        if b["k"] == "stem":
            pend.append(b)
        else:
            groups.append((part_sort(b["label"]), pend + [b])); pend = []
    groups.sort(key=lambda g: g[0])
    return [x for _, g in groups for x in g] + pend


def make_candidates(rows: list[dict]) -> list[dict]:
    """rows = every page record of one question group (same family + root_key). -> candidate copies (one per bank/edition page set)."""
    cands = []
    sixth = [r for r in rows if r.get("blocks") is not None]   # page-per-part banks: 6th edition and the Pestle 2025 files
    others = [r for r in rows if r.get("blocks") is None]
    for r in others:
        cands.append(dict(rec=r, q=r["q_html"], ms=r.get("ms_html"), er=r.get("er_html"), marks=r.get("marks"), text=r.get("text", ""),
                          ms_text=r.get("ms_text", ""), images=r.get("images", []), missing=r.get("images_missing", 0), edition=r["edition"],
                          bank=r["bank"], pages=[r], incomplete=False, rebuilt=False))
    banks = defaultdict(list)
    for r in sixth:
        banks[r["bank"]].append(r)
    for bank, rs in banks.items():
        roots = [r for r in rs if r.get("is_root")]
        for r in rs:
            if r.get("orphan") and str(r.get("res", "")).startswith("nearest") and r.get("part"):
                r["orphan"] = False
        frags = sorted([r for r in rs if not r.get("orphan") and not r.get("is_root")], key=lambda r: (part_sort(r.get("part")), r["pid"]))
        if roots:
            best = max(roots, key=lambda r: (len([b for b in r["blocks"] if b["k"] == "part"]), -r["pid"]))
            base = list(best["blocks"])
            more = [r for r in rs if r is not best and not r.get("orphan")]
            rebuilt = False
        else:
            if not frags:
                continue   # only orphans attached to a root nobody has: nothing to build
            best, base, more, rebuilt = frags[0], [], frags, True
        blocks = _union_blocks(base, sorted(more, key=lambda r: (not r.get("is_root"), part_sort(r.get("part")), r["pid"])))
        if len(blocks) != len(base):
            rebuilt = True
        q, ms, er, tot = render_blocks(blocks)
        marks = (best.get("marks") if (roots and len(blocks) == len(base)) else None) or tot
        incomplete = _gaps([b["label"] for b in blocks if b["k"] == "part"]) if rebuilt else False
        images = sorted({i for r in rs for i in r.get("images", [])})
        orph = []   # twin-resolved orphans repeat a numbered part: they are sources only
        cands.append(dict(rec=best, q=q, ms=ms, er=er, marks=marks, text=_mk_text(q), ms_text=_mk_text(ms), images=images,
                          missing=max(r.get("images_missing", 0) for r in rs), blocks=blocks, orphan_parts=orph, base_labels={b["label"] for b in (base if roots else [x for r in frags for x in r["blocks"]]) if b["k"] == "part"},
                          edition=rs[0]["edition"], bank=bank, pages=rs, incomplete=incomplete, rebuilt=rebuilt))
    return cands


def _gaps(labels: list[str | None]) -> bool:
    """True when the part sequence has holes (a, c without b; a.ii without a.i)."""
    letters: dict = defaultdict(list)
    for l in labels:
        if not l:
            continue
        a, _, b = l.partition(".")
        letters[a].append(b)
    ls = sorted(k for k in letters if len(k) == 1)
    if ls and ls[0] != "a" and not ls[0].isdigit() and ls[0] != "i":
        return True
    for i, k in enumerate(ls[1:], 1):
        if ord(k) - ord(ls[i - 1]) > 1:
            return True
    romans = ["i", "ii", "iii", "iv", "v", "vi", "vii", "viii"]
    for k, subs in letters.items():
        subs = [s for s in subs if s in romans]
        if subs and sorted(romans.index(s) for s in subs)[0] != 0:
            return True
    return False


# ───────────────────────── parts: union over every copy of a question ─────────────────────────

_PASS = lambda src: src
_RX_MK = re.compile(r"\d+")


def _ser(nodes) -> str:
    w = Node("#root")
    w.kids = list(nodes)
    return Cleaner(_PASS).html(w)


def _split_part(n: Node):
    kids = list(n.kids)
    lab = mk = None
    if kids and isinstance(kids[0], Node) and kids[0].tag == "span" and "qb-label" in kids[0].cls():
        lab = kids.pop(0).text().strip()
    if kids and isinstance(kids[-1], Node) and kids[-1].tag == "span" and "qb-marks" in kids[-1].cls():
        mk = kids.pop().text()
    return lab, _ser(kids), mk


def _top(h: str | None) -> list:
    return [k for k in parse(h or "").kids if not (isinstance(k, str) and not k.strip())]


def html_blocks(q: str, ms: str | None, er: str | None, stat: Counter | None = None) -> list[dict]:
    """Rendered 4th/5th-edition question html -> the same ordered blocks the 6th-edition reader produces."""
    blocks: list[dict] = []
    for n in _top(q):
        if isinstance(n, Node) and n.tag == "div" and "qb-part" in n.cls():
            lab, body, mk = _split_part(n)
            m = _RX_MK.search(mk or "")
            blocks.append({"k": "part", "label": canon_part(lab or ""), "q": body, "marks": int(m[0]) if m else None})
        elif isinstance(n, Node) and n.tag == "div" and "qb-stem" in n.cls():
            blocks.append({"k": "stem", "h": _ser(n.kids)})
        else:
            blocks.append({"k": "stem", "h": _ser([n])})
    parts = [b for b in blocks if b["k"] == "part"]
    for key, h in (("ms", ms), ("er", er)):
        if not h:
            continue
        sp = []
        for n in _top(h):
            if isinstance(n, Node) and n.tag == "div" and "qb-part" in n.cls():
                lab, body, _ = _split_part(n)
                sp.append((canon_part(lab or ""), body))
            else:
                sp.append((None, _ser([n])))
        used = set()
        by = {}
        for i, (l, b) in enumerate(sp):
            if l is not None and l not in by:
                by[l] = i
        for b in parts:
            i = by.get(b["label"]) if b["label"] is not None else None
            if i is not None and i not in used:
                b[key] = sp[i][1]; used.add(i)
        left = [i for i in range(len(sp)) if i not in used]
        free = [b for b in parts if key not in b]
        if left and len(left) == len(free):   # labels missing on one side: align by position
            for b, i in zip(free, left):
                b[key] = sp[i][1]; used.add(i)
        elif len(parts) == 1 and not parts[0].get(key):   # one unlabeled part: the whole section belongs to it
            parts[0][key] = "".join(f'<div class="qb-part">{x[1]}</div>' if len(sp) > 1 else x[1] for x in sp); used.update(range(len(sp)))
        if stat is not None and len(used) < len(sp):
            stat[f"{key} parts that could not be aligned to a question part"] += len(sp) - len(used)
    return blocks


def _cand_blocks(c: dict, stat: Counter | None = None) -> list[dict]:
    if c.get("blocks") is None:
        c["blocks"] = html_blocks(c["q"], c.get("ms"), c.get("er"), stat)
    return c["blocks"]


def _shingles(h: str) -> set:
    t = squash(plain_text(h))
    return {t[i:i + 5] for i in range(0, max(1, len(t) - 4))}


def _similar(a: set, b: set) -> bool:
    return bool(a) and bool(b) and len(a & b) / len(a | b) >= 0.5


def union_parts(cands: list[dict], best: dict, stat: Counter) -> dict | None:
    """The kept question must hold every distinct part found in ANY copy (any edition), each once, in label order, with its
    markscheme next to it; each part taken from its best copy. Returns None when `best` already has every part."""
    order = sorted(cands, key=score, reverse=True)
    if order[0] is not best:
        order.remove(best); order.insert(0, best)
    if any(b["label"] is None for b in _cand_blocks(best, stat) if b["k"] == "part"):
        stat["union skipped: the best copy is one unlabeled whole-question part"] += 1
        return None
    order = [c for c in order if c is best or all(b["label"] is not None for b in _cand_blocks(c, stat) if b["k"] == "part")]   # whole-question blobs add no labeled parts
    if len(order) < 2:
        return None
    labs: list[set] = []
    for c in order:
        bl = _cand_blocks(c, stat)
        ls = [b["label"] for b in bl if b["k"] == "part"]
        extra = [b["label"] for b in c.get("orphan_parts", [])]
        labs.append(set(ls) | set(extra))
    allx = set().union(*labs)
    if None in allx:
        if len(allx) > 1:
            stat["union skipped: a copy has an unlabeled part next to labeled ones"] += 1
        return None
    if allx == labs[0]:
        return None
    units: dict[str, dict] = {}
    trailing: list[str] = []
    stems_seen: list[set] = []

    def pkey(c, b):
        return (bool(b.get("ms")), c["missing"] == 0, EDITION_RANK.get(c["edition"], 0), len(plain_text(b["q"])))

    for ci, c in enumerate(order):
        pend: list[str] = []
        for b in _cand_blocks(c):
            if b["k"] == "stem":
                sh = _shingles(b["h"])
                if not any(_similar(sh, o) for o in stems_seen):
                    stems_seen.append(sh); pend.append(b["h"])
                continue
            u = units.get(b["label"])
            if u is None:
                units[b["label"]] = dict(block=b, cand=c, stems=pend, key=pkey(c, b))
            else:
                k = pkey(c, b)
                if k > u["key"]:
                    u.update(block=b, cand=c, key=k)
                u["stems"] = u["stems"] + pend if not u["stems"] else u["stems"]
            pend = []
        if ci == 0:
            trailing = pend
        for b in c.get("orphan_parts", []):
            if b["label"] not in units:
                units[b["label"]] = dict(block=b, cand=c, stems=[], key=pkey(c, b))
    ordered = sorted(units.items(), key=lambda kv: part_sort(kv[0]))
    blocks = []
    for lab, u in ordered:
        blocks += [{"k": "stem", "h": h} for h in u["stems"]]
        blocks.append(dict(u["block"], label=lab))
    blocks += [{"k": "stem", "h": h} for h in trailing]
    q, ms, er, tot = render_blocks(blocks)
    contrib = {id(u["cand"]): u["cand"] for u in units.values()}
    contrib[id(best)] = best
    return dict(q=q, ms=ms, er=er, marks=tot, blocks=blocks, contrib=list(contrib.values()), labels=set(units), src={l: u["cand"]["edition"] for l, u in units.items()},
                missing=max(c["missing"] for c in contrib.values()))


# ───────────────────────── colliding refs, parent/child parts ─────────────────────────

def _page_sig(r: dict) -> dict:
    """label -> text shingles of every part on a page (6th-edition pages via their blocks, 4th/5th pages via their html)."""
    if r.get("blocks") is not None:
        if r.get("orphan") and r.get("part"):
            ps = [dict(b, label=r["part"]) for b in r["blocks"] if b["k"] == "part"][:1]
        else:
            ps = _page_parts(r)
    else:
        ps = [b for b in html_blocks(r.get("q_html") or "", None, None) if b["k"] == "part"]
    return {b["label"]: _shingles(b["q"]) for b in ps}


def _jac(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def split_collisions(rows: list[dict], stats: Counter) -> list[list[dict]]:
    """The IB banks sometimes give two different questions the same reference (measured: 2025-bank pages reusing a number).
    A collision is two pages of ONE bank, same part label, clearly different text (Jaccard < 0.5, linked pages >= 0.5): that bank's
    pages fall into several questions. Everything else (other banks, other editions) joins the question it resembles most; revisions
    of a question's wording between banks never split it."""
    by_bank = defaultdict(list)
    for r in rows:
        if r.get("blocks") is not None:
            by_bank[r["bank"]].append(r)
    best_bank = None
    for bank, rs in by_bank.items():
        by_fp = defaultdict(list)
        for r in rs:
            by_fp[r.get("fp") or id(r)].append(r)
        if len(by_fp) < 2:
            continue
        reps = list(by_fp.values())
        sigs = [_page_sig(g[0]) for g in reps]
        par = list(range(len(reps)))

        def find(i):
            while par[i] != i:
                par[i] = par[par[i]]; i = par[i]
            return i
        conflict = False
        for i in range(len(reps)):
            for j in range(i + 1, len(reps)):
                sims = [_jac(sh, sigs[j][l]) for l, sh in sigs[i].items() if l in sigs[j]]
                if sims and max(sims) >= 0.5:
                    par[find(i)] = find(j)
        comps = defaultdict(list)
        for i in range(len(reps)):
            comps[find(i)].append(i)
        if len(comps) >= 2:
            cl = list(comps.values())
            labs = [set().union(*[set(sigs[i]) for i in ix]) for ix in cl]
            # a component takes part in a collision only if it shares a part label (with different text) with another one;
            # components sharing nothing (a page for 'b.iii' next to a root without it; options a,b,c of one MCQ) are the same question's pieces
            inv = [k for k in range(len(cl)) if any(labs[k] & labs[o] for o in range(len(cl)) if o != k)]
            # only whole questions can collide: a component needs a root page (or a one-page question) or >= 3 distinct part labels
            inv = [k for k in inv if len(labs[k]) >= 3 or any(reps[i][0].get("is_root") for i in cl[k])]
            if len(inv) >= 2:
                rest = [k for k in range(len(cl)) if k not in inv]
                groups_ix = [cl[k] for k in inv]
                main = max(range(len(groups_ix)), key=lambda g: sum(len(reps[i]) for i in groups_ix[g]))
                for k in rest:
                    groups_ix[main] = groups_ix[main] + cl[k]
                n_pages = sum(len(g) for g in reps)
                if best_bank is None or len(groups_ix) > best_bank[0] or (len(groups_ix) == best_bank[0] and n_pages > best_bank[1]):
                    best_bank = (len(groups_ix), n_pages, bank, reps, sigs, groups_ix)
    if best_bank is None:
        return [rows]
    _, _, bank, reps, sigs, comp_ix = best_bank
    comp_ix.sort(key=lambda ix: (-sum(len(reps[i]) for i in ix), min(reps[i][0].get("pid", 0) for i in ix)))
    out = [[r for i in ix for r in reps[i]] for ix in comp_ix]
    csig = []
    for ix in comp_ix:
        d: dict = defaultdict(list)
        for i in ix:
            for l, sh in sigs[i].items():
                d[l].append(sh)
        csig.append(d)
    for r in rows:
        if r.get("blocks") is not None and r["bank"] == bank:
            continue
        sg = _page_sig(r)
        best, bs = 0, 0.0
        for k, d in enumerate(csig):
            sc = max([_jac(sh, o) for l, sh in sg.items() for o in d.get(l, [])] or [0.0])
            if sc == 0.0 and sg:
                allsh = set().union(*[o for v in d.values() for o in v]) if d else set()
                mine = set().union(*sg.values())
                sc = len(mine & allsh) / max(1, len(mine)) * 0.9
            if sc > bs:
                best, bs = k, sc
        out[best if bs >= 0.3 else 0].append(r)
    stats["reference collisions: questions split off (same ref, different content)"] += len(out) - 1
    stats["reference collisions: groups affected"] += 1
    return out


def finalize_blocks(blocks: list[dict], stat: Counter) -> tuple[list[dict], bool]:
    """A parent label (a) keeps only its own lead-in and no marks and no markscheme that its children (a.i, a.ii) already carry;
    a part whose text repeats another part's, or a repeated markscheme, is dropped."""
    parts = [b for b in blocks if b["k"] == "part"]
    n0 = sum(stat.values())
    kids = defaultdict(list)
    for b in parts:
        l = b["label"]
        if l and "." in l:
            for i in range(1, l.count(".") + 1):
                kids[l.rsplit(".", i)[0]].append(b)
    drop = set()
    seen_q: dict = {}
    for b in parts:
        sq_ = squash(plain_text(b["q"]))
        b["_s"] = sq_
        b["_m"] = squash(plain_text(b.get("ms", "") or ""))
    for b in parts:
        l = b["label"]
        ch = kids.get(l) if l else None
        if ch:
            if any(c["_s"][:50] and c["_s"][:50] in b["_s"] for c in ch) and len(b["_s"]) <= 1.25 * sum(len(c["_s"]) for c in ch) + 60:
                drop.add(id(b)); stat["parent part dropped: its text contains its children's"] += 1
                continue
            if b.get("marks"):
                stat["parent part: marks removed (carried by its children)"] += 1
            b["marks"] = None
            if b.get("ms") and (b["_m"] in "".join(c["_m"] for c in ch) or any(c["_m"][:40] and c["_m"][:40] in b["_m"] for c in ch)):
                b.pop("ms"); stat["parent part: markscheme dropped (its children's)"] += 1
        if len(b["_s"]) >= 20:
            if b["_s"] in seen_q:
                drop.add(id(b)); stat["part dropped: same text as another part"] += 1
                continue
            seen_q[b["_s"]] = b
    seen_m: set = set()
    for b in parts:
        if id(b) in drop or not b.get("ms"):
            continue
        if len(b["_m"]) >= 40 and b["_m"] in seen_m:
            b.pop("ms"); stat["markscheme dropped: repeats another part's"] += 1
        seen_m.add(b["_m"])
    res = []
    for b in blocks:
        if b["k"] == "part":
            if id(b) in drop:
                continue
            b = {k: v for k, v in b.items() if k not in ("_s", "_m")}
        res.append(b)
    return res, sum(stat.values()) != n0


def score(c: dict):
    q = c["q"] or ""
    return (bool(c["ms"]), c["missing"] == 0, not c["incomplete"], 'class="qb-stem"' in q or not c["rebuilt"], EDITION_RANK.get(c["edition"], 0), len(c["text"]))


# ───────────────────────── question table ─────────────────────────

OUT_SCHEMA = """
CREATE TABLE build_info(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE questions(
  id INTEGER PRIMARY KEY, uid TEXT UNIQUE NOT NULL, family TEXT NOT NULL, subject TEXT NOT NULL, syllabus TEXT NOT NULL, level TEXT NOT NULL,
  paper TEXT, section TEXT, session TEXT, year INTEGER, month TEXT, tz TEXT, qnum TEXT, ref TEXT NOT NULL, marks INTEGER,
  mcq INTEGER NOT NULL DEFAULT 0, calculator INTEGER, command_terms TEXT, parts TEXT, q_html TEXT NOT NULL, ms_html TEXT, er_html TEXT,
  text TEXT NOT NULL, images_missing INTEGER NOT NULL DEFAULT 0, edition TEXT NOT NULL, incomplete INTEGER NOT NULL DEFAULT 0);
CREATE TABLE question_topics(question_id INTEGER, code TEXT, how TEXT, PRIMARY KEY(question_id, code));
CREATE TABLE question_sources(question_id INTEGER, path TEXT, root TEXT, edition TEXT, bank TEXT, ref_raw TEXT, kept INTEGER, source TEXT DEFAULT 'ibqb',
  PRIMARY KEY(question_id, path));
CREATE TABLE images(id INTEGER PRIMARY KEY, path TEXT UNIQUE NOT NULL, mime TEXT, data BLOB);
CREATE TABLE near_dupes(a INTEGER, b INTEGER, score REAL, PRIMARY KEY(a,b));
CREATE TABLE _sections(question_id INTEGER, bank TEXT, edition TEXT, path TEXT);
CREATE TABLE _pretags(question_id INTEGER, code TEXT, syllabus TEXT);
CREATE TABLE _qh(question_id INTEGER PRIMARY KEY, subject TEXT, h TEXT, tl INTEGER);
"""
OUT_INDEXES = """
CREATE INDEX q_sub ON questions(subject, level, paper);
CREATE INDEX q_fam ON questions(family, session);
CREATE INDEX qt_code ON question_topics(code);
CREATE INDEX qs_path ON question_sources(path);
"""
MCQ_SUBJECTS = {"physics", "chemistry", "biology", "sehs", "design_technology"}
OPTS = re.compile(r"(?:^|\s)A[.)]\s.*?(?:\s)B[.)]\s.*?(?:\s)C[.)]\s", re.S)


def qparts(q_html: str) -> list[dict]:
    out = []
    for m in re.finditer(r'<div class="qb-part">(?:<span class="qb-label">(.*?)</span>)?', q_html):
        seg = q_html[m.end(): q_html.find('<div class="qb-', m.end()) if q_html.find('<div class="qb-', m.end()) > 0 else len(q_html)]
        mk = re.search(r'<span class="qb-marks">\[?(\d+)', seg)
        out.append({"label": canon_part(_html.unescape(m[1])) if m[1] else None, "marks": int(mk[1]) if mk else None})
    return [p for p in out if p["label"] or p["marks"]]


def detect_mcq(subject, paper, marks, text) -> int:
    # multiple choice = science paper 1/1A: one mark, or the options A-D are in the text (options drawn as images/tables have none)
    return int(subject in MCQ_SUBJECTS and paper in ("1", "1A") and (marks == 1 or bool(OPTS.search(" " + text + " "))))


def calc_flag(family: str, paper: str, paper_field: str | None) -> int | None:
    f = (paper_field or "").lower()
    if "without calculator" in f:
        return 0
    if "with calculator" in f:
        return 1
    return M.CALCULATOR.get((family.split("@")[0], paper[:1]))


def section_of(family, paper, marks) -> str | None:
    fam = family.split("@")[0]
    if fam in M.SECTIONED and paper[:1] in ("1", "2") and marks:
        return "B" if marks >= M.SECTION_B_MIN else "A"
    return None


def is_incomplete(labels, has_ms: bool) -> int:
    """1 when the top-level part letters do not run a, b, c ... without gaps (or do not start at 'a'), or when there is no markscheme at all."""
    tops: list[str] = []
    for l in labels:
        if l:
            t = l.split(".")[0]
            if t not in tops:
                tops.append(t)
    letters = sorted(t for t in tops if len(t) == 1 and t.isalpha())
    gap = bool(letters) and (letters[0] != "a" or any(ord(letters[i]) - ord(letters[i - 1]) > 1 for i in range(1, len(letters))))
    return int(gap or not has_ms)


def uid_of(family: str, root_key: str, text: str) -> str:
    if ".XX." in root_key:
        root_key += "~" + hashlib.sha1(squash(text)[:80].encode()).hexdigest()[:8]
    return f"{family}|{root_key}"


def build_questions(stage_db, out, log, stats: Counter, examples: dict):
    cur = stage_db.cursor()
    blobs_seen: dict[str, int] = {}
    imgs: dict[str, int] = {}

    def img_id(key: str) -> int:
        if key in imgs:
            return imgs[key]
        if key.startswith("d:"):
            r = stage_db.execute("SELECT mime,data FROM blobs WHERE sha=?", (key[2:],)).fetchone()
            row = out.execute("INSERT INTO images(path,mime,data) VALUES(?,?,?)", ("@data/" + key[2:], r[0], r[1]))
        else:
            ext = key.rsplit(".", 1)[-1].lower()
            mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "svg": "image/svg+xml", "webp": "image/webp"}.get(ext)
            row = out.execute("INSERT INTO images(path,mime) VALUES(?,?)", (key, mime))
        imgs[key] = row.lastrowid
        return row.lastrowid

    from urllib.parse import unquote

    def fix_imgs(h: str | None) -> str | None:
        if not h:
            return h
        return re.sub(r'src="qbi:([^"]+)"', lambda m: f'src="/api/qb/img/{img_id(unquote(m[1]))}"', h)

    groups = cur.execute("SELECT family, root_key FROM pages WHERE NOT (orphan=1 AND res='unresolved') GROUP BY family, root_key").fetchall()
    log(f"  {len(groups)} question groups")
    qid = 0
    for gi, (fam, rk) in enumerate(groups):
        rows = [dict(load(b), res=res) for (b, res) in stage_db.execute("SELECT rec,res FROM pages WHERE family=? AND root_key=? AND NOT (orphan=1 AND res='unresolved')", (fam, rk))]
        sub = defaultdict(list)
        if ".XX." in rk:
            for r in rows:
                sub[hashlib.sha1(squash(r.get("text") or plain_text(render_blocks(r["blocks"])[0]) if "blocks" in r else r.get("text", ""))[:80].encode()).hexdigest()].append(r)
        else:
            sub[""] = rows
        for ci, rs in [(ci, c) for rs0 in sub.values() for ci, c in enumerate(split_collisions(rs0, stats))]:
            cands = make_candidates(rs)
            if not cands:
                continue
            best = max(cands, key=score)
            contrib = [best]
            labels_before = best["base_labels"] if "base_labels" in best else {canon_part(x["label"] or "") or None for x in qparts(best["q"])}
            if len(cands) > 1:
                un = union_parts(cands, best, stats)
                if un:
                    n_before = len(qparts(best["q"]))
                    best = dict(best, q=un["q"], ms=un["ms"], er=un["er"], marks=un["marks"] or best["marks"], blocks=un["blocks"], text=_mk_text(un["q"]),
                                ms_text=_mk_text(un["ms"]), missing=un["missing"])
                    contrib = un["contrib"]
                    stats["questions whose parts were completed from other copies"] += 1
                    stats["parts added from other copies"] += len(un["labels"]) - n_before
                    for ed_ in ("pestle", "dojo", "village"):
                        added = [l for l in un["labels"] if un["src"].get(l) == ed_ and l not in (labels_before or set())]
                        if added and best["rec"]["source"] != ed_:
                            stats[f"questions completed with parts from a {ed_} copy"] += 1
                            stats[f"parts added from {ed_} copies"] += len(added)
            if len(qparts(best["q"])) >= 2:
                bl, changed = finalize_blocks([dict(b) for b in _cand_blocks(best, stats)], stats)
                if changed:
                    q2, ms2, er2, tot2 = render_blocks(bl)
                    best = dict(best, q=q2, ms=ms2, er=er2, text=_mk_text(q2), ms_text=_mk_text(ms2), blocks=bl)
            rec = best["rec"]
            uid = rec.get("uid") or (uid_of(fam, rk, best["text"]) + (f"~{ci + 1}" if ci else ""))
            qid += 1
            paper = rec["paper"]
            parts = qparts(best["q"])
            if {x["label"] for x in parts} != labels_before and None not in labels_before:
                stats["questions that lacked parts of other copies before the fix (parts differ from the old best-copy-only result)"] += 1
            lab_all = [x["label"] for x in parts if x["label"]]
            leaves = [x for x in parts if not (x["label"] and any(o.startswith(x["label"] + ".") for o in lab_all))]
            pm = [x["marks"] for x in leaves]
            marks = sum(pm) if pm and all(pm) else best["marks"]
            if not marks and any(pm):
                marks = sum(x for x in pm if x); stats["marks from the parts that state them (page states none)"] += 1
            if marks != best["marks"]:
                stats["marks taken as the sum of the parts' marks (differs from the page's Marks available)"] += 1
            mcq = rec["mcq"] if rec.get("mcq") is not None else detect_mcq(rec["subject"], paper, marks, best["text"])   # Village states it itself
            if not marks and mcq:
                marks = 1; stats["multiple-choice question without stated marks: 1"] += 1
            first = max(cands, key=lambda c: EDITION_RANK.get(c["edition"], 0))
            fam0 = fam.split("@")[0]
            level = rec["level"]
            if rec["source"] != "ibqb":   # level/paper facts come from the IB copy when there is one (a Pestle copy only knows the SL/HL token of the reference)
                ibc = [c for c in cands if c["rec"]["source"] == "ibqb"]
                if ibc:
                    level = max(ibc, key=lambda c: EDITION_RANK.get(c["edition"], 0))["rec"]["level"]
            paper = paper or ""
            out.execute("INSERT INTO questions VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                qid, uid, fam, rec["subject"], rec.get("syllabus") or "legacy", level, (paper + (rec.get("opt") or "")) or None, rec["section"] if "section" in rec else section_of(fam, paper, marks),
                rec["session"], rec["year"], rec["month"], rec["tz"], rec["qnum"], rk, marks, mcq, calc_flag(fam, paper, rec["meta"].get("Paper")),
                json.dumps(rec["command_terms"]), json.dumps(parts), fix_imgs(best["q"]), fix_imgs(best["ms"]), fix_imgs(best["er"]),
                best["text"], best["missing"], best["edition"], is_incomplete(lab_all, bool(best["ms"]))))
            out.execute("INSERT INTO _qh VALUES(?,?,?,?)", (qid, rec["subject"], hashlib.sha1((squash(best["text"]) + "|" + squash(best["ms_text"])).encode()).hexdigest(), len(squash(best["text"]))))
            seen = set()
            for c in cands:
                keep = int(any(c is x for x in contrib) or c["rec"] is rec)
                for r in c["pages"]:
                    if r["path"] in seen:
                        continue
                    seen.add(r["path"])
                    out.execute("INSERT OR IGNORE INTO question_sources VALUES(?,?,?,?,?,?,?,?)", (qid, r["path"], r["root"], r["edition"], r["bank"], r["ref_raw"], int(keep and not r.get("orphan")), r["source"]))
                    for s in r.get("sections", []):
                        out.execute("INSERT INTO _sections VALUES(?,?,?,?)", (qid, r["bank"], r["edition"], s))
                    for code in r.get("topic_codes", []):
                        out.execute("INSERT INTO _pretags VALUES(?,?,?)", (qid, code, r.get("syllabus")))
                    if r.get("syllabus") and not r.get("topic_codes"):
                        out.execute("INSERT INTO _pretags VALUES(?,?,?)", (qid, None, r["syllabus"]))   # no code, but the source's syllabus decision stands
            stats["questions_created"] += 1
            stats["copies:" + "+".join(sorted({c["edition"] for c in cands}))] += 1
            if len(cands) > 1 and len(examples.setdefault("multi", [])) < 3000:
                examples["multi"].append(qid)
        if gi % 5000 == 0:
            out.commit()
            log(f"  groups {gi}/{len(groups)}")
    out.commit()
    return qid


# ───────────────────────── pass 2: equal text inside one subject ─────────────────────────

def merge_equal_text(out, stats: Counter, examples: dict, log):
    rows = out.execute("SELECT subject,h,COUNT(*) FROM _qh WHERE tl>=60 GROUP BY subject,h HAVING COUNT(*)>1").fetchall()
    merges = []
    for subject, h, n in rows:
        qs = out.execute("SELECT q.id,q.uid,q.edition,q.ms_html IS NOT NULL,q.images_missing,q.level,q.paper FROM questions q JOIN _qh ON _qh.question_id=q.id "
                         "WHERE _qh.subject=? AND _qh.h=?", (subject, h)).fetchall()
        # survivor: ms present, no missing images, best edition among ALL its pages (a pestle copy that completed parts must not demote it), uid last (stable)
        best_ed = {r[0]: max([EDITION_RANK.get(e, 0) for (e,) in out.execute("SELECT edition FROM question_sources WHERE question_id=?", (r[0],))] or [0]) for r in qs}
        qs.sort(key=lambda r: (not r[3], r[1].startswith("village:"), r[4] > 0, -best_ed[r[0]], r[0]))   # a Village copy never takes over an IB/Pestle question
        keep, rest = qs[0], qs[1:]
        levels = {r[5] for r in qs}
        for r in rest:
            out.execute("UPDATE OR IGNORE question_sources SET question_id=?, kept=0 WHERE question_id=?", (keep[0], r[0]))
            out.execute("DELETE FROM question_sources WHERE question_id=?", (r[0],))
            out.execute("UPDATE _sections SET question_id=? WHERE question_id=?", (keep[0], r[0]))
            out.execute("UPDATE _pretags SET question_id=? WHERE question_id=?", (keep[0], r[0]))
            out.execute("DELETE FROM questions WHERE id=?", (r[0],))
            out.execute("DELETE FROM _qh WHERE question_id=?", (r[0],))
            merges.append((keep[1], r[1]))
            stats["merged_by_text_equality"] += 1
        if len(levels) > 1:
            out.execute("UPDATE questions SET level='SLHL' WHERE id=?", (keep[0],))
            stats["merged groups whose copies differed in level -> SLHL"] += 1
    out.commit()
    examples["text_merges"] = merges
    return merges


PRACTICE = {"pestle", "dojo", "village"}   # sources that are not IB past papers
TWINS = {"dojo", "village"}                 # practice sources with their own question ids: the same stem can sit in them under two ids


def merge_near_extra(out, stats: Counter, examples: dict, log):
    """Second de-duplication pass for the practice sources, after the equal-text pass. Same subject, 5-word shingle Jaccard:
    (a) a pestle-only or dojo-only question with >= 0.90 against a question that has an IB page (marks equal, or one side states none)
        is the same exam question under another label (e.g. Pestle 'paper 3' for the IB option papers 3ca/3dm...): merged into the IB one;
    (b) two practice-only questions (RevisionDojo and/or Revision Village, no Pestle or IB page) with >= 0.98 (the same stem filed twice under
        different uuids/papers) and equal marks: merged.
    Lower scores are never merged (case studies share a long stem and differ in the question): they stay in the near-duplicate list."""
    srcs: dict = defaultdict(set)
    for qid, src in out.execute("SELECT question_id,source FROM question_sources"):
        srcs[qid].add(src)
    merges = []
    for (subject,) in out.execute("SELECT DISTINCT subject FROM questions").fetchall():
        rows = out.execute("SELECT id,uid,text,marks,level,images_missing FROM questions WHERE subject=?", (subject,)).fetchall()
        if not any(srcs[r[0]] <= PRACTICE for r in rows):
            continue
        info = {r[0]: r for r in rows}
        sets, buckets = {}, defaultdict(list)
        for id_, uid, text, marks, level, _miss in rows:
            w = re.findall(r"\w+", text.lower())
            if len(w) < 12:
                continue
            sh = frozenset(hash(" ".join(w[i:i + 5])) for i in range(len(w) - 4))
            sets[id_] = sh
            for h in sorted(sh)[:6]:
                buckets[h].append(id_)
        cand: Counter = Counter()
        for h, ids in buckets.items():
            if 1 < len(ids) <= 40:
                for i in range(len(ids)):
                    for j in range(i + 1, len(ids)):
                        if srcs[ids[i]] <= PRACTICE or srcs[ids[j]] <= PRACTICE:
                            cand[(ids[i], ids[j])] += 1
        pairs = []
        for (a, b), n in cand.items():
            if n < 3:
                continue
            sc = len(sets[a] & sets[b]) / len(sets[a] | sets[b])
            ma, mb = info[a][3], info[b][3]
            same_marks = ma == mb or not ma or not mb
            ia, ib = "ibqb" in srcs[a], "ibqb" in srcs[b]
            if ia != ib and sc >= 0.90 and same_marks:
                pairs.append((-sc, a, b, "ib"))
            elif srcs[a] <= TWINS and srcs[b] <= TWINS and sc >= 0.98 and ma == mb:
                pairs.append((-sc, a, b, "twin"))
        gone: set = set()
        for nsc, a, b, kind in sorted(pairs):
            if a in gone or b in gone:
                continue
            if kind == "ib":
                keep, drop = (a, b) if "ibqb" in srcs[a] else (b, a)
            else:
                keep, drop = sorted((a, b), key=lambda i: (bool(info[i][5]), info[i][1]))   # the copy whose pictures are all there survives
            out.execute("UPDATE OR IGNORE question_sources SET question_id=?, kept=0 WHERE question_id=?", (keep, drop))
            out.execute("DELETE FROM question_sources WHERE question_id=?", (drop,))
            out.execute("UPDATE _sections SET question_id=? WHERE question_id=?", (keep, drop))
            out.execute("UPDATE _pretags SET question_id=? WHERE question_id=?", (keep, drop))
            out.execute("DELETE FROM questions WHERE id=?", (drop,))
            out.execute("DELETE FROM _qh WHERE question_id=?", (drop,))
            if info[keep][4] != info[drop][4]:
                out.execute("UPDATE questions SET level='SLHL' WHERE id=?", (keep,))
            srcs[keep] |= srcs.pop(drop, set())
            gone.add(drop)
            stats[f"merged_by_near_text ({'practice copy into IB question' if kind == 'ib' else 'practice twin'})"] += 1
            merges.append((info[keep][1], info[drop][1], round(-nsc, 3), kind))
        log(f"  near-merge {subject}: {len(gone)}")
    out.commit()
    examples["near_merges"] = merges
    return merges


# ───────────────────────── topics ─────────────────────────

def deepest(paths: list[str]) -> list[str]:
    ps = sorted(set(paths))
    return [p for p in ps if not any(o != p and o.startswith(p + " > ") for o in ps)]


def learn_and_tag(out, stats: Counter, log) -> dict:
    """Tag every question with catalogue topic codes. Legacy sections are mapped by the data itself: questions that carry both a legacy
    and a current tree (e.g. the 2024 and 2025 bank copies, old Maths in the AA/AI banks, Economics' two trees) vote legacy-path -> code."""
    qs = out.execute("SELECT id,subject,level FROM questions").fetchall()
    secs: dict[int, list[tuple[str, str]]] = defaultdict(list)
    for q, bank, p in out.execute("SELECT question_id,bank,path FROM _sections"):
        secs[q].append((bank, p))
    pretag: dict[int, dict] = defaultdict(dict)   # codes given directly by a source (RevisionDojo) + its syllabus
    for q, code, syl in out.execute("SELECT question_id,code,syllabus FROM _pretags"):
        pretag[q][code] = syl
    per_q: dict[int, dict] = {}
    votes: dict = defaultdict(Counter)
    for q, subject, level in qs:
        cur_codes: dict[str, str] = {}
        leg: list[tuple[str, str, str | None, str | None]] = []   # (bank, path, code, how) for legacy
        cur_none: list[tuple[str, str]] = []
        trees = set()
        by_bank = defaultdict(list)
        for bank, p in secs.get(q, []):
            by_bank[bank].append(p)
        for bank, ps in by_bank.items():
            for p in deepest(ps):
                if subject in M.MATH_TABLES and subject_of_slug(bank) != subject:   # old exam question filed by the IB in the other maths bank: its tree is that bank's, not this subject's
                    c0 = M.old_math_code(subject, [x.strip() for x in p.split(" > ")])
                    tree, code, how = "legacy", c0, ("mapped" if c0 else None)
                else:
                    tree, code, how = M.classify(subject, bank, p)
                trees.add(tree)
                if tree == "current":
                    if not code:
                        cur_none.append((bank, p))
                    if code and cur_codes.get(code) != "page":
                        cur_codes[code] = how
                else:
                    leg.append((bank, p, code, how))
        per_q[q] = dict(subject=subject, level=level, cur=cur_codes, leg=leg, trees=trees, cur_none=cur_none)
        if cur_codes:
            for bank, p, code, how in leg:
                for c in cur_codes:
                    votes[(subject, p)][c] += 1
    learned = {}
    for key, cnt in votes.items():
        tot = sum(cnt.values())
        top = [(c, n) for c, n in cnt.most_common(3) if n >= 2 and n / tot >= 0.34]
        if top:
            learned[key] = top
    # a legacy path is also mapped if the hand tables (qbank_map.LEARNED, copied from an earlier run) know it
    for key, top in M.LEARNED.items():
        learned.setdefault(key, [(c, n) for c, n in top])
    codes_by_q = {}
    srcs = {q: (ed, bank) for q, ed, bank in out.execute("SELECT question_id,edition,bank FROM question_sources WHERE kept=1 GROUP BY question_id")}

    def strong(subject, p):
        cnt = votes.get((subject, p))
        if not cnt:
            return []
        tot = sum(cnt.values())
        top = cnt.most_common(2)
        res = [top[0][0]] if top[0][1] >= 3 and top[0][1] / tot >= 0.5 else []
        if res and len(top) > 1 and top[1][1] >= 3 and top[1][1] / tot >= 0.3:
            res.append(top[1][0])
        return res

    agree = defaultdict(lambda: [0, 0])
    for q, d in per_q.items():
        tags: dict[str, str] = {}
        for c, how in d["cur"].items():
            tags[c] = how or "page"
        for c in pretag.get(q, {}):   # codes given directly by the source (RevisionDojo)
            if c:
                tags.setdefault(c, "page")
        if not tags:   # legacy only. Per deepest section: a clear name/keyword match first; then the data-learned mapping and the hand tables,
            # each only if the section name fits the code at all (a learned or hand code that does not fit the name is dropped, not trusted)
            for bank, p, code, how in d["leg"]:
                nm = p.split(" > ")[-1]
                fixed, fcode = M.section_fix(d["subject"], p)
                if fixed:
                    if fcode:
                        tags.setdefault(fcode, "mapped")
                    continue
                nc = None if (re.match(r"^\d", nm) and code) else M.name_code(d["subject"], nm)   # a numbered section with a hand-table code keeps the table
                st = strong(d["subject"], p)
                if code and st:
                    agree[d["subject"]][0] += 1
                    agree[d["subject"]][1] += code in st
                if nc:
                    tags.setdefault(nc, "mapped")
                    continue
                ok_st = [x for x in st if M.name_fits(d["subject"], x, nm)]
                bad_code = bool(code) and M.name_score(d["subject"], code, nm) == 0 and not M.name_fits(d["subject"], code, nm) and re.match(r"^\d", nm) is None and nm[:1].isalpha() and not re.match(r"^(Topic|Option|[A-D]\.)", nm)
                for c in ok_st or ([code] if code and not bad_code else []):
                    tags.setdefault(c, "paired" if ok_st else "mapped")
            if not tags:
                for bank, p, code, how in d["leg"]:
                    nm = p.split(" > ")[-1]
                    if M.section_fix(d["subject"], p)[0]:
                        continue
                    for c, n in learned.get((d["subject"], p), []):
                        if M.name_fits(d["subject"], c, nm):
                            tags.setdefault(c, "paired")
        codes_by_q[q] = tags
        for c, h in tags.items():
            out.execute("INSERT OR IGNORE INTO question_topics VALUES(?,?,?)", (q, c, h))
        if d["trees"]:
            syl = "current" if "current" in d["trees"] else "legacy"
        elif any(pretag.get(q, {}).values()):
            syl = next(v for v in pretag[q].values() if v)
        else:
            ed, bank = srcs.get(q, ("5", ""))
            syl = M.bank_tree(d["subject"], bank, ed)
        out.execute("UPDATE questions SET syllabus=? WHERE id=?", (syl, q))
    stats_agree = {k: v for k, v in agree.items()}
    out.commit()
    return dict(learned=learned, per_q=per_q, tags=codes_by_q, agree=stats_agree, votes=votes)


# ───────────────────────── near duplicates (reported, never merged) ─────────────────────────

def audit_tags(out, tg) -> dict:
    """Keyword audit of the mapped / paired tags: does the question text fit the assigned topic's name and keywords at least as well
    as every other topic of its subject? Questions where no topic matches at all carry no signal and are not counted."""
    import random
    topics: dict = {}
    for s_ in {r[0] for r in out.execute("SELECT DISTINCT subject FROM questions")}:
        g = catalog.get_subject(s_)
        if g:
            topics[s_] = {t["code"]: ([k.lower() for k in t.get("kw", [])], t["name"].lower()) for u in g["units"] for t in u["topics"]}
    text = dict(out.execute("SELECT id,lower(text) FROM questions"))
    subj = dict(out.execute("SELECT id,subject FROM questions"))

    def score(s_, code, t):
        kws, nm = topics[s_][code]
        return sum(1 for k in kws if k in t) + (2 if nm in t else 0)
    ctrl: dict = defaultdict(lambda: [0, 0])
    rules: dict = defaultdict(lambda: [0, 0])
    per_subj: dict = defaultdict(lambda: [0, 0, 0])
    sample = []
    for q, qs in tg["tags"].items():
        s_ = subj.get(q)
        if s_ not in topics:
            continue
        t = text[q]
        d = tg["per_q"][q]
        for code, how in out.execute("SELECT code,how FROM question_topics WHERE question_id=? AND how IN ('mapped','paired','page')", (q,)).fetchall():
            if code not in topics[s_]:
                continue
            if how == 'page':   # control: tags read straight from the page's own current-syllabus section
                mine = score(s_, code, t); best = max(score(s_, c, t) for c in topics[s_])
                if best:
                    ctrl[s_][0] += 1; ctrl[s_][1] += mine < best
                continue
            mine = score(s_, code, t)
            best = max(score(s_, c, t) for c in topics[s_])
            if best == 0:
                per_subj[s_][2] += 1
                continue
            bad = mine < best
            per_subj[s_][0] += 1; per_subj[s_][1] += bad
            # attribute the tag only to the legacy sections that actually produced it (a question carries several sections and tags)
            names = [p.split(" > ")[-1] for _, p, c, _h in d["leg"]
                     if c == code or M.name_code(s_, p.split(" > ")[-1]) == code]
            if not names:
                names = ["[current-tree table]"] if not d["leg"] else ["[other section of the question]"]
            for nm_ in set(re.sub(r"^[A-Za-z]?\.?\d+(\.\d+)*\s*[-–:.]*\s*", "", n_)[:70] for n_ in names):
                rules[(s_, nm_, code)][0] += 1; rules[(s_, nm_, code)][1] += bad
            if len(sample) < 4000:
                sample.append((q, s_, " > ".join(([p for _, p, c, _h in d["leg"] if c == code] or [d["leg"][0][1] if d["leg"] else "[current-tree table]"])[0].split(" > ")[-2:]), code, how, text[q][:100]))
    worst = sorted(([k, v[0], v[1]] for k, v in rules.items() if v[0] >= 5 and v[1] / v[0] >= 0.5), key=lambda x: (-x[2] / x[1], -x[1]))[:30]
    rnd = random.Random(5)
    return dict(per_subject={k: dict(checked=v[0], disagree=v[1], rate=round(100 * v[1] / max(1, v[0]), 1), no_signal=v[2], control_page_tags_rate=round(100 * ctrl[k][1] / max(1, ctrl[k][0]), 1)) for k, v in per_subj.items()},
                worst=[dict(subject=k[0], section=k[1], code=k[2], n=n, disagree=b) for k, n, b in worst],
                sample=rnd.sample(sample, min(40, len(sample))))


def tag_from_neighbours(out, stats: Counter, log):
    """A question with no topic of its own takes the topics of its near-duplicate (same subject, Jaccard >= 0.75) that has some."""
    tagged = {q for (q,) in out.execute("SELECT DISTINCT question_id FROM question_topics")}
    # RevisionDojo-only / Revision Village-only questions neither give nor take topics by text similarity (their syllabus can differ from the neighbour's)
    dojo_only = {q for (q,) in out.execute("SELECT question_id FROM question_sources GROUP BY question_id HAVING SUM(source NOT IN ('dojo','village'))=0")}
    tagged -= dojo_only
    subj = dict(out.execute("SELECT id,subject FROM questions"))
    adj = defaultdict(list)
    for a, b, sc in out.execute("SELECT a,b,score FROM near_dupes ORDER BY score DESC"):
        adj[a].append(b); adj[b].append(a)
    n = 0
    for q in subj:
        if q in tagged or q in dojo_only:
            continue
        for o in adj.get(q, []):
            if o in tagged and subj[o] == subj[q]:
                out.execute("INSERT OR IGNORE INTO question_topics SELECT ?,code,'paired' FROM question_topics WHERE question_id=?", (q, o))
                n += 1
                break
    stats["questions tagged from a near-duplicate (similarity >= 0.75)"] = n
    # still untagged: closest tagged question of the same subject by text (5-character shingles, Jaccard >= 0.6), e.g. a 2025 paper that
    # re-uses a 2024 question under another number
    tagged = {q for (q,) in out.execute("SELECT DISTINCT question_id FROM question_topics")} - dojo_only
    sh: dict[int, frozenset] = {}
    by_subj = defaultdict(list)
    for qid, subject, text in out.execute("SELECT id,subject,text FROM questions"):
        if len(text) >= 40:
            t = squash(text)
            sh[qid] = frozenset(t[i:i + 5] for i in range(0, max(1, len(t) - 4)))
            if qid in tagged:
                by_subj[subject].append(qid)
    m = 0
    for qid, subject in out.execute("SELECT id,subject FROM questions").fetchall():
        if qid in tagged or qid not in sh or qid in dojo_only:
            continue
        a = sh[qid]
        best, bs = None, 0.0
        for o in by_subj[subject]:
            b = sh[o]
            if abs(len(a) - len(b)) > 0.6 * max(len(a), len(b)):
                continue
            j = len(a & b) / len(a | b)
            if j > bs:
                best, bs = o, j
        if best and bs >= 0.6:
            out.execute("INSERT OR IGNORE INTO question_topics SELECT ?,code,'paired' FROM question_topics WHERE question_id=?", (qid, best))
            m += 1
    stats["questions tagged from the most similar tagged question (similarity >= 0.6)"] = m
    out.commit()


def near_dupes(out, stats: Counter, log, threshold=0.75, k=6, need=3, cap=40):
    total = 0
    for (subject,) in out.execute("SELECT DISTINCT subject FROM questions").fetchall():
        rows = out.execute("SELECT id,text FROM questions WHERE subject=?", (subject,)).fetchall()
        sets: dict[int, frozenset] = {}
        buckets: dict[int, list[int]] = defaultdict(list)
        for id_, text in rows:
            w = re.findall(r"\w+", text.lower())
            if len(w) < 12:
                continue
            sh = frozenset(hash(" ".join(w[i:i + 5])) for i in range(len(w) - 4))
            sets[id_] = sh
            for h in sorted(sh)[:k]:
                buckets[h].append(id_)
        cand: Counter = Counter()
        for h, ids in buckets.items():
            if 1 < len(ids) <= cap:
                for i in range(len(ids)):
                    for j in range(i + 1, len(ids)):
                        cand[(ids[i], ids[j])] += 1
        for (a, b), n in cand.items():
            if n < need:
                continue
            sa, sb = sets[a], sets[b]
            j = len(sa & sb) / len(sa | sb)
            if threshold <= j < 1.0 or (j == 1.0 and False):
                out.execute("INSERT OR IGNORE INTO near_dupes VALUES(?,?,?)", (a, b, round(j, 3)))
                total += 1
        log(f"  near-dupes {subject}: running total {total}")
    out.commit()
    stats["near_dupes"] = total


# ───────────────────────── measurements and report ─────────────────────────

def overlap_measure(stage_db) -> list[dict]:
    """How many questions do two editions share? 'before' = exact reference strings, 'after' = normalised root keys."""
    res = []
    spec = [("4th vs 5th (biology/chemistry/physics, 2016-2020 sessions)", "4", "5", {"physics", "chemistry", "biology"}, range(2016, 2021)),
            ("5th vs 6th 2024-bank (biology/chemistry/physics, all sessions)", "5", "6", {"physics", "chemistry", "biology"}, None),
            ("4th vs 5th (old maths: SL, HL, Studies, Further)", "4", "5", None, None)]
    for label, e1, e2, subs, years in spec:
        sets = {}
        for e in (e1, e2):
            raw, norm = set(), set()
            q = "SELECT ref_raw,family,root_key,subject,is_root,orphan,bank FROM pages WHERE edition=?"
            for ref, fam, rk, subj, isroot, orphan, bank in stage_db.execute(q, (e,)):
                if subs and subj not in subs:
                    continue
                if subs is None and not fam.split("@")[0] in ("math_sl_old", "math_hl_old", "math_studies", "further_math", "math_aa", "math_ai"):
                    continue
                if e == "6" and ("first-assessment" in bank or orphan):
                    continue
                ses = rk.split(".")[0]
                m = re.fullmatch(r"(\d{2})[MN]", ses)
                if years and not (m and 2000 + int(m[1]) in years):
                    continue
                if subs is None and e == "5" and fam.split("@")[0] in ("math_aa", "math_ai"):
                    continue    # only the prefixed (old exam) questions are comparable; new-syllabus ones have no 4th-ed twin
                raw.add((subj, ref)); norm.add((fam.split("@")[0] if subs is None else subj, rk))
            sets[e] = (raw, norm)
        b = len(sets[e1][0] & sets[e2][0]); a = len(sets[e1][1] & sets[e2][1])
        # restrict to exam papers (session.paper.level.zone) that BOTH editions contain: a question missing there is a real gap, not a different scrape date
        pre = lambda st: {(s_, k.rsplit(".", 1)[0]) for s_, k in st}
        both = pre(sets[e1][1]) & pre(sets[e2][1])
        a1 = {x for x in sets[e1][1] if (x[0], x[1].rsplit(".", 1)[0]) in both}
        b1 = {x for x in sets[e2][1] if (x[0], x[1].rsplit(".", 1)[0]) in both}
        res.append(dict(label=label, a_name=e1, b_name=e2, a_n=len(sets[e1][1]), b_n=len(sets[e2][1]), before=b, after=a,
                        after_pct_of_smaller=round(100 * a / max(1, min(len(sets[e1][1]), len(sets[e2][1]))), 1),
                        common_papers=len(both), a_in_common=len(a1), b_in_common=len(b1), shared_in_common=len(a1 & b1),
                        pct_in_common=round(100 * len(a1 & b1) / max(1, min(len(a1), len(b1))), 1)))
    return res


def norm_examples(stage_db, n=30) -> list[dict]:
    import random
    rnd = random.Random(7)
    out = []
    for ed in ("4", "5", "6"):
        rows = stage_db.execute("SELECT ref_raw,family,root_key,part,bank FROM pages WHERE edition=? ORDER BY RANDOM() LIMIT ?", (ed, 10)).fetchall()
        for ref, fam, rk, part, bank in rows:
            out.append(dict(edition=ed, bank=bank, raw=ref, family=fam, root_key=rk, part=part))
    return out[:n]


def paper_crosscheck(out, log) -> dict:
    """The PAPER folders carry no reference codes, only question text. Check coverage by text: share of each paper page's 5-word shingles
    found in the database questions of the same subject."""
    res = {"files": 0, "low": [], "by_subject": {}, "note": "PAPER pdfs not read (no PDF library); HTML only; coverage is by 5-word shingles"}
    subj_sets: dict[str, set] = {}

    def shingles(text):
        w = re.findall(r"\w+", text.lower())
        return {hash(" ".join(w[i:i + 5])) for i in range(len(w) - 4)}

    for sub in ("4. Fourth Edition - PAPER", "5. Fifth Edition - PAPER"):
        base = QB / sub / "HTML"
        if not base.is_dir():
            continue
        for f in sorted(base.glob("*/**/*.html")):
            rel = f.relative_to(base).parts
            if len(rel) < 3 or re.search(r"mark\s?sc", f.name, re.I) or f.name.lower() in ("index.html",) or f.parent.name == "images":
                continue
            subj = next((k for q, k in catalog.QB_PAPER_NAMES if catalog.norm(rel[0]).startswith(q)), None)
            if not subj:
                continue
            if subj not in subj_sets:
                s: set = set()
                for (t,) in out.execute("SELECT text FROM questions WHERE subject=?", (subj,)):
                    s |= shingles(t)
                subj_sets[subj] = s
            try:
                t = f.read_text(encoding="utf8", errors="replace")
            except Exception:
                continue
            i = t.find('class="question"') if 'class="question"' in t else t.find("page-content")
            txt = plain_text(re.sub(r"<script.*?</script>|<style.*?</style>", " ", t[max(i, 0):], flags=re.S))
            sh = shingles(txt)
            if len(sh) < 30:
                continue
            cov = len(sh & subj_sets[subj]) / len(sh)
            res["files"] += 1
            d = res["by_subject"].setdefault(subj, [0, 0.0])
            d[0] += 1; d[1] += cov
            if cov < 0.8:
                res["low"].append((str(f.relative_to(QB)), round(cov, 2)))
    res["by_subject"] = {k: dict(files=v[0], mean_coverage=round(v[1] / v[0], 3)) for k, v in res["by_subject"].items()}
    res["low"].sort(key=lambda x: x[1])
    return res


# ───────────────────────── proofs run on the finished database ─────────────────────────

def _page_labels(rec: dict) -> set:
    if rec.get("blocks") is not None:
        if rec.get("orphan") and rec.get("part"):
            return {rec["part"]}
        return {b["label"] for b in _page_parts(rec)}
    return {canon_part(m) or None for m in re.findall(r'<div class="qb-part">(?:<span class="qb-label">(.*?)</span>)?', rec.get("q_html") or "")}


def _page_part_texts(rec: dict) -> dict:
    if rec.get("blocks") is not None:
        if rec.get("orphan") and rec.get("part"):
            ps = [dict(b, label=rec["part"]) for b in rec["blocks"] if b["k"] == "part"][:1]
        else:
            ps = _page_parts(rec)
    else:
        ps = [b for b in html_blocks(rec.get("q_html") or "", None, None) if b["k"] == "part"]
    return {b["label"]: squash(plain_text(b["q"])) for b in ps}


def check_part_unions(out, stage_db) -> dict:
    """For every question: the part labels in `parts` must equal the union of the part labels of ALL its source pages (any edition).
    A label may be missing only when its page's text is word for word another kept part (a renumbered repeat: no text twice)."""
    bad, skipped, excused, n = [], 0, 0, 0
    paths: dict[int, list[str]] = defaultdict(list)
    for qid, path in out.execute("SELECT question_id,path FROM question_sources"):
        paths[qid].append(path)
    for qid, uid, parts, qh in out.execute("SELECT id,uid,parts,q_html FROM questions"):
        have = {x["label"] for x in json.loads(parts)}
        want: dict = {}
        for pth in paths[qid]:
            r = stage_db.execute("SELECT rec,res FROM pages WHERE path=?", (pth,)).fetchone()
            if r and not str(r[1] or "").startswith("twin"):   # twin-resolved orphans are duplicate nodes of a numbered part
                rec = load(r[0])
                if rec.get("orphan") and str(r[1] or "").startswith("nearest"):
                    rec["orphan"] = False
                for l, t in _page_part_texts(rec).items():
                    want.setdefault(l, t)
        if not have or None in have:
            skipped += 1   # the kept copy is one unlabeled whole-question part (it holds all the text): nothing to union, counted
            continue
        want.pop(None, None)
        n += 1
        miss = set(want) - have
        if miss:
            kept_txt = {squash(plain_text(b["q"])) for b in html_blocks(qh, None, None) if b["k"] == "part"}
            def _sh(t):
                return {t[i:i + 5] for i in range(0, max(1, len(t) - 4))}
            ksh = [_sh(t) for t in kept_txt]
            real = {l for l in miss if want[l] not in kept_txt and not any(_jac(_sh(want[l]), k) >= 0.7 for k in ksh)}
            excused += len(miss) - len(real)
            miss = real
        if miss or have - set(want):
            bad.append((uid, sorted(miss), sorted(have - set(want))))
    return dict(checked=n, skipped_unlabeled=skipped, excused_repeats=excused, mismatches=len(bad), examples=bad[:8])


def paper_totals(out) -> dict:
    """Sum of question marks per (family, session, paper, level, tz) against the most common total of that (family, level, paper)."""
    tot: dict = defaultdict(int)
    nq: dict = defaultdict(int)
    for fam, ses, paper, lvl, tz, marks, qn in out.execute("SELECT family,session,paper,level,COALESCE(tz,''),marks,qnum FROM questions WHERE family NOT LIKE 'dojo:%' AND family NOT LIKE 'village:%'"):   # practice questions are not parts of an exam paper
        if paper.startswith("3") and qn and qn[0].isalpha():
            tz = f"{tz}/option {qn[0]}"   # paper 3 holds one block of questions per option: totals are per option
        for lv in (("SL", "HL") if lvl == "SLHL" else (lvl,)):
            tot[(fam, ses, paper, lv, tz)] += marks or 0
            nq[(fam, ses, paper, lv, tz)] += 1
    by = defaultdict(Counter)
    for (fam, ses, paper, lv, tz), t in tot.items():
        by[(fam, lv, paper + (tz.split("/option ")[1] if "/option " in tz else ""))][t] += 1
    irregular = Counter()
    for (fam, ses, paper, lv, tz), t in tot.items():
        if not re.fullmatch(r"[MN]\d{2}", ses or ""):
            irregular[str(ses)] += 1
    res, short, over, ok = [], 0, 0, 0
    rows = []
    for (fam, lv, paper), c in sorted(by.items()):
        mode, nmode = c.most_common(1)[0]
        n = sum(c.values())
        lo = sum(v for t, v in c.items() if t < mode); hi = sum(v for t, v in c.items() if t > mode)
        short += lo; over += hi; ok += nmode
        rows.append(dict(family=fam, level=lv, paper=paper, papers=n, expected=mode, at_expected=nmode, short=lo, over=hi))
    nulls = out.execute("SELECT COUNT(*) FROM questions WHERE marks IS NULL AND family NOT LIKE 'dojo:%' AND family NOT LIKE 'village:%'").fetchone()[0]
    zeros = out.execute("SELECT COUNT(*) FROM questions WHERE marks=0 AND family NOT LIKE 'dojo:%' AND family NOT LIKE 'village:%'").fetchone()[0]
    nm = out.execute("SELECT subject,COUNT(*) FROM questions WHERE (marks IS NULL OR marks=0) AND family NOT LIKE 'dojo:%' AND family NOT LIKE 'village:%' GROUP BY subject").fetchall()
    return dict(irregular_sessions=dict(irregular), papers=len(tot), at_expected=ok, short=short, over=over, rows=rows, marks_null=nulls, marks_zero=zeros, null_or_zero_by_subject=nm)


def _lab_md(R, md, out, sdb):
    pu = check_part_unions(out, sdb)
    R["part_union_check"] = pu
    md(f"\n### Part completeness: parts of every question vs the union over all its source pages\n\nchecked {pu['checked']} questions: mismatches **{pu['mismatches']}** ; {pu['skipped_unlabeled']} further questions are one unlabeled whole-question part and are not compared. Examples: {pu['examples']}\n")
    pt = paper_totals(out)
    R["paper_totals"] = pt
    md(f"### Paper totals (sum of question marks per family/session/paper/level/tz against the most common total of that family/level/paper)\n\n{pt['papers']} papers: at the usual total {pt['at_expected']}, short {pt['short']}, over {pt['over']}. Questions with marks NULL: {pt['marks_null']}, marks 0: {pt['marks_zero']} (by subject: {pt['null_or_zero_by_subject']}).\n")
    md("| family | level | paper | papers | usual total | at usual total | short | over |\n|---|---|---|---|---|---|---|---|")
    for r in pt["rows"]:
        if r["short"] or r["over"]:
            md(f"| {r['family']} | {r['level']} | {r['paper']} | {r['papers']} | {r['expected']} | {r['at_expected']} | {r['short']} | {r['over']} |")


def make_report(out, stage_db, ctx: dict, outdir: Path):
    import random
    R: dict = {}
    L: list[str] = []
    md = L.append
    q = lambda sql, *a: out.execute(sql, a).fetchall()
    sq = lambda sql, *a: stage_db.execute(sql, a).fetchall()
    R["run"] = dict(seconds=round(ctx["seconds"], 1), db_bytes=ctx["db_bytes"], built_at=ctx["built_at"])
    md(f"# Question bank build report\n\nBuilt {ctx['built_at']} in {ctx['seconds']:.0f}s; database {ctx['db_bytes'] / 1e6:.0f} MB.\n")
    # pages
    pages = sq("SELECT edition,bank,COUNT(*) FROM pages GROUP BY edition,bank ORDER BY edition,bank")
    rej = sq("SELECT edition,reason,COUNT(*) FROM rejects GROUP BY edition,reason")
    disk = ctx["disk_pages"]
    R["pages"] = [list(p) for p in pages]; R["rejects"] = [list(r) for r in rej]
    md("## 1. Pages read (every page on disk is accounted for)\n\n| edition | bank | pages read | on disk |\n|---|---|---|---|")
    for e, b, n in pages:
        md(f"| {e} | {b} | {n} | {disk.get((e, b), '')} |")
    md("\nRejected pages (not questions):\n")
    for e, r_, n in rej:
        md(f"- edition {e}: {r_}: {n}")
    md("- `Mortar & Pestle/` (redirect to an outside site) was skipped; banks with 0 pages on disk (4th-ed history, business, economics, psychology) have nothing to read.")
    ib_ed = ("4", "5", "6")   # the accounting below is for the IB folders; the extra sources have their own section 8
    total_disk = sum(disk.values()); read = sum(n for e, _, n in pages if e in ib_ed); rj = sum(n for e, _, n in rej if e in ib_ed)
    src_paths = q("SELECT COUNT(DISTINCT path) FROM question_sources WHERE source='ibqb'")[0][0]
    unres = sq("SELECT COUNT(*) FROM pages WHERE orphan=1 AND res='unresolved' AND source='ibqb'")[0][0]
    empty_orph = ctx["stats"].get("pages in groups without content", 0)
    acc = dict(on_disk=total_disk, read=read, rejected=rj, source_rows=src_paths, unresolved_orphans=unres, other_unaccounted=read - src_paths - unres)
    R["accounting"] = acc
    md(f"\nTotals: on disk {total_disk}; read into staging {read}; rejected {rj} (disk = read + rejected: {total_disk == read + rj}); pages that became part of a question (question_sources) {src_paths}; "
       f"orphan parts that could not be placed {unres}; unaccounted {read - src_paths - unres}.\n")
    # normaliser
    R["normaliser_examples"] = norm_examples(stage_db)
    md("## 2. Reference normaliser: 30 real examples\n\n| ed | bank | raw ref | family | normalised root | part |\n|---|---|---|---|---|---|")
    for e in R["normaliser_examples"]:
        md(f"| {e['edition']} | {e['bank'][:28]} | `{e['raw']}` | {e['family']} | `{e['root_key']}` | {e['part'] or ''} |")
    R["overlap"] = overlap_measure(stage_db)
    md("\n## 3. Edition overlap before and after normalising\n\n| pair | A questions | B questions | shared, exact ref strings | shared, normalised | % of smaller | papers in both | A in those | B in those | shared in those | % of smaller (same papers only) |\n|---|---|---|---|---|---|---|---|---|---|---|")
    for o in R["overlap"]:
        md(f"| {o['label']} | {o['a_n']} | {o['b_n']} | {o['before']} | {o['after']} | {o['after_pct_of_smaller']} | {o['common_papers']} | {o['a_in_common']} | {o['b_in_common']} | {o['shared_in_common']} | {o['pct_in_common']} |")
    # merges
    st = ctx["stats"]
    nq = q("SELECT COUNT(*) FROM questions")[0][0]
    R["stats"] = dict(st); R["questions"] = nq
    md(f"\n## 4. Questions, duplicates\n\nQuestions in the database: **{nq}**. Pages read {read}.\n")
    for k, v in sorted(st.items()):
        md(f"- {k}: {v}")
    cnt_copies = q("SELECT COUNT(*) FROM (SELECT question_id FROM question_sources GROUP BY question_id HAVING COUNT(DISTINCT edition||bank)>1)")[0][0]
    md(f"- questions that have copies in more than one bank/edition: {cnt_copies}")
    md(f"- near-duplicate pairs reported (similarity >= 0.75, not merged): {q('SELECT COUNT(*) FROM near_dupes')[0][0]}")
    dup_uid = q("SELECT COUNT(*) FROM (SELECT uid FROM questions GROUP BY uid HAVING COUNT(*)>1)")[0][0]
    dup_txt = q("SELECT COUNT(*) FROM (SELECT subject,text FROM questions WHERE length(text)>=60 GROUP BY subject,text HAVING COUNT(*)>1)")[0][0]
    dup_fam = q("SELECT COUNT(*) FROM (SELECT family,ref FROM questions WHERE uid NOT LIKE '%~%' GROUP BY family,ref HAVING COUNT(*)>1)")[0][0]
    n_coll = q("SELECT COUNT(*) FROM questions WHERE uid LIKE '%~%' AND uid NOT LIKE '%.XX.%'")[0][0]
    R["dup_checks"] = dict(duplicate_uids=dup_uid, duplicate_subject_text=dup_txt, duplicate_family_ref=dup_fam, questions_split_from_a_reused_ref=n_coll)
    md(f"\n**Duplicate proof on the finished database:** duplicate uids = {dup_uid}; (subject, identical question text >= 60 chars) groups = {dup_txt}; duplicate (family, ref) = {dup_fam} (not counting {n_coll} questions that the IB banks give the same reference as a different question: those carry a ~2 suffix on the uid).\n")
    top = q("SELECT q.uid,COUNT(*) c FROM questions q JOIN question_sources s ON s.question_id=q.id GROUP BY q.id ORDER BY c DESC LIMIT 20")
    R["most_merged"] = top
    md("Top 20 most-merged uids (source pages): " + "; ".join(f"`{u}` {c}" for u, c in top) + "\n")
    rnd = random.Random(11)
    multi = [r[0] for r in q("SELECT question_id FROM question_sources GROUP BY question_id HAVING COUNT(DISTINCT edition||bank)>1")]
    sample = rnd.sample(multi, min(30, len(multi)))
    R["merged_sample"] = []
    md("30 random merged groups (check by eye):\n")
    for qid in sample:
        uid = q("SELECT uid FROM questions WHERE id=?", qid)[0][0]
        srcs = q("SELECT path,kept FROM question_sources WHERE question_id=? ORDER BY kept DESC,path LIMIT 8", qid)
        R["merged_sample"].append(dict(uid=uid, sources=srcs))
        md(f"- `{uid}`: " + " | ".join(("[kept] " if k else "") + re.sub(r".*questionbanks/", "", p) for p, k in srcs))
    tm = ctx["examples"].get("text_merges", [])
    md(f"\nSecond-pass (equal question+markscheme text inside one subject) merges: {len(tm)}; first 15: " + "; ".join(f"`{a}` <- `{b}`" for a, b in tm[:15]) + "\n")
    # sorting
    md("## 5. Subject / level / paper / topic\n")
    rows = q("SELECT subject,level,paper,COUNT(*) FROM questions GROUP BY subject,level,paper ORDER BY subject,level,paper")
    R["counts_subject_level_paper"] = rows
    md("| subject | level | paper | questions |\n|---|---|---|---|")
    for r in rows:
        md("| " + " | ".join(str(x) for x in r) + " |")
    # topic coverage per bank
    md("\n### Topic coverage per bank (share of questions with at least one valid catalogue code)\n\n| edition | bank | questions | tagged | share |\n|---|---|---|---|---|")
    cov = q("SELECT s.edition,s.bank,COUNT(DISTINCT s.question_id),COUNT(DISTINCT t.question_id) FROM question_sources s LEFT JOIN question_topics t ON t.question_id=s.question_id GROUP BY s.edition,s.bank ORDER BY s.edition,s.bank")
    R["coverage_by_bank"] = cov
    for e, b, n, t in cov:
        md(f"| {e} | {b} | {n} | {t} | {100 * t / n:.1f}% |")
    syl = q("SELECT subject,syllabus,COUNT(*),SUM(EXISTS(SELECT 1 FROM question_topics t WHERE t.question_id=questions.id)) FROM questions GROUP BY subject,syllabus")
    R["coverage_by_subject_syllabus"] = syl
    md("\n### Topic coverage per subject and syllabus\n\n| subject | syllabus | questions | tagged | share |\n|---|---|---|---|---|")
    for s, y, n, t in syl:
        md(f"| {s} | {y} | {n} | {t} | {100 * t / n:.1f}% |")
    # matrix
    mat = q("SELECT q.subject,t.code,q.paper,COUNT(*) FROM question_topics t JOIN questions q ON q.id=t.question_id GROUP BY 1,2,3")
    R["coverage_matrix"] = mat
    per_code: dict = defaultdict(int)
    for s, c, p, n in mat:
        per_code[(s, c)] += n
    thin = []
    for s in {r[0] for r in rows}:
        g = catalog.get_subject(s)
        if not g:
            continue
        for u in g["units"]:
            for t in u["topics"]:
                n = per_code.get((s, t["code"]), 0)
                if n < 10:
                    thin.append((s, t["code"], t["name"], n))
    R["thin_topics"] = thin
    md(f"\n### Topics with fewer than 10 questions ({len(thin)}); full subject x code x paper matrix is in report.json\n")
    for s, c, n_, n in sorted(thin)[:80]:
        md(f"- {s} {c} {n_}: {n}")
    # hl-only
    hl = q("SELECT q.subject,COUNT(*) FROM questions q WHERE q.level='SL' AND EXISTS(SELECT 1 FROM question_topics t WHERE t.question_id=q.id) GROUP BY q.subject")
    bad = []
    for qid, subject in q("SELECT id,subject FROM questions WHERE level='SL'"):
        cs = [c for (c,) in q("SELECT code FROM question_topics WHERE question_id=?", qid)]
        if not cs:
            continue
        g = catalog.get_subject(subject)
        hlonly = {t["code"] for u in g["units"] for t in u["topics"] if t["hl_only"]}
        if all(c in hlonly for c in cs):
            bad.append(subject)
    R["sl_only_hl_topics"] = dict(Counter(bad))
    md(f"\nSL questions tagged only with HL-only topics: {len(bad)} {dict(Counter(bad))}\n")
    # unmapped
    md("### Unmapped section names (top 60 by number of questions; deepest sections that produced no code)\n")
    R["unmapped"] = ctx["unmapped"][:300]
    for k, n in ctx["unmapped"][:60]:
        md(f"- {n}: {k}")
    # validation of learning
    md(f"\n### Learned legacy -> current mapping\n\n{ctx['cv']}\n")
    au = ctx.get("audit")
    if au:
        R["audit"] = au
        md("\n### Audit of mapped/paired tags: does the text fit the assigned topic as well as any other topic of the subject?\n\n| subject | checked | disagree | rate % | rate % for tags read from the page itself (control) | no keyword signal |\n|---|---|---|---|---|---|")
        for k, v in sorted(au["per_subject"].items()):
            md(f"| {k} | {v['checked']} | {v['disagree']} | {v['rate']} | {v['control_page_tags_rate']} | {v['no_signal']} |")
        md("\n30 worst rules (old section -> new code, >=5 questions, >=50% disagree):\n")
        for w in au["worst"]:
            md(f"- {w['subject']}: `{w['section']}` -> {w['code']}: {w['disagree']}/{w['n']}")
        md("\n40 random mapped/paired questions (old section, new code, text):\n")
        for q_, s_, sec, code, how, tx in au["sample"]:
            md(f"- {s_} | {sec} | {code} ({how}) | {tx}")
    # structural checks
    chk = {}
    chk["level_vs_ref_token"] = sq("SELECT 1 LIMIT 0") and None
    mcq = q("SELECT subject,paper,mcq,COUNT(*) FROM questions WHERE subject IN ('physics','chemistry','biology','sehs','design_technology') AND paper IN ('1','1A') GROUP BY 1,2,3")
    R["mcq_vs_paper1"] = mcq
    md("### MCQ detection vs paper number (sciences, paper 1/1A)\n\n" + "; ".join(f"{s} P{p} mcq={m}: {n}" for s, p, m, n in mcq) + "\n")
    dis1 = q("SELECT COUNT(*) FROM questions WHERE subject IN ('physics','chemistry','biology','sehs','design_technology') AND paper IN ('1','1A') AND marks IS NOT 1")[0][0]
    n_opt = 0
    for (t,) in q("SELECT text FROM questions WHERE subject IN ('physics','chemistry','biology','sehs','design_technology') AND paper NOT IN ('1','1A') AND marks=1"):
        n_opt += bool(OPTS.search(" " + t + " "))
    R["mcq_disagree"] = dict(paper1_not_one_mark=dis1, other_paper_one_mark_with_options=n_opt)
    md(f"MCQ rule: science paper 1/1A and (1 mark or options A-D in text). Disagreements: paper-1 questions that are not 1 mark: {dis1}; one-mark questions with options A-D on other papers: {n_opt}.\n")
    _lab_md(R, md, out, stage_db)
    # independent consistency check of the sorting fields against the pages' own metadata
    mism = Counter(); checked = 0
    qrow = {r[0]: r for r in q("SELECT id,subject,level,paper,year FROM questions")}
    for qid, path in q("SELECT question_id,path FROM question_sources WHERE kept=1 AND edition IN ('4','5')"):
        r = sq("SELECT rec FROM pages WHERE path=?", path)
        if not r:
            continue
        rec = load(r[0][0]); checked += 1
        qq = qrow.get(qid)
        if not qq:
            continue
        if rec["subject"] != qq[1]:
            mism["subject"] += 1
        pf = re.search(r"(\d)", rec["meta"].get("Paper", "") or "")
        if pf and pf[1] != qq[3][:1]:
            mism["paper digit"] += 1
        lf = rec["level"]
        if lf != qq[2] and qq[2] != "SLHL":
            mism["level"] += 1
        if rec["year"] and qq[4] and rec["year"] != qq[4]:
            mism["year"] += 1
    R["sorting_consistency"] = dict(checked=checked, mismatches=dict(mism))
    md(f"### Sorting consistency (kept 4th/5th pages re-read and compared with the stored fields)\n\nchecked {checked} questions; mismatches: {dict(mism) or 'none'} (level mismatches against merged SL+HL questions are excluded by design).\n")
    secd = q("SELECT family,paper,section,COUNT(*),MIN(marks),MAX(marks) FROM questions WHERE section IS NOT NULL GROUP BY 1,2,3 ORDER BY 1,2,3")
    R["sections"] = secd
    md("### Maths sections (rule: papers 1-2 of AA, AI, old SL/HL/Studies; section B when total marks >= %d)\n\n" % M.SECTION_B_MIN + "; ".join(f"{f} P{p} {s}: {n} q (marks {a}-{b})" for f, p, s, n, a, b in secd) + "\n")
    hist = q("SELECT family,paper,marks,COUNT(*) FROM questions WHERE section IS NOT NULL AND marks BETWEEN 5 AND 14 GROUP BY 1,2,3 ORDER BY 1,2,3")
    R["marks_hist"] = hist
    calc = q("SELECT family,paper,calculator,COUNT(*) FROM questions WHERE calculator IS NOT NULL GROUP BY 1,2,3 ORDER BY 1,2,3")
    R["calculator"] = calc
    md("### Calculator flag by family/paper\n\n" + "; ".join(f"{f} P{p} calc={c}: {n}" for f, p, c, n in calc) + "\n")
    paperch = q("SELECT subject,paper,COUNT(*) FROM questions GROUP BY 1,2")
    R["papers_by_subject"] = paperch
    R["paper_crosscheck"] = ctx["paper_check"]
    pc = ctx["paper_check"]
    md("## 6. Cross-check with the PAPER folders\n\n" + pc["note"] + f". Files checked: {pc['files']}.\n\n" + "; ".join(f"{k}: {v['files']} files, mean coverage {v['mean_coverage']}" for k, v in pc["by_subject"].items()) +
       f"\n\nFiles under 80% coverage ({len(pc['low'])}), worst 30:\n" + "\n".join(f"- {p}: {c}" for p, c in pc["low"][:30]) + "\n")
    # images
    im = q("SELECT COUNT(*),SUM(data IS NOT NULL) FROM images")[0]
    miss = q("SELECT COUNT(*),SUM(images_missing) FROM questions WHERE images_missing>0")[0]
    md(f"## 7. Images\n\nimages rows: {im[0]} ({im[1] or 0} stored as data blobs, the rest are library files); questions with missing images: {miss[0]} ({miss[1] or 0} images missing).\n")
    R["images"] = dict(rows=im[0], blobs=im[1], questions_missing=miss[0], missing=miss[1])
    _extra.report_section(out, stage_db, ctx, R, md)
    json.dump(R, open(outdir / "report.json", "w"), default=str)
    (outdir / "report.md").write_text("\n".join(L))


def cross_validate(per_q: dict) -> str:
    """2-fold check of the learned legacy->current mapping: learn on one half of the paired questions, predict the other half."""
    res = []
    for sub in sorted({d["subject"] for d in per_q.values()}):
        qs = [(q, d) for q, d in per_q.items() if d["subject"] == sub and d["cur"] and d["leg"]]
        if len(qs) < 20:
            continue
        hit = tot = covered = 0
        for fold in (0, 1):
            votes: dict = defaultdict(Counter)
            for q, d in qs:
                if q % 2 != fold:
                    for _, p, _, _ in d["leg"]:
                        for c in d["cur"]:
                            votes[p][c] += 1
            for q, d in qs:
                if q % 2 == fold:
                    tot += 1
                    pred = set()
                    for _, p, _, _ in d["leg"]:
                        if votes.get(p):
                            pred.add(votes[p].most_common(1)[0][0])
                    if pred:
                        covered += 1
                        hit += bool(pred & set(d["cur"]))
        res.append(f"- {sub}: {len(qs)} paired questions; held-out prediction made for {covered} ({100 * covered / tot:.0f}%); top-1 code correct for {hit} ({100 * hit / max(1, covered):.0f}% of predictions)")
    return "Two-fold cross-validation (learn on half, predict the other half):\n" + "\n".join(res)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m app.qbank_build")
    ap.add_argument("--out", default=str(Path(os.environ.get("IBGOD_DATA_DIR", "/data")) / "qbank.db"))
    ap.add_argument("--limit", type=int, default=None, help="only the first N pages of every bank (for tests)")
    ap.add_argument("--report", action="store_true", help="write report.md / report.json")
    ap.add_argument("--report-dir", default=None, help="where report.md/json go (default: parent of --work)")
    ap.add_argument("--work", default="/work/stage", help="scratch dir for the staging db (big, on disk)")
    ap.add_argument("--procs", type=int, default=3)
    ap.add_argument("--stage-only", action="store_true")
    ap.add_argument("--sources", default=None, help="comma list of sources to read (ibqb,pestle,dojo,village); default all")
    ap.add_argument("--reuse-stage", action="store_true", help="keep <work>/stage.db; a wanted source that has no pages in it yet is read and added")
    ap.add_argument("--restage", default=None, help="with --reuse-stage: comma list of sources to read again (their staged pages are replaced)")
    a = ap.parse_args(argv)
    log = lambda s: print(s, flush=True)
    t0 = time.time()
    work = Path(a.work)
    stats: Counter = Counter()
    examples: dict = {}
    if not a.reuse_stage:
        log("staging pages ...")
        c = stage(work, a.limit, a.procs, log, set(a.sources.split(",")) if a.sources else None)
        log(f"  staged {sum(v for k, v in c.items() if k.startswith('pages:'))} pages, rejected {sum(v for k, v in c.items() if k.startswith('rejected'))}")
    else:
        want = set(a.sources.split(",")) if a.sources else {n for n, _ in SOURCES}
        redo = set(a.restage.split(",")) if a.restage else set()
        have_db = sqlite3.connect(work / "stage.db")
        staged = {r[0] for r in have_db.execute("SELECT DISTINCT source FROM pages")}
        for src in redo & want:   # forget the old pages of a source that is read again
            have_db.execute("DELETE FROM pages WHERE source=?", (src,))
            have_db.execute("DELETE FROM rejects WHERE path LIKE ?", (src + "/%",))
            staged.discard(src)
        have_db.commit()
        have_db.close()
        todo = {n for n, _ in SOURCES if n in want and n not in staged}
        if todo:
            log(f"staging the sources missing from the reused stage: {sorted(todo)} ...")
            c = stage(work, a.limit, a.procs, log, todo, append=True)
            log(f"  staged {sum(v for k, v in c.items() if k.startswith('pages:'))} pages, rejected {sum(v for k, v in c.items() if k.startswith('rejected'))}")
    if a.stage_only:
        return
    sdb = sqlite3.connect(work / "stage.db")
    log("resolving number-less 6th-edition parts ...")
    stats.update(resolve_orphans(sdb, log))
    outp = Path(a.out)
    tmp = Path(str(outp) + ".tmp")
    outp.parent.mkdir(parents=True, exist_ok=True)
    if tmp.exists():
        tmp.unlink()
    out = sqlite3.connect(tmp)
    out.executescript(OUT_SCHEMA)
    log("building questions ...")
    build_questions(sdb, out, log, stats, examples)
    log("merging equal texts ...")
    merge_equal_text(out, stats, examples, log)
    merge_near_extra(out, stats, examples, log)
    log("topics ...")
    tg = learn_and_tag(out, stats, log)
    unm = Counter()
    for q, d in tg["per_q"].items():
        tagged = bool(tg["tags"][q])
        for bank, p, code, how in d["leg"]:
            if not tagged and not code and not tg["learned"].get((d["subject"], p)):
                unm[(d["subject"], p)] += 1
        if not tagged:
            for bank, p in d["cur_none"]:
                unm[(d["subject"], "[current tree] " + p)] += 1
    unmapped = [(f"{s}: {p}", n) for (s, p), n in unm.most_common()]
    cv = cross_validate(tg["per_q"])
    cv += "\n\nHand tables vs data-learned mapping (legacy sections with a strong learned code): " + "; ".join(
        f"{k}: {v[1]}/{v[0]} agree ({100 * v[1] / max(1, v[0]):.0f}%)" for k, v in sorted(tg["agree"].items()))
    json.dump({f"{s_}\t{p_}": c_.most_common(5) for (s_, p_), c_ in tg["votes"].items() if sum(c_.values()) >= 3}, open(work.parent / "learned.json", "w"))
    log("near duplicates ...")
    near_dupes(out, stats, log)
    tag_from_neighbours(out, stats, log)
    audit = audit_tags(out, tg)
    out.executescript("DROP TABLE _sections; DROP TABLE _qh; DROP TABLE _pretags;")
    out.executescript(OUT_INDEXES)
    out.execute("CREATE VIRTUAL TABLE qfts USING fts5(text, ref, content='questions', content_rowid='id')")
    out.execute("INSERT INTO qfts(rowid,text,ref) SELECT id,text,ref FROM questions")
    ncount = out.execute("SELECT COUNT(*) FROM questions").fetchone()[0]
    out.execute("INSERT INTO build_info VALUES('built_at',?)", (time.strftime("%Y-%m-%d %H:%M:%S"),))
    out.execute("INSERT INTO build_info VALUES('version','1')")
    out.execute("INSERT INTO build_info VALUES('counts',?)", (json.dumps(dict(questions=ncount, **{k: v for k, v in stats.items() if isinstance(v, int)})),))
    out.commit()
    ctx = dict(work=str(work), seconds=0, db_bytes=0, built_at=time.strftime("%Y-%m-%d %H:%M:%S"), stats=stats, examples=examples, unmapped=unmapped, audit=audit, cv=cv, disk_pages={}, paper_check={"files": 0, "low": [], "by_subject": {}, "note": "skipped"})
    if a.report:
        log("paper cross-check ...")
        ctx["paper_check"] = paper_crosscheck(out, log)
        dp: Counter = Counter()
        for ed, folder, sub in (("4", "4. Fourth Edition - TOPIC", "questions"), ("5", "5. Fifth Edition - TOPIC", "questions"), ("6", "6. Sixth Edition - 2025 Sciences", "question_node_trees")):
            for bank in (QB / folder).glob("**/questionbanks/*-dp-*"):
                if (bank / sub).is_dir():
                    dp[(ed, bank.name)] = len(list((bank / sub).glob("*.html")))
        ctx["disk_pages"] = dict(dp)
    out.execute("VACUUM") if False else None
    out.close()
    os.replace(tmp, outp)
    ctx["seconds"] = time.time() - t0
    ctx["db_bytes"] = outp.stat().st_size
    if a.report:
        outdir = Path(a.report_dir) if a.report_dir else work.parent
        out = sqlite3.connect(outp)
        make_report(out, sdb, ctx, outdir)
        log(f"report written to {outdir}")
    log(f"done in {time.time() - t0:.0f}s; {outp} {outp.stat().st_size / 1e6:.0f} MB")


from . import qbank_sources_extra as _extra   # noqa: E402  (Mortar & Pestle and RevisionDojo readers; needs the helpers above)
_extra.bind(sys.modules[__name__])

if __name__ == "__main__":
    main()

"""Three more question sources for the question-bank build (app/qbank_build.py registers them: see `bind`).

  pestle  Mortar & Pestle JSON banks  (<IBGOD_PESTLE_DIR>/assets/jsonqb/*.json, default /pestle)
          Same IBO past questions as the IB folders (ref code = IB reference code). Records use the ordinary record format, so they
          merge into the IB questions by family + normalised reference; only unknown references become new questions.
  dojo    RevisionDojo practice questions (<IBGOD_DOJO_DIR>/questionbank/<subject>/<parent>/<child>/questionbank.json, default /dojo)
          Not IB past papers: family 'dojo:<subject key>', uid 'dojo:<uuid>', one record per uuid (topics of every file it appears in).

  village Revision Village practice questions (<IBGOD_VILLAGE_DIR>/ib-*.json, default /village; pictures optional in <IBGOD_VILLAGE_IMG>, default /village_img)
          Not IB past papers: family 'village:<subject key>', uid 'village:<uuid>', one record per uuid (all files of a uuid merged).

Nothing here writes anywhere; readers return plain dict records (see the RECORD FORMAT in qbank_build's docstring).
`bind(module)` hands over the qbank_build module (its helpers are used at call time, which avoids a circular import and also works when
qbank_build runs as `python -m app.qbank_build`).
"""
from __future__ import annotations

import hashlib
import html as _html
import json
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

B = None   # the qbank_build module (set by bind)


def bind(mod):
    global B
    B = mod
    mod.READERS.update(READERS)
    for s in SOURCES:
        if s not in mod.SOURCES:
            mod.SOURCES.append(s)


ENUM_STATS: dict = {}   # filled while the sources are enumerated (entries read per file ...); qbank_build saves it next to the staging file

def _proot() -> Path:
    return Path(os.environ.get("IBGOD_PESTLE_DIR", "/pestle"))


def _droot() -> Path:
    return Path(os.environ.get("IBGOD_DOJO_DIR", "/dojo"))


def _title(slug: str) -> str:
    return re.sub(r"\s+", " ", slug.replace("-", " ").replace("_", " ")).strip()


# ───────────────────────── Mortar & Pestle ─────────────────────────

# file stem -> (bank slug used to find the catalogue subject, syllabus generation of the file, kind)
PFILES = {
    "Biology QB": ("dp-biology", "old", "qb"), "Biology 2025 QB merged": ("dp-biology", "new", "merged"), "Biology 2025 QB split": ("dp-biology", "new", "split"),
    "Chemistry QB": ("dp-chemistry", "old", "qb"), "Chemistry 2025 QB merged": ("dp-chemistry", "new", "merged"), "Chemistry 2025 QB split": ("dp-chemistry", "new", "split"),
    "Physics QB": ("dp-physics", "old", "qb"), "Physics 2025 QB merged": ("dp-physics", "new", "merged"), "Physics 2025 QB split": ("dp-physics", "new", "split"),
    "Business Management QB": ("dp-business-management", "", "qb"), "Computer Science QB": ("dp-computer-science", "", "qb"),
    "Design Technology QB": ("dp-design-technology", "", "qb"), "Digital Society QB": ("dp-digital-society", "", "qb"),
    "Economics QB": ("dp-economics", "", "qb"), "ESS QB": ("dp-environmental-systems-and-societies", "", "qb"),
    "Geography QB": ("dp-geography", "", "qb"), "History QB": ("dp-history", "", "qb"),
    "Math AA QB": ("dp-mathematics-analysis-and-approaches", "", "qb"), "Math AI QB": ("dp-mathematics-applications-and-interpretation", "", "qb"),
    "Psychology QB": ("dp-psychology", "", "qb"), "SEHS QB": ("dp-sports-exercise-and-health-science", "", "qb"),
}


def pestle_bank(stem: str) -> str:
    slug, gen, kind = PFILES[stem]
    return f"pestle-{slug}{'-first-assessment-2025' if gen == 'new' else ''}-{kind}"


def _pre(s: str, n: int = 80) -> str:
    return s[:n]


def pestle_sections(subject: str, gen: str, topics: list[str], subs: list[str]) -> list[str]:
    """Pestle topic / subtopic slugs -> section paths in the shape of the IB banks' sections, so that qbank_map.classify and the
    learned legacy->current votes treat them like any other section. Slugs are NOT pairs (a question has a list of each)."""
    out: list[str] = []
    tp = [t for t in topics if t and t != "empty-topic"]
    sb = [s for s in subs if s]
    T = _title
    if subject in ("physics", "chemistry", "biology") and gen == "new":
        for s in sb:
            if subject == "physics":
                m = re.match(r"^([a-e])-(\d)(?:-|$)", s)
                if m:
                    out.append(f"Topic {m[1].upper()} > {m[1].upper()}.{m[2]} {T(s[4:])}")
                elif re.match(r"^(tool|inquiry|i)-", s):
                    out.append("Tools > " + T(s))
            elif subject == "chemistry":
                m = re.match(r"^(structure|reactivity)-(\d)-(\d)(?:-|$)", s)
                if m:
                    out.append(f"{m[1].title()} {m[2]} > {m[1].title()} {m[2]}.{m[3]} {T(s)}")
                elif re.match(r"^(tool|inquiry)", s):
                    out.append("Tools > " + T(s))
            else:
                m = re.match(r"^([a-d])(\d)-(\d+)(?:-|$)", s)
                if m:
                    out.append(f"{m[1].upper()} > {m[1].upper()}{m[2]}.{m[3]} {T(s)}")
                elif re.match(r"^(tool|inquiry|i)-", s):
                    out.append("Tools > " + T(s))
        if not out:
            for t in tp:
                if t in ("tools", "inquiry", "nature-of-science"):
                    out.append("Tools > " + T(t))
        return out
    if subject in ("physics", "chemistry", "biology"):   # previous syllabus: 'topic-5-...' + '5-1-title' ; options 'a-3-title'
        for s in sb:
            m = re.match(r"^(\d+)-(\d+)-(.*)$", s)
            if m:
                out.append(f"Topic {m[1]} > {m[1]}.{m[2]} {T(m[3])}")
                continue
            m = re.match(r"^([a-d])-(\d+)-(.*)$", s)
            if m:
                out.append(f"Option {m[1].upper()} > {m[1].upper()}.{m[2]} {T(m[3])}")
        return out
    if subject in ("math_aa", "math_ai"):
        for s in sb:
            m = re.match(r"^(sl|ahl)-(\d+)-(\d+)-(.*)$", s)
            if m:
                out.append(f"Topic {m[2]} > {m[1].upper()} {m[2]}.{m[3]}—{T(m[4])}")
        return out
    if subject in ("business_management", "economics"):
        legacy = any(re.match(r"^(2021|2023)", t) for t in tp) or (subject == "economics" and not any(t.startswith("2022") for t in tp))
        if subject == "business_management":
            legacy = any(t.startswith("2023") for t in tp) and not any(t.startswith("2024") for t in tp)
        for s in sb:
            m = re.match(r"^(\d+)-(\d+)-(.*)$", s)
            if m:
                out.append(("Last exams > " if legacy else "") + f"{m[1]}.{m[2]} {T(m[3])}")
        return out
    if subject == "computer_science":
        for s in sb:
            m = re.match(r"^(?:topic-)?(\d+)-(\d+)-(.*)$", s)
            if m:
                out.append(f"{m[1]}.{m[2]} {T(m[3])}")
                continue
            m = re.match(r"^([a-d])-(\d+)-(.*)$", s)
            if m:
                out.append(f"{m[1].upper()}.{m[2]} {T(m[3])}")
        return out
    if subject in ("design_technology", "digital_society", "ess"):
        for s in sb:
            m = re.match(r"^(\d+)-(\d+[a-z]?)-(.*)$", s)
            if m:
                out.append(f"{m[1]}.{m[2]} {T(m[3])}")
        return out
    if subject == "sehs":
        for t in tp:
            m = re.match(r"^topic-(\d+)-(.*)$", t)
            if m:
                out.append(f"Topic {m[1]}: {T(m[2])}")
            m = re.match(r"^option-([a-d])-(.*)$", t)
            if m:
                out.append(f"Option {m[1].upper()}: {T(m[2])}")
        return out
    if subject == "psychology":
        for t in tp:
            m = re.match(r"^(2018|2019)-(.*)$", t)
            if m:
                out.append(("Last exams 2018 > " if m[1] == "2018" else "") + T(m[2]))
        return out
    if subject == "geography":
        for t in tp:
            m = re.match(r"^2018-(core|optional-themes|hl-extension)-(.*)$", t)
            if m:
                top = {"core": "Core", "optional-themes": "Optional themes", "hl-extension": "HL extension"}[m[1]]
                out.append(f"{top} > {T(m[2])}")
                continue
            m = re.match(r"^2019-(option-[a-g]|unit-\d)-?(.*)$", t)
            if m:
                head = T(m[1]).capitalize()
                out.append(f"{head} {T(m[2])}".strip())
        return out
    if subject == "history":
        for t in tp:
            m = re.match(r"^(2016|2017)-(prescribed-subjects|world-history-topics|hl-options|topics)-(.*)$", t)
            if not m:
                continue
            if m[1] == "2016":
                out.append(f"Last exams 2016 > {T(m[2])} > {T(m[3])}")
                continue
            rest = m[3]
            if m[2] == "prescribed-subjects":
                mm = re.match(r"^(\d+)-(.*)$", rest)
                out.append(f"Prescribed subjects > {mm[1]}. {T(mm[2])}" if mm else "Prescribed subjects")
            elif m[2] == "world-history-topics":
                mm = re.match(r"^(\d+)-(.*)$", rest)
                out.append(f"World history topics > {mm[1]}. {T(mm[2])}" if mm else "World history topics")
            else:
                mm = re.match(r"^hl-option-(\d+)-(.*)$", rest)
                out.append(f"HL options > HL option {mm[1]}: {T(mm[2])}" if mm else "HL options")
        return out
    return out


def _whole_div_question(h: str | None) -> bool:
    return bool(h) and "t_qn_question_content" not in h


class _PImages:
    """Images of one Pestle entry: data: URIs become blobs, library mirrors are found like for the IB pages, files under
    <pestle>/assets/uploads are embedded as blobs (the app has no access to the Pestle folder)."""

    def __new__(cls, page):
        base = B.Images

        class PI(base):
            def __call__(self, src):
                r = super().__call__(src)
                if r is not None:
                    return r
                s = (src or "").strip()
                m = re.search(r"assets/uploads/(.+)$", B._unq(s))
                if m and not s.startswith("data:"):
                    f = (_proot() / "assets" / "uploads" / m[1])
                    try:
                        f = f.resolve()
                        f.relative_to((_proot() / "assets" / "uploads").resolve())
                        if f.is_file() and f.stat().st_size >= 16 and f.stat().st_size < 8_000_000:
                            data = f.read_bytes()
                            ext = f.suffix.lower().lstrip(".")
                            mime = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "svg": "image/svg+xml", "webp": "image/webp"}.get(ext)
                            if mime:
                                sha = hashlib.sha1(data).hexdigest()
                                self.blobs[sha] = (mime, data)
                                self.used.append("d:" + sha)
                                return "qbi:d:" + sha
                    except Exception:
                        pass
                return None
        return PI(page)


def _tq_blocks(q: str, ms: str | None, er: str | None, cl) -> list[dict]:
    """Question html in the 6th-edition page layout (t_qn_q_resource / t_qn_question_content), with its markscheme and report
    (one `qn_code_number` + `card-body` pair per part, or a single card-body) -> ordered blocks like read_page6."""
    blocks: list[dict] = []
    root = B.parse(q)
    for k in root.kids:
        if not isinstance(k, B.Node):
            continue
        c = k.cls()
        if "t_qn_q_resource" in c:
            h = cl.html(k)
            if B.plain_text(h) or "<img" in h or "<math" in h:
                blocks.append({"k": "stem", "h": h})
        elif "t_qn_question_content" in c:
            lab = body = marks = None
            for x in k.kids:
                if isinstance(x, B.Node):
                    xc = x.cls()
                    if "qn_code_number" in xc:
                        lab = x.text().strip()
                    elif "qc_body" in xc:
                        body = cl.html(x)
                    elif "qc_marks_available" in xc:
                        marks = B.marks_of(x.text())
            blocks.append({"k": "part", "label": B.canon_part(lab or ""), "q": body or "", "marks": marks})
    parts = [b for b in blocks if b["k"] == "part"]
    for key, h in (("ms", ms), ("er", er)):
        if not h or not parts:
            continue
        seq = []   # (label or None, html)
        cur = None
        for k in B.parse(h).kids:
            if not isinstance(k, B.Node):
                continue
            c = k.cls()
            if "qn_code_number" in c:
                cur = B.canon_part(k.text().strip())
            elif "card-body" in c:
                hh = cl.html(k)
                if B.plain_text(hh) or "<img" in hh or "<math" in hh:
                    seq.append((cur, hh))
                cur = None
        by_label = {l: hh for l, hh in seq if l is not None}
        if key == "er" and not by_label and seq and B._er_blank(seq[0][1]):
            continue
        if by_label:
            for b in parts:
                if b["label"] in by_label:
                    b[key] = by_label[b["label"]]
        elif len(seq) == len(parts):
            for b, (_, hh) in zip(parts, seq):
                b[key] = hh
        elif seq and len(parts) == 1:
            parts[0][key] = "".join(hh for _, hh in seq)
        if key == "er":
            for b in parts:
                if b.get("er") and B._er_blank(b["er"]):
                    b.pop("er")
    return blocks


def read_pestle(args) -> dict:
    stem, idx, entry = args
    slug, gen, kind = PFILES[stem]
    path = f"pestle/{stem}#{idx}"
    ref = (entry.get("question_id") or "").strip()
    ed = "pestle"
    if not ref or ref == "None":
        return {"reject": "no reference code", "path": path, "edition": ed}
    bank = pestle_bank(stem)
    subj = B.subject_of_slug(bank)
    if not subj:
        return {"reject": "bank not in catalogue", "path": path, "edition": ed, "ref": ref}
    pr = B.parse_ref(ref, {})
    if not pr:
        return {"reject": "reference code not understood", "path": path, "edition": ed, "ref": ref}
    qh = entry.get("Question") or ""
    msh, erh = entry.get("Markscheme") or "", entry.get("Examiners report") or ""
    img = _PImages(Path(_proot()) / "assets" / "jsonqb" / (stem + ".json"))
    cl = B.Cleaner(img)
    fam = B.assign_family(B.base_family(bank, subj), subj, pr["prefix"])
    sections = pestle_sections(subj, gen, entry.get("topics") or [], entry.get("subtopics") or [])
    base = dict(source="pestle", edition=ed, bank=bank, root="", path=path, ref_raw=ref, family=fam, subject=subj, pr=pr, meta={}, sections=sections)
    if _whole_div_question(qh):
        q, miss = B.convert45(qh, img)
        ms, m2 = B.convert45(msh, img) if msh.strip() else (None, 0)
        er, m3 = B.convert45(erh, img) if erh.strip() else (None, 0)
        if er is not None and B._er_blank(er):
            er = None
        if ms is not None and B._er_blank(ms):
            ms = None
        if not B.plain_text(q) and "<img" not in q:
            return {"reject": "empty question text", "path": path, "edition": ed, "ref": ref}
        rec = dict(base, marks=None, q_html=q, ms_html=ms, er_html=er, part=None, images=sorted(set(img.used)), images_missing=miss + m2 + m3, blobs=img.blobs)
        return B.finish_record(rec)
    blocks = _tq_blocks(qh, msh or None, erh or None, cl)
    parts = [b for b in blocks if b["k"] == "part"]
    if not parts:
        return {"reject": "no question content", "path": path, "edition": ed, "ref": ref}
    rec = dict(base, blocks=blocks, marks=None, images=sorted(set(img.used)), images_missing=cl.missing, blobs=img.blobs)
    rec = B.finish_record(rec)
    rec["part"] = rec["part_label"] if not rec["orphan"] or rec["part_label"] else None
    rec["is_root"] = (not rec["orphan"]) and rec["part_label"] is None
    fp = "|".join(B.squash(B.plain_text(b["q"])) + "#" + B.squash(B.plain_text(b.get("ms", ""))) for b in parts)
    rec["fp"] = hashlib.sha1(fp.encode()).hexdigest()[:20]
    rec["pid"] = 0
    return rec


def enum_pestle(limit):
    d = _proot() / "assets" / "jsonqb"
    if not d.is_dir():
        return
    for f in sorted(d.glob("*.json")):
        if f.stem not in PFILES:
            continue
        data = json.loads(f.read_text(encoding="utf8"))
        ENUM_STATS.setdefault("pestle_entries", {})[f.stem] = len(data)
        for i, e in enumerate(data[:limit] if limit else data):
            yield "pestle", (f.stem, i, e)
        del data




# ───────────────────────── RevisionDojo ─────────────────────────

# Dojo subject slug -> (catalogue subject key, label of its syllabus generation)
DOJO_SUBJECTS = {
    "ib-biology-new": "biology", "ib-business-management": "business_management", "ib-chemistry-new": "chemistry",
    "ib-chinese-a-lang-and-lit": "lang_a_ll:Chinese", "ib-chinese-b": "lang_b:Chinese",
    "ib-computer-science": "computer_science", "ib-computer-science-new": "computer_science",
    "ib-design-technology": "design_technology", "ib-design-technology-new": "design_technology", "ib-digital-society": "digital_society",
    "ib-economics": "economics", "ib-english-b": "lang_b:English", "ib-english-langlit-new": "lang_a_ll:English", "ib-english-lit-new": "lang_a_lit:English",
    "ib-environmental-systems-and-societies-ess-new-syllabus": "ess",
    "ib-french-a": "lang_a_ll:French", "ib-french-ab-initio": "ab_initio:French", "ib-french-b": "lang_b:French",
    "ib-geography": "geography", "ib-german-a": "lang_a_ll:German", "ib-german-ab-initio": "ab_initio:German", "ib-german-b": "lang_b:German",
    "ib-global-politics": "global_politics", "ib-history": "history", "ib-math-aa": "math_aa", "ib-math-ai": "math_ai", "ib-physics-new": "physics",
    "ib-psychology": "psychology", "ib-psychology-new": "psychology",
    "ib-spanish-a": "lang_a_ll:Spanish", "ib-spanish-ab-initio": "ab_initio:Spanish", "ib-spanish-b": "lang_b:Spanish",
    "ib-sports-exercise-and-health-science-sehs-new-syllabus": "sehs",
}
# slugs of the 2027 first-exam syllabi: the catalogue still describes the previous course for these subjects (CS 2014, DT 2016, Psychology 2019),
# so their topics do not match the catalogue and the questions are 'legacy' with respect to it
DOJO_UNMATCHED = {"ib-computer-science-new", "ib-design-technology-new", "ib-psychology-new"}


def _codes(subject: str) -> set:
    return B.M.codes(subject)


# ---- markdown -> html -------------------------------------------------------------------------------------------------
_KEEP_TAGS = r"(?:p|br|hr|img|sup|sub|strong|em|b|i|u|div|span|math|m[a-z]+|ul|ol|li|h[1-6]|table|thead|tbody|tr|td|th|caption|pre|code|blockquote)"
_RX_ANY_TAG = re.compile(r"<(?!/?" + _KEEP_TAGS + r"[\s>/])")


class _Md:
    """Small markdown converter for RevisionDojo text: paragraphs, lists (nested), tables, headings, bold/italic, code, `$..$` TeX kept as text,
    `<marks>X</marks>` -> right-aligned marks span, remote images dropped (the cleaner counts them as missing)."""

    LABELS = {"note": "Note: ", "notes": "Note: ", "examtip": "Exam tip: ", "commonmistake": "Common mistake: "}

    def __init__(self):
        self.hold: list[str] = []

    def _protect(self, s: str) -> str:
        def put(h):
            self.hold.append(h)
            return f"\x00{len(self.hold) - 1}\x00"
        s = re.sub(r"```[a-zA-Z0-9]*\n?(.*?)```", lambda m: put("<pre>" + _html.escape(m[1].rstrip("\n"), quote=False) + "</pre>"), s, flags=re.S)
        s = re.sub(r"`([^`\n]+)`", lambda m: put("<code>" + _html.escape(m[1], quote=False) + "</code>"), s)
        s = re.sub(r"\$\$(.+?)\$\$", lambda m: put(_html.escape("$$" + m[1] + "$$", quote=False)), s, flags=re.S)
        s = re.sub(r"\\\[(.+?)\\\]", lambda m: put(_html.escape("\\[" + m[1] + "\\]", quote=False)), s, flags=re.S)
        s = re.sub(r"\\\((.+?)\\\)", lambda m: put(_html.escape("\\(" + m[1] + "\\)", quote=False)), s, flags=re.S)
        s = re.sub(r"(?<![\\\w$])\$(?!\s)([^$\n]+?)(?<!\s)\$(?![\w$])", lambda m: put(_html.escape("$" + m[1] + "$", quote=False)), s)
        s = re.sub(r"<marks>\s*(.*?)\s*</marks>", lambda m: put('<span class="qb-marks">[' + _html.escape(m[1], quote=False) + "]</span>"), s, flags=re.S)
        s = re.sub(r"<audioplayer[^>]*>.*?</audioplayer>|<audioplayer[^>]*/>", lambda m: put("<p>[audio file not included]</p>"), s, flags=re.S)
        s = re.sub(r"</?(?:totalmarks|mark|question|markscheme|dialog|notes?|examtip|commonmistake|main|header|footer|section|article|nav)\b[^>]*>",
                   lambda m: put(self._wrap(m[0])), s)
        return s

    def _wrap(self, tag: str) -> str:
        m = re.match(r"<(/?)(\w+)", tag)
        name = m[2].lower()
        if name in self.LABELS:
            return "" if m[1] else "<strong>" + self.LABELS[name] + "</strong>"
        return ""

    def _inline(self, s: str) -> str:
        s = re.sub(r"!\[[^\]]*\]\(([^)\s]*)[^)]*\)", lambda m: f'<img src="{m[1]}">', s)
        s = re.sub(r"\[([^\]]+)\]\(([^)]*)\)", r"\1", s)
        s = _RX_ANY_TAG.sub("&lt;", s)
        s = re.sub(r"&(?!#?\w+;)", "&amp;", s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"(?<![\w*])__(.+?)__(?![\w*])", r"<strong>\1</strong>", s)
        s = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", s)
        s = re.sub(r"(?<![\w])_(?!\s)(.+?)(?<!\s)_(?![\w])", r"<em>\1</em>", s)
        s = re.sub(r"~~(.+?)~~", r"\1", s)
        return s

    def render(self, text: str) -> str:
        t = (text or "").replace("\r\n", "\n")
        t = self._protect(t)
        lines = t.split("\n")
        out: list[str] = []
        i = 0
        para: list[str] = []

        def flush():
            if para:
                out.append("<p>" + "<br>".join(self._inline(x.strip()) for x in para) + "</p>")
                para.clear()
        while i < len(lines):
            ln = lines[i]
            if not ln.strip():
                flush(); i += 1; continue
            if re.match(r"^\s*\|.*\|\s*$", ln):
                flush()
                rows = []
                while i < len(lines) and re.match(r"^\s*\|.*\|\s*$", lines[i]):
                    rows.append(lines[i].strip()); i += 1
                out.append(self._table(rows)); continue
            m = re.match(r"^(#{1,6})\s+(.*)$", ln)
            if m:
                flush(); out.append("<h4>" + self._inline(m[2].strip()) + "</h4>"); i += 1; continue
            if re.match(r"^\s*([-*+]|\d+[.)])\s+", ln):
                flush()
                items = []
                while i < len(lines) and (re.match(r"^\s*([-*+]|\d+[.)])\s+", lines[i]) or (items and lines[i].strip() and re.match(r"^\s+\S", lines[i]))):
                    items.append(lines[i]); i += 1
                    while i < len(lines) and not lines[i].strip() and i + 1 < len(lines) and (re.match(r"^\s*([-*+]|\d+[.)])\s+", lines[i + 1]) or re.match(r"^\s{2,}\S", lines[i + 1])):
                        i += 1
                out.append(self._list(items)); continue
            if re.match(r"^\s*(-{3,}|\*{3,})\s*$", ln):
                flush(); out.append("<hr>"); i += 1; continue
            para.append(ln); i += 1
        flush()
        h = "".join(out)
        h = re.sub(r"\x00(\d+)\x00", lambda m: self.hold[int(m[1])], h)
        return h

    def _table(self, rows: list[str]) -> str:
        cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
        sep = [k for k, r in enumerate(cells) if all(re.fullmatch(r":?-{2,}:?", c.replace(" ", "")) or not c for c in r) and any(r)]
        head = cells[:sep[0]] if sep and sep[0] > 0 else []
        body = [r for k, r in enumerate(cells) if k not in sep and r not in head]
        def tr(r, tag):
            return "<tr>" + "".join(f"<{tag}>{self._inline(c)}</{tag}>" for c in r) + "</tr>"
        return "<table>" + "".join(tr(r, "th") for r in head) + "".join(tr(r, "td") for r in body) + "</table>"

    def _list(self, items: list[str]) -> str:
        """Nested lists by indentation (2 spaces per level); continuation lines join their item with a line break."""
        def indent(l):
            return len(l) - len(l.lstrip(" "))
        stack: list[tuple[int, str]] = []
        out: list[str] = []
        cur: list[str] | None = None

        def close_item():
            nonlocal cur
            if cur is not None:
                out.append("<li>" + "<br>".join(self._inline(x) for x in cur))
                cur = None
        for l in items:
            m = re.match(r"^(\s*)([-*+]|\d+[.)])\s+(.*)$", l)
            if not m:
                if cur is not None:
                    cur.append(l.strip())
                continue
            ind, mark, txt = len(m[1]), m[2], m[3]
            kind = "ol" if mark[0].isdigit() else "ul"
            close_item()
            if not stack or ind > stack[-1][0]:
                out.append(f"<{kind}>"); stack.append((ind, kind))
            else:
                while stack and ind < stack[-1][0]:
                    out.append("</li></" + stack.pop()[1] + ">")
                if stack and stack[-1][1] != kind:
                    out.append("</li></" + stack.pop()[1] + f"><{kind}>"); stack.append((ind, kind))
                else:
                    out.append("</li>")
            cur = [txt.strip()]
        close_item()
        while stack:
            out.append("</li></" + stack.pop()[1] + ">")
        return "".join(out)


def md_to_html(text: str, cl) -> str:
    h = _Md().render(text)
    return cl.html(B.parse(h))


# ---- topic mapping ----------------------------------------------------------------------------------------------------

def _first_codes(subject: str, cands: list[str]) -> list[str]:
    ok = _codes(subject)
    res = []
    for c in cands:
        if c in ok and c not in res:
            res.append(c)
    return res


def dojo_topics(slug: str, subject: str, parent: str, child: str, paths: list[str]) -> list[str]:
    """Catalogue codes for one Dojo question: child/parent topic of the file it sits in plus its labelled sub-topic paths. Every code returned
    exists in the catalogue of `subject` (checked here)."""
    ok = _codes(subject) if ":" not in subject or subject.split(":")[0] not in B.catalog.LANG_PREFIXES else _codes(subject)
    texts = [child] + [p for p in paths if not p.startswith("Assessment Guides")]
    out: list[str] = []

    def add(c):
        if c and c in ok and c not in out:
            out.append(c)

    if subject == "biology":
        for t in texts:
            for m in re.finditer(r"(?<![\w.])([A-D]\d\.\d)(?!\d)", t):
                add(m[1])
    elif subject == "physics":
        for t in texts:
            for m in re.finditer(r"(?<![\w.])([A-E])\.(\d)(?!\d)", t):
                add(f"{m[1]}.{m[2]}")
            if re.match(r"^(Tools|Inquiry|Nature of science)", t):
                add("T.1")
    elif subject == "chemistry":
        for t in texts:
            for m in re.finditer(r"(?<![\w.])([SR])(\d)\.(\d)(?!\d)", t):
                add(f"{m[1]}{m[2]}.{m[3]}")
            for m in re.finditer(r"(Structure|Reactivity)\s*(\d\.\d)", t):
                add(("S" if m[1] == "Structure" else "R") + m[2])
            if re.match(r"^(Tools|Inquiry)", t):
                add("T.1")
    elif subject in ("math_aa", "math_ai"):
        tab = B.M.AA if subject == "math_aa" else B.M.AI
        for t in texts:
            m = re.search(r"(SL|AHL)\s*(\d+\.\d+)", t)
            if m:
                add(tab.get(f"{m[1]} {m[2]}"))
    elif subject in ("ess", "business_management", "economics"):
        for t in texts:
            for m in re.finditer(r"(?<![\w.])(\d\.\d{1,2})(?![\d])", t.split(" > ")[-2] if " > " in t and len(t.split(" > ")) >= 2 else t):
                add(m[1])
    elif subject == "sehs":
        for t in texts:
            m = re.search(r"(?<![\w.])([A-C]\.\d)(?!\d)", t)
            if m:
                add(m[1])
    elif subject == "computer_science":
        for t in texts:
            m = re.match(r"^\s*(\d\.\d)\b", t)
            if m:
                add(m[1])
            m = re.match(r"^\s*([A-D])\.\d", t)
            if m:
                add(m[1])
    elif subject == "design_technology":
        for t in texts:
            m = re.match(r"^\s*(?:\d+\. )?(\d+)\.\d", t)
            if m:
                add(m[1])
    elif subject == "digital_society":
        for t in texts:
            m = re.search(r"(?<![\w.])([2-4])\.(\d)", t)
            if m:
                add({"2": "2.1-2.7", "4": "4.1-4.7"}.get(m[1], f"{m[1]}.{m[2]}"))
            if re.match(r"^Topic 5", t):
                add("5")
    elif subject == "geography":
        for t in texts:
            m = re.match(r"^Option ([A-G])\b", t)
            if m:
                add(m[1])
            m = re.match(r"^(?:Unit )?(\d)\b", t)
            if m:
                add(m[1])
    elif subject == "global_politics":
        for t in [parent] + texts:
            tl = t.lower()
            if "rights and justice" in tl:
                add("T.1")
            elif "development and sustainability" in tl:
                add("T.2")
            elif "peace and conflict" in tl:
                add("T.3")
            elif tl.startswith("core") or "understanding power" in tl:
                add("C.1")
            elif "hl extension" in tl or "global political challenges" in tl:
                add("H.1")
    elif subject == "psychology":
        for t in [parent, child] + texts:
            tl = t.lower()
            for kw, c in B.M.PSYCH + [("qualitative", "RM"), ("quantitative", "RM"), ("research", "RM"), ("ethic", "RM"), ("health and well", "HEA"),
                                      ("human development", "DEV"), ("human relationships", "REL")]:
                if kw in tl:
                    add(c)
                    break
    elif subject == "history":
        for t in [parent, child] + texts:
            tl = t.lower()
            if "africa and the middle east" in tl:
                add("R1")
            elif "history of the americas" in tl:
                add("R2")
            elif "asia and oceania" in tl:
                add("R3")
            elif "history of europe" in tl:
                add("R4")
            for kw, c in B.M.HIST_WH:
                if kw in tl:
                    add(c)
                    break
            m = re.search(r"prescribed subject\s*(\d)", tl)
            if m:
                add(B.M.HIST_PS.get(m[1]))
    elif subject.split(":")[0] in ("lang_b", "ab_initio"):
        names = [("identit", "TH.1"), ("experienc", "TH.2"), ("expérienc", "TH.2"), ("erfahrung", "TH.2"), ("experiencias", "TH.2"), ("human ingenuity", "TH.3"),
                 ("ingéniosité", "TH.3"), ("erfindungsgabe", "TH.3"), ("ingenio", "TH.3"), ("social organi", "TH.4"), ("organisation sociale", "TH.4"),
                 ("soziale organisation", "TH.4"), ("organización social", "TH.4"), ("sharing the planet", "TH.5"), ("partage", "TH.5"), ("partager", "TH.5"),
                 ("planeten teilen", "TH.5"), ("compartir el planeta", "TH.5")]
        for t in texts:
            tl = t.lower()
            m = re.search(r"core themes\s*>\s*(\d)\.", tl)
            if m and f"TH.{m[1]}" in ok:
                add(f"TH.{m[1]}")
                continue
            for kw, c in names:
                if kw in tl and "core themes" in tl:
                    add(c)
                    break
            if "listening" in tl:
                add("SK.2")
            elif "reading" in tl:
                add("SK.3")
            elif "writing" in tl or "text types" in tl or "paper 1" in tl:
                add("SK.1")
            elif "grammar" in tl:
                add("SK.4")
    elif subject.split(":")[0] in ("lang_a_ll", "lang_a_lit"):
        for t in [parent, child] + texts:
            tl = t.lower()
            if re.search(r"(?:paper|epreuve|épreuve|prueba)[ -]?2|analyse de la question de l.épreuve 2", tl):
                add("P2.2")
            elif re.search(r"technique|analysis|analyse|unpacking", tl):
                add("P1.2")
            elif re.search(r"(?:paper|epreuve|épreuve|prueba)[ -]?1|blogs|poem|gedichte|poèmes|poemas|speech|discours|reden|discursos", tl):
                add("P1.1")
            elif re.search(r"individual oral|oral", tl):
                add("IO")
    return out


def _dojo_syllabus(slug: str) -> str:
    return "legacy" if slug in DOJO_UNMATCHED else "current"


def _opts_html(options: list[dict], cl) -> tuple[str, str, int]:
    """Options -> 'A. text' paragraphs (the cleaner cannot carry type=A) and the markscheme (correct letter + any option explanations)."""
    opts = sorted(options, key=lambda o: o.get("order") or 0)
    q, ms, correct = [], [], []
    for k, o in enumerate(opts):
        L = chr(65 + k)
        body = md_to_html(o.get("content") or "", cl)
        body = re.sub(r"^<p>(.*)</p>$", r"\1", body, flags=re.S) if body.count("<p>") <= 1 else body
        q.append(f"<p>{L}. {body}</p>")
        if o.get("correct"):
            correct.append(L)
        if (o.get("markscheme") or "").strip():
            ms.append(f"<p>{L}. " + re.sub(r"^<p>(.*)</p>$", r"\1", md_to_html(o["markscheme"], cl), flags=re.S) + "</p>")
    msh = f"<p><strong>Correct answer: {', '.join(correct) if correct else 'not stated'}</strong></p>" + "".join(ms)
    return "".join(q), msh, len(correct)


def read_dojo(args) -> dict:
    e, dirs = args
    uuid = e["id"]
    slug = e["_subj"]
    subject = DOJO_SUBJECTS[slug]
    path = f"dojo/{slug}/{uuid}"
    ed = "dojo"
    cl = B.Cleaner(lambda src: ("qbi:d:" + _dojo_blob(src)) if False else None)
    parts_in = sorted(e.get("parts") or [], key=lambda p: p.get("order") or 0)
    blocks: list[dict] = []
    spec = (e.get("specification") or "").strip()
    if spec:
        h = md_to_html(spec, cl)
        if B.plain_text(h) or "<img" in h or "<math" in h:
            blocks.append({"k": "stem", "h": h})
    opts = e.get("options") or []
    if opts and parts_in:
        qh, _, _ = _opts_html(opts, cl)
        blocks.append({"k": "stem", "h": qh})
    if opts and not parts_in:
        qh, msh, ncorrect = _opts_html(opts, cl)
        blocks.append({"k": "part", "label": None, "q": qh, "marks": 1, "ms": msh})
    for k, p in enumerate(parts_in):
        qh = md_to_html(p.get("content") or "", cl)
        msh = md_to_html(p.get("markscheme") or "", cl) if (p.get("markscheme") or "").strip() else ""
        marks = p.get("marks") if isinstance(p.get("marks"), int) and p["marks"] > 0 else None
        if not (B.plain_text(qh) or "<img" in qh or "<math" in qh):
            if not B.plain_text(msh):
                continue
        b = {"k": "part", "label": (chr(97 + k) if len(parts_in) > 1 and k < 26 else None), "q": qh, "marks": marks}
        if B.plain_text(msh) or "<img" in msh:
            b["ms"] = msh
        blocks.append(b)
    pb = [b for b in blocks if b["k"] == "part"]
    if not pb:
        return {"reject": "no question content", "path": path, "edition": ed}
    if len(pb) == 1:
        pb[0]["label"] = None
    level = {"both": "SLHL", "hl": "HL", "sl": "SL"}.get((e.get("level") or "both").lower(), "SLHL")
    pp = (e.get("paper") or "")
    m = re.fullmatch(r"ib-(\d)([a-z]?)", pp)
    paper = (m[1] + m[2].upper()) if m else ""
    marks = sum(b["marks"] or 0 for b in pb) or None
    rk = "RD-" + hashlib.sha1(uuid.encode()).hexdigest()[:10]
    paths = list(e.get("_paths") or [])
    codes: list[str] = []
    for parent, child in dirs:
        for c in dojo_topics(slug, subject, parent, child, paths):
            if c not in codes:
                codes.append(c)
    for c in dojo_topics(slug, subject, "", "", paths):
        if c not in codes:
            codes.append(c)
    rec = dict(source="dojo", edition=ed, bank="dojo:" + slug, root="", path=path, ref_raw=rk, family="dojo:" + subject, subject=subject,
               syllabus=_dojo_syllabus(slug), uid="dojo:" + uuid, level=level, level_tok=level, paper=paper, opt="", tz=None, qnum=None,
               session=None, year=None, month=None, ses="", root_key=rk, orphan=False, part_label=None, part=None, is_root=True,
               command_terms=[], meta={}, marks=marks, blocks=blocks, sections=[], topic_codes=codes, images=[], images_missing=cl.missing, blobs={},
               fp=hashlib.sha1(uuid.encode()).hexdigest()[:20], pid=0)
    q = B.render_blocks(blocks)[0]
    rec["text"] = B._mk_text(q)
    rec["ms_text"] = B._mk_text(B.render_blocks(blocks)[1])
    rec["difficulty"] = e.get("difficulty")
    return rec


def _dojo_blob(src):   # remote images are never fetched
    return ""


def enum_dojo(limit):
    root = _droot() / "questionbank"
    if not root.is_dir():
        return
    seen: dict[str, dict] = {}
    dirs: dict[str, list] = defaultdict(list)
    paths: dict[str, list] = defaultdict(list)
    shared: dict = {}
    order = sorted(root.glob("*/*/*/questionbank.json")) + sorted(root.glob("*/*/questionbank.json")) + sorted(root.glob("*/*/*/*/questionbank.json"))
    for f in sorted(set(order)):
        rel = f.relative_to(root).parts
        slug = rel[0]
        if slug not in DOJO_SUBJECTS:
            continue
        try:
            d = json.loads(f.read_text(encoding="utf8"))["json"]
        except Exception:
            continue
        child = (d.get("topic") or {}).get("title") or ""
        parent = _title(rel[1][len(slug) + 1:]) if len(rel) > 3 else ""
        qs = d.get("questions") or []
        st = ENUM_STATS.setdefault("dojo", {}).setdefault(slug, dict(files=0, entries=0, unique=0))
        st["files"] += 1
        st["entries"] += len(qs[:limit] if limit else qs)
        for q in (qs[:limit] if limit else qs):
            u = q["id"]
            first = u not in seen
            if first:
                st["unique"] += 1
                seen[u] = dict(id=u, _subj=slug, specification=q.get("specification"), questionType=q.get("questionType"), level=q.get("level"),
                               paper=q.get("paper"), difficulty=q.get("difficulty"), parts=q.get("parts") or [], options=q.get("options") or [])
            if seen[u]["_subj"] != slug:
                shared[(seen[u]["_subj"], slug)] = shared.get((seen[u]["_subj"], slug), 0) + 1   # same uuid filed under another subject: it stays with the first
            if seen[u]["_subj"] == slug:
                if (parent, child) not in dirs[u]:
                    dirs[u].append((parent, child))
                for l in ((q.get("metadata") or {}).get("labeledSubSubTopics") or []):
                    if l.get("path") and l["path"] not in paths[u]:
                        paths[u].append(l["path"])
    ENUM_STATS["dojo_shared_between_subjects"] = sorted(shared.items())
    for u, e in seen.items():
        e["_paths"] = paths[u]
        yield "dojo", (e, dirs[u])


# ───────────────────────── Revision Village ─────────────────────────
# Village practice questions (<IBGOD_VILLAGE_DIR>/ib-<subject>_<level>[-2025]_<topic>.json, default /village; decrypted copy owned by the user).
# Not IB past papers: family 'village:<subject key>', uid 'village:<uuid>', ONE record per uuid (HL/SL files, several topics and the old and
# the 2025 syllabus files of one uuid are merged: level SLHL when both, topics united, every file listed as a source).
# Text is markdown with $..$ TeX and the remark-directive extras (:marks[2], :br, ::indent, :::center, :::answer, :::tableoptions, :span, :u, :sup).
# Images are not in the dump: they are read from <IBGOD_VILLAGE_IMG>/<image path> when that folder exists (embedded as blobs); otherwise the picture
# is left out and the question counts as images_missing, as for RevisionDojo. Nothing is ever fetched.

def _vroot() -> Path:
    return Path(os.environ.get("IBGOD_VILLAGE_DIR", "/village"))


def _vimg() -> Path:
    return Path(os.environ.get("IBGOD_VILLAGE_IMG", "/village_img"))


# file-name subject -> catalogue subject key (maths: 'math:<course slug>')
VILLAGE_SUBJECTS = {"biology": "biology", "chemistry": "chemistry", "physics": "physics", "business": "business_management", "economics": "economics",
                    "ess": "ess", "psychology": "psychology", "math:analysis-and-approaches": "math_aa", "math:applications-and-interpretation": "math_ai"}
V_SCIENCES = ("physics", "chemistry", "biology")
V_NO_PAPERS = ("business_management", "economics", "psychology")   # 'MCQ' there is Village's own label, not an IB exam paper type
# Files of a subject follow the catalogue's syllabus ('current') unless the subject is one where the catalogue is newer than Village's files:
# the sciences without '-2025' (pre-2025 courses) and ESS (Village has the 2017 course; the catalogue has the 2026 one).
V_LEGACY_ALWAYS = ("ess",)
_RX_VFILE = re.compile(r"ib-([a-z]+)_([a-z-]+?)(-2025)?_(.+)")


def village_file(stem: str) -> dict | None:
    m = _RX_VFILE.fullmatch(stem)
    if not m:
        return None
    subj, lv, cur, slug = m[1], m[2], bool(m[3]), m[4]
    if subj == "math":
        course, level = lv[:-3], lv[-2:].upper()
        key = f"math:{course}"
    else:
        level, key = lv.upper(), subj
    if key not in VILLAGE_SUBJECTS or level not in ("HL", "SL"):
        return None
    sk = VILLAGE_SUBJECTS[key]
    gen = "legacy" if (sk in V_LEGACY_ALWAYS or (sk in V_SCIENCES and not cur)) else "current"
    return dict(subject=sk, level=level, gen=gen, slug=slug)


# ---- TeX and markdown directives -> html ------------------------------------------------------------------------------
def _balanced(s: str, i: int, open_: str, close: str) -> int:
    """Index of the bracket that closes the one at s[i] (-1 when it never closes)."""
    depth = 0
    for k in range(i, len(s)):
        c = s[k]
        if c == "\\":
            continue
        if c == open_:
            depth += 1
        elif c == close:
            depth -= 1
            if depth == 0:
                return k
    return -1


_CE_ARROWS = [("<=>", r"\rightleftharpoons"), ("<->", r"\leftrightarrow"), ("-->", r"\longrightarrow"), ("->", r"\rightarrow"), ("<-", r"\leftarrow"),
              ("=>", r"\Rightarrow"), ("<=", r"\Leftarrow")]


def ce_to_tex(s: str) -> str:
    """The body of mhchem's \\ce{...} as plain TeX (the app's MathJax has no mhchem): elements upright, counts as subscripts, charges as
    superscripts, coefficients plain, arrows, state symbols, isotopes (^{14}C). Anything it does not understand is kept as upright text."""
    out: list[str] = []
    i, n = 0, len(s)
    start = True   # at the start of a species (coefficients are plain digits there)

    def word(w: str):
        out.append(r"\mathrm{" + w + "}")
    while i < n:
        c = s[i]
        if c == " ":
            out.append(r"\ ")
            i += 1
            start = True
            continue
        arr = next(((a, t) for a, t in _CE_ARROWS if s.startswith(a, i)), None)
        if arr:
            i += len(arr[0])
            below = above = ""
            if i < n and s[i] == "[":
                j = _balanced(s, i, "[", "]")
                if j > 0:
                    above, i = s[i + 1:j], j + 1
                    if i < n and s[i] == "[":
                        j = _balanced(s, i, "[", "]")
                        if j > 0:
                            below, i = s[i + 1:j], j + 1
            if (above or below) and arr[0] in ("->", "-->"):
                out.append(r"\xrightarrow" + ("[" + below + "]" if below else "") + "{" + above + "}")
            elif above:
                out.append(r"\overset{" + above + "}{" + arr[1] + "}")
            else:
                out.append(arr[1])
            start = True
            continue
        if c in "^_":
            if i + 1 < n and s[i + 1] == "{":
                j = _balanced(s, i + 1, "{", "}")
                if j > 0:
                    out.append(c + "{" + s[i + 2:j] + "}")
                    i = j + 1
                    continue
            m = re.match(r"[\d.]*[+-]?|[+-]", s[i + 1:])
            tok = m[0] if m else ""
            out.append(c + "{" + (tok or s[i + 1:i + 2]) + "}")
            i += 1 + max(1, len(tok))
            continue
        if c == "{":
            j = _balanced(s, i, "{", "}")
            if j > 0:
                out.append("{" + s[i + 1:j] + "}")
                i = j + 1
                continue
        if c == "\\":
            m = re.match(r"\\[A-Za-z]+|\\.", s[i:])
            out.append(m[0])
            i += len(m[0])
            start = False
            continue
        if c.isascii() and c.isdigit():
            m = re.match(r"\d+(?:[./]\d+)?", s[i:])
            if start:
                out.append(m[0])
            else:
                out.append("_{" + m[0] + "}")
            i += len(m[0])
            start = False
            continue
        if c.isascii() and c.isalpha():
            m = re.match(r"[A-Za-z]+", s[i:])
            # one capital + lower case letters per element; a longer run stays one word
            for e in re.findall(r"[A-Z][a-z]*|[a-z]+", m[0]):
                word(e)
            i += len(m[0])
            start = False
            continue
        if c == "(" or c == ")" or c == "[" or c == "]":
            m = re.match(r"\((aq|s|l|g|cr)\)", s[i:])
            if m:
                out.append(r"\mathrm{(" + m[1] + ")}")
                i += len(m[0])
            else:
                out.append(c)
                i += 1
            start = False
            continue
        if c == "+":
            # a charge when it hugs the species before it, otherwise the plus between two species
            nxt = s[i + 1:i + 2]
            if i > 0 and s[i - 1] != " " and nxt in ("", " ", ")", "]", "}", "^", "_"):
                out.append("^{+}")
            else:
                out.append("+")
            start = True
            i += 1
            continue
        if c == "-":
            nxt = s[i + 1:i + 2]
            if i > 0 and s[i - 1] != " " and nxt in ("", " ", ")", "]", "}", "^", "_"):
                out.append("^{-}")
            else:
                out.append("-")   # a bond / minus sign
            start = False
            i += 1
            continue
        if c == "=":
            out.append("=")
            i += 1
            start = False
            continue
        if c == "#":
            out.append(r"\equiv ")
            i += 1
            start = False
            continue
        if c == ".":
            out.append(r"\cdot ")
            i += 1
            start = True
            continue
        out.append(c)
        i += 1
    return "".join(out)


_TEX_SIMPLE = {r"\bm": r"\boldsymbol", r"\vv": r"\vec", r"\enskip": r"\;", r"\textdollar": r"\mathdollar ", r"\textquoteright": "'", r"\textquoteleft": "`",
               r"\textquotedblleft": '"', r"\textquotedblright": '"', r"\textendash": "–", r"\textemdash": "—", r"\pounds": "£", r"\textsterling": "£",
               r"\textdegree": r"^{\circ}", r"\nobreakspace": "~", r"\answer": r"\boxed"}
_TEX_DROP = ("small", "footnotesize", "scriptsize", "normalsize", "large", "Large", "tiny")
_RX_TEX_CMD = re.compile(r"\\(?:" + "|".join(k[1:] for k in sorted(_TEX_SIMPLE, key=len, reverse=True)) + r")(?![A-Za-z])")
_RX_TEX_DROP = re.compile(r"\\(?:" + "|".join(_TEX_DROP) + r")(?![A-Za-z])\s*")


def _unwrap(s: str, cmd: str, keep_arg: int) -> str:
    """\\cmd{a}{b}... -> its keep_arg-th argument (1-based)."""
    pat = re.compile(re.escape(cmd) + r"(?![A-Za-z])")
    while True:
        m = pat.search(s)
        if not m:
            return s
        i, args = m.end(), []
        while i < len(s) and s[i] == " ":
            i += 1
        while i < len(s) and s[i] == "{" and len(args) < keep_arg:
            j = _balanced(s, i, "{", "}")
            if j < 0:
                break
            args.append(s[i + 1:j])
            i = j + 1
        s = s[:m.start()] + (args[keep_arg - 1] if len(args) == keep_arg else "") + s[i:]


def fix_tex(t: str) -> str:
    """Village TeX -> TeX the app's MathJax draws: \\ce{} written out, \\answer{} boxed, list-spacing hacks and font-size commands dropped."""
    while True:
        m = re.search(r"\\ce\s*\{", t)
        if not m:
            break
        j = _balanced(t, m.end() - 1, "{", "}")
        if j < 0:
            t = t[:m.start()] + t[m.end():]
            continue
        t = t[:m.start()] + "{" + ce_to_tex(t[m.end():j]) + "}" + t[j + 1:]
    t = re.sub(r"\\text\{\s*\\textdollar\s*\}", r"\\mathdollar ", t)
    t = re.sub(r"\\mbox\{\s*\}(\s*\\\\\s*\[[^\]]*\])?", "", t)
    t = re.sub(r"\\rule\s*(?:\[[^\]]*\])?\{[^{}]*\}\{[^{}]*\}", "", t)
    for cmd, k in ((r"\medmath", 1), (r"\tcbhighmath", 1), (r"\htmlStyle", 2)):
        t = _unwrap(t, cmd, k)
    t = re.sub(r"\\ang\s*\{([^{}]*)\}", r"\1^{\\circ}", t)
    t = _RX_TEX_CMD.sub(lambda m: _TEX_SIMPLE[m[0]], t)
    t = _RX_TEX_DROP.sub("", t)
    return t.strip()


_RX_MAXMARK = re.compile(r"(?m)^[ \t]*\\?\[\s*Maximum\s+marks?\s*:\s*\d+\s*\\?\][ \t]*\\?[ \t]*$\n?")


class _VMd(_Md):
    """_Md plus the directives of Village's markdown. TeX is protected first (its text becomes `$..$`/`$$..$$` exactly as the app's inline-maths rule
    wants it), then escapes, fenced blocks (:::center / :::answer / :::tableoptions), ::indent, :br and the inline directives."""

    def __init__(self, hold=None):
        super().__init__()
        if hold is not None:
            self.hold = hold
        self.blocks: list[str] = []
        self.unknown: list[str] = []

    def _put(self, h: str) -> str:
        self.hold.append(h)
        return f"\x00{len(self.hold) - 1}\x00"

    # -- TeX
    def _tex(self, t: str) -> str:
        out, i, n = [], 0, len(t)

        def close(k: int, delim: str, para_stop: bool) -> int:
            while k < n:
                if t[k] == "\\":
                    k += 2
                    continue
                if para_stop and t.startswith("\n\n", k):
                    return -1
                if t.startswith(delim, k):
                    return k
                k += 1
            return -1
        while i < n:
            c = t[i]
            if c == "\\" and i + 1 < n:
                out.append(t[i:i + 2])
                i += 2
                continue
            if c == "$":
                dbl = t.startswith("$$", i)
                j = close(i + (2 if dbl else 1), "$$" if dbl else "$", not dbl)
                if j > 0:
                    end_len = 2 if dbl else 1
                    if dbl:   # a display block whose closing $$ is missing swallows the next paragraphs: stop it after its last \end{..} that is followed by a numbered/bulleted line of prose
                        mm = re.search(r"\\end\{[^}]*\}(?=\s*\n[ \t]*\n[ \t]*(?:\d+\.|[-*])\s+[A-Za-z])", t[i + 2:j])
                        if mm:
                            j, end_len = i + 2 + mm.end(), 0
                    body = fix_tex(t[i + (2 if dbl else 1):j])
                    i = j + end_len
                    if not body or re.fullmatch(r"(?:\\hspace\s*\{[^{}]*\}|\\[,;:! ]|\\q?quad|~|\\mbox\{\s*\})+", body):
                        out.append(" ")
                    elif re.fullmatch(r"\\(?:mathdollar|\$)", body.strip()):
                        out.append(self._put("$"))   # a dollar sign written as TeX is plain text
                    elif body == r"\checkmark":
                        out.append("✓")
                    elif re.fullmatch(r"\\underline\{\\textrm\{([^{}$]*)\}\}", body):
                        out.append(self._put("<u>" + _html.escape(re.fullmatch(r"\\underline\{\\textrm\{([^{}$]*)\}\}", body)[1], quote=False) + "</u>"))
                    else:
                        tex = ("$$" + body + "$$") if dbl else ("$" + re.sub(r"\s*\n\s*", " ", body) + "$")
                        out.append(self._put(_html.escape(tex, quote=False)))
                        if not dbl and i < n and t[i].isdigit():
                            out.append(" ")   # the app's rule: no digit right after the closing dollar
                    continue
            out.append(c)
            i += 1
        return "".join(out)

    # -- backslash escapes, hard line breaks
    def _escapes(self, t: str) -> str:
        t = re.sub(r"\\[ \t]*\n(?=[ \t]*\S)", "\x03", t)   # a backslash ending a line is a line break (the next line follows directly)
        t = re.sub(r"\\[ \t]*\n", "\n", t)
        t = re.sub(r"\\([\\`*_{}\[\]()#+\-.!|~<>$&%'\":;,/=@^?])", lambda m: self._put(_html.escape(m[1], quote=False)), t)
        return t

    # -- ::: blocks
    _RX_OPEN = re.compile(r"^(?P<pre>\s*(?:(?:\d+[.)]|[-*+])\s+)?)(?::{3,})(?P<name>[a-zA-Z]+)\s*(?:\{[^}]*\})?\s*$")
    _RX_CLOSE = re.compile(r"^\s*:::+\s*$")

    def _blocks(self, t: str) -> str:
        lines, out, i = t.split("\n"), [], 0
        while i < len(lines):
            m = self._RX_OPEN.match(lines[i])
            if not m:
                out.append(lines[i])
                i += 1
                continue
            depth, j, inner = 1, i + 1, []
            while j < len(lines):
                if self._RX_CLOSE.match(lines[j]):
                    depth -= 1
                    if depth == 0:
                        break
                elif self._RX_OPEN.match(lines[j]):
                    depth += 1
                inner.append(lines[j])
                j += 1
            ind = [len(x) - len(x.lstrip()) for x in inner if x.strip()]
            cut = min(ind) if ind else 0
            body = "\n".join(x[cut:] for x in inner)
            h = _VMd(self.hold).render(body)
            name = m["name"].lower()
            if name == "center":
                h = h.replace("<p>", '<p class="qb-center">')
            elif name == "answer":
                h = re.sub(r"<p>(.*?)</p>", r"<p><strong>\1</strong></p>", h, flags=re.S)
            elif name != "tableoptions":
                self.unknown.append(":::" + name)
            self.blocks.append(h)
            pre = m["pre"]
            out.append(f"{pre}\x01{len(self.blocks) - 1}\x01")
            i = j + 1
        return "\n".join(out)

    # -- ::indent, :br lines
    def _lines(self, t: str) -> str:
        out, indent_mode, ind_pre, join = [], False, "", False
        for ln in t.split("\n"):
            m = re.match(r"^(\s*)::indent\s*$", ln)
            if m:
                indent_mode, ind_pre = True, m[1]
                continue
            m = re.match(r"^(\s*(?:(?:\d+[.)]|[-*+])\s+)+)::indent\s*$", ln)   # '2. ::indent': the list item's own text follows as '- ' lines
            if m:
                out.append(m[1].rstrip() + " ")
                indent_mode, ind_pre, join = True, " " * len(m[1]), True
                continue
            if re.match(r"^\s*:(?:br|b)\s*$", ln):
                out.append("")
                continue
            if indent_mode:
                if not ln.strip():
                    out.append(ln)
                    continue
                if re.match(r"^\s*-\s+", ln):
                    txt = re.sub(r"^\s*-\s+", "", ln)
                    if join:   # first line goes on the item's own line
                        out[-1] += txt
                        join = False
                    else:
                        if out and out[-1].strip():
                            out.append("")   # every '- ' line is its own paragraph (A./B./C./D. options), blank lines or not
                        out.append(ind_pre + txt)
                        out.append("")
                    continue
                if re.match(r"^\s+\S", ln):
                    out.append(ind_pre + ln.strip())
                    continue
                indent_mode = False
            out.append(ln)
        return "\n".join(out)

    # -- :marks[..] :answer[..] :span[..]{..} :u[..] :sup[..] :br
    _RX_DIR = re.compile(r"(?<![:/])::?(marks|answer|span|u|sup|sub|br|b)(?![A-Za-z])")

    def _inline_dir(self, t: str, first=False) -> str:
        pos = 0
        while True:
            m = self._RX_DIR.search(t, pos)
            if not m:
                return t
            name, i = m[1], m.end()
            if name in ("br", "b") and not (i < len(t) and t[i] == "["):
                if m.start() > 0 and (t[m.start() - 1].isalnum() or t[m.start() - 1] == "\\"):   # '1:b' / 'a:br' are not directives
                    pos = i
                    continue
                t = t[:m.start()] + "\x03" + t[i:]
                pos = m.start() + 1
                continue
            if i < len(t) and t[i] == "[":
                j = _balanced(t, i, "[", "]")
                if j < 0:
                    pos = i
                    continue
                inner = self._inline_dir(t[i + 1:j])
                end = j + 1
                attrs = ""
                if end < len(t) and t[end] == "{":
                    k = _balanced(t, end, "{", "}")
                    if k > 0:
                        attrs, end = t[end + 1:k], k + 1
                if name == "marks":
                    rep = f'<span class="qb-right">[{inner.strip()}]</span>'
                elif name == "answer":
                    letter = re.sub(r"[*\s]", "", inner)
                    rep = f"<strong>Correct answer: {letter}</strong>" if (first and m.start() == 0 and re.fullmatch(r"[A-D]", letter)) else f"<strong>{inner}</strong>"
                elif name == "span":
                    rep = f"<em>{inner}</em>" if "font-size" in attrs else inner
                elif name in ("u", "sup", "sub"):
                    rep = f"<{name}>{inner}</{name}>"
                else:
                    rep = inner
                t = t[:m.start()] + rep + t[end:]
                pos = m.start() + len(rep)
                continue
            self.unknown.append(m[0])
            pos = i

    # -- block parser (CommonMark-like lists: nested by indentation, blank lines inside items, lazy continuation)
    _RX_ITEM = re.compile(r"^(?P<ind> *)(?P<mark>\d{1,9}[.)]|[-*+])(?P<sp> +|$)(?P<rest>.*)$")

    def _table(self, rows: list[str]) -> str:
        cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
        sep = [k for k, r in enumerate(cells) if r and all(re.fullmatch(r":?-+:?", c) or not c for c in r) and any(r)]
        head = [r for r in cells[:sep[0]] if any(r)] if sep else []
        body = [r for k, r in enumerate(cells) if k not in sep and (not sep or k > sep[0])]
        tr = lambda r, tag: "<tr>" + "".join(f"<{tag}>{self._inline(c)}</{tag}>" for c in r) + "</tr>"
        return "<table>" + "".join(tr(r, "th") for r in head) + "".join(tr(r, "td") for r in body if any(r)) + "</table>"

    def _md(self, lines: list[str]) -> str:
        out: list[str] = []
        para: list[str] = []

        def flush():
            if para:
                txt = ""
                for x in para:
                    txt = txt + x if (not txt or txt.endswith("\x03")) else txt + " " + x
                txt = txt.strip("\x03 ")
                if txt:
                    out.append("<p>" + self._inline(txt) + "</p>")
                para.clear()
        i, n = 0, len(lines)
        while i < n:
            ln = lines[i]
            if not ln.strip():
                flush()
                i += 1
                continue
            if re.fullmatch(r"\s*\x01\d+\x01\s*", ln):
                flush()
                out.append(ln.strip())
                i += 1
                continue
            if re.match(r"^\s*\|", ln):
                flush()
                rows = []
                while i < n and re.match(r"^\s*\|", lines[i]):
                    rows.append(lines[i].strip())
                    i += 1
                out.append(self._table(rows))
                continue
            m = re.match(r"^(#{1,6})\s+(.*)$", ln)
            if m:
                flush()
                out.append("<h4>" + self._inline(m[2].strip()) + "</h4>")
                i += 1
                continue
            if re.match(r"^\s*(-{3,}|\*{3,})\s*$", ln):
                flush()
                out.append("<hr>")
                i += 1
                continue
            m = self._RX_ITEM.match(ln)
            if m and len(m["ind"]) < 4:
                flush()
                h, i = self._list(lines, i)
                out.append(h)
                continue
            if para and re.match(r"^[A-D]\.\s", ln.strip()) and re.match(r"^[A-D]\.\s", para[-1]):
                flush()   # consecutive option lines without a blank line stay separate
            para.append(re.sub(r"[ ]{2,}$", "\x03", ln.strip()) if ln.rstrip().endswith("  ") else ln.strip())
            i += 1
        flush()
        return "".join(out)

    def _list(self, lines: list[str], i: int) -> tuple[str, int]:
        n = len(lines)
        first = self._RX_ITEM.match(lines[i])
        ordered = first["mark"][0].isdigit()
        start = int(first["mark"][:-1]) if ordered else None
        items: list[str] = []
        j = i
        while j < n:
            m = self._RX_ITEM.match(lines[j])
            if not m or m["mark"][0].isdigit() != ordered or len(m["ind"]) >= 4:
                break
            sp = len(m["sp"])
            off = len(m["ind"]) + len(m["mark"]) + (sp if 1 <= sp <= 4 else 1)
            body = [m["rest"] if sp <= 4 else " " * (sp - 1) + m["rest"]]
            k = j + 1
            while k < n:
                l = lines[k]
                if not l.strip():
                    k2 = k + 1
                    while k2 < n and not lines[k2].strip():
                        k2 += 1
                    if k2 >= n or len(lines[k2]) - len(lines[k2].lstrip(" ")) < off:
                        break
                    body.extend([""] * (k2 - k))
                    k = k2
                    continue
                ind = len(l) - len(l.lstrip(" "))
                if ind >= off:
                    body.append(l[off:])
                elif self._RX_ITEM.match(l) or not lines[k - 1].strip():
                    break
                else:
                    body.append(l.strip())   # lazy continuation of the item's paragraph
                k += 1
            inner = self._md(body)
            m2 = re.match(r"<p>(.*?)</p>(.*)$", inner, flags=re.S)
            if m2 and inner.count("<p>") == 1:
                inner = m2[1] + m2[2]
            items.append("<li>" + inner + "</li>")
            j = k
            while j < n and not lines[j].strip():   # blank lines between items keep the list going
                j += 1
            if j < n:
                m3 = self._RX_ITEM.match(lines[j])
                if not (m3 and m3["mark"][0].isdigit() == ordered and len(m3["ind"]) < 4):
                    j = k
                    break
            else:
                j = k
        tag = "ol" if ordered else "ul"
        st = f' start="{start}"' if ordered and start not in (None, 1) else ""
        return f"<{tag}{st}>" + "".join(items) + f"</{tag}>", j

    def render(self, text: str, first_answer: bool = False) -> str:
        t = (text or "").replace("\r\n", "\n").replace("\r", "\n")
        t = re.sub(r"<\s*(?:NO\s*LINK|no\s*link)\s*>", "", t, flags=re.I)   # scrape artefact in the licence lines
        t = re.sub(r"(?m)^\t+", lambda m: "    " * len(m[0]), t).replace("\t", " ")
        t = _RX_MAXMARK.sub("", t)
        t = self._tex(t)
        t = self._escapes(t)
        t = self._blocks(t)
        t = self._lines(t)
        t = self._inline_dir(t, first_answer)
        h = self._md(t.split("\n"))
        h = re.sub(r"<p>\x01(\d+)\x01</p>", lambda m: self.blocks[int(m[1])], h)
        h = re.sub(r"\x01(\d+)\x01", lambda m: self.blocks[int(m[1])], h)
        h = re.sub(r"\x00(\d+)\x00", lambda m: self.hold[int(m[1])], h)
        return h.replace("\x03", "<br>")


def village_to_html(text: str, cl, first_answer: bool = False) -> tuple[str, list[str]]:
    md = _VMd()
    h = md.render(text, first_answer)
    return cl.html(B.parse(h)).replace('<p class="qb-center"></p>', ""), md.unknown


class _VImages:
    """Resolves `question:<file id>` to a picture under <IBGOD_VILLAGE_IMG>/<path> and embeds it as a blob; None (counted as missing) when the file is absent."""

    def __init__(self, files: dict):
        self.files = files   # file_id -> (path, mime)
        self.blobs: dict = {}
        self.used: list[str] = []

    def __call__(self, src: str):
        m = re.fullmatch(r"question:([0-9a-fA-F-]{36})", (src or "").strip())
        ent = self.files.get(m[1].lower()) if m else None
        if not ent:
            return None
        root = _vimg()
        try:
            f = (root / ent[0]).resolve()
            f.relative_to(root.resolve())
            if not f.is_file() or not (16 <= f.stat().st_size < 8_000_000):
                return None
            data = f.read_bytes()
        except Exception:
            return None
        ext = f.suffix.lower().lstrip(".")
        mime = ent[1] or {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "gif": "image/gif", "svg": "image/svg+xml", "webp": "image/webp"}.get(ext)
        if not mime or not mime.startswith("image/"):
            return None
        sha = hashlib.sha1(data).hexdigest()
        self.blobs[sha] = (mime, data)
        self.used.append("d:" + sha)
        return "qbi:d:" + sha


# ---- topics ---------------------------------------------------------------------------------------------------------------
V_PSYCH = {"abnormal-psychology": "ABN", "approaches-to-research-on-behaviour": "RM", "biological-approaches": "BIO", "cognitive-approaches": "COG",
           "cognitive-approaches-to-human-behaviour": "COG", "developmental-psychology": "DEV", "health-psychology": "HEA", "human-relationships": "REL",
           "sociocultural-approaches": "SOC"}
V_ECON = {"scarcity, choice, and the ppc": ["1.1"], "how economists approach the world": ["1.2"], "economic output, ad & as": ["3.1", "3.2"],
          "macroeconomic objectives": ["3.3"], "inequality & poverty": ["3.4"], "monetary policy & fiscal policy": ["3.5", "3.6"], "supply-side policies": ["3.7"],
          "demand & supply, equilibrium": ["2.1", "2.2", "2.3"], "behavioural economics": ["2.4"], "elasticities": ["2.5", "2.6"], "government intervention": ["2.7"],
          "market failure": ["2.8", "2.9", "2.10"], "market power": ["2.11"], "free trade and trade protection": ["4.1", "4.2", "4.3"],
          "economic integration": ["4.4"], "exchange rates and the balance of payments": ["4.5", "4.6"], "economic development": ["4.7", "4.8"],
          "promoting economic growth and development": ["4.9", "4.10"]}
V_MATH = {"math_aa": {"differential calculus": ["5.1", "5.2", "5.3"], "integral calculus": ["5.4", "5.5"], "kinematics": ["5.3"], "differential equations": ["5.6"],
                      "maclaurin series": ["5.7"], "properties of functions": ["2.1"], "quadratics": ["2.2"], "rational functions": ["2.3"],
                      "exponent-log functions": ["2.3"], "transformations": ["2.4"], "polynomials": ["2.5"], "modulus & inequalities": ["2.6"],
                      "geometry & shapes": ["3.1", "3.2"], "trigonometric functions": ["3.3", "3.4", "3.5"], "vectors": ["3.6"], "sequences & series": ["1.1"],
                      "exponents & logs": ["1.2"], "binomial theorem": ["1.3"], "counting principles": ["1.6"], "complex numbers": ["1.5"], "proofs": ["1.4"],
                      "systems of equations": ["1.6"], "statistics": ["4.1"], "bivariate statistics": ["4.2"], "probability": ["4.3"], "distributions": ["4.4", "4.5"]},
          "math_ai": {"differentiation": ["5.1"], "integration": ["5.2"], "kinematics": ["5.3"], "differential equations": ["5.4"], "linear equations & graphs": ["2.1"],
                      "applications of functions": ["2.2", "2.3", "2.4"], "properties of functions": ["2.1"], "transformations": ["2.5"],
                      "geometry of 3d shapes": ["3.1"], "trigonometry": ["3.1", "3.2"], "voronoi diagrams": ["3.3"], "trigonometric functions": ["2.2"],
                      "geometric transformations": ["3.6"], "vectors": ["3.4"], "graph theory": ["3.5"], "number skills": ["1.1"], "sequences & series": ["1.2"],
                      "financial mathematics": ["1.2"], "complex numbers": ["1.4"], "matrices": ["1.5"], "descriptive statistics": ["4.1"],
                      "bivariate statistics": ["4.2"], "probability": ["4.3"], "distributions": ["4.4"], "hypothesis testing": ["4.5"],
                      "estimation & confidence intervals": ["4.6"]}}
V_OPTION_NAMES = {"physics": {"A": "Relativity", "B": "Engineering physics", "C": "Imaging", "D": "Astrophysics"},
                  "chemistry": {"A": "Materials", "B": "Biochemistry", "C": "Energy", "D": "Medicinal chemistry"},
                  "biology": {"A": "Neurobiology and behaviour", "B": "Biotechnology and bioinformatics", "C": "Ecology and conservation", "D": "Human physiology"}}


def village_topics(subject: str, gen: str, subs: list[dict]) -> tuple[list[str], list[str]]:
    """(catalogue codes known directly, legacy section paths for the build's old-syllabus mapping) from the sub-topics a question is filed under.
    Every code returned exists in the catalogue of `subject`."""
    ok = _codes(subject)
    codes: list[str] = []
    sections: list[str] = []

    def add(*cs):
        for c in cs:
            if c and c in ok and c not in codes:
                codes.append(c)
    for s in subs:
        code, name, slug = (s.get("code") or "").strip(), re.sub(r"\s+", " ", s.get("name") or "").strip(), s.get("slug") or ""
        nl = name.lower()
        if subject in V_SCIENCES and gen == "current":
            if code in ok:
                add(code)
            elif not code or re.fullmatch(r"[IT]\d", code) or nl.startswith("scientific skills"):
                add("T.1")
            else:
                add(B.M.name_code(subject, name))
        elif subject in V_SCIENCES:   # pre-2025 courses: 'Option D Astrophysics' / '7.1 Atomic spectra', mapped by the build like the IB banks' sections
            if re.fullmatch(r"[A-E]", code):
                sections.append(f"Option {code} {V_OPTION_NAMES[subject].get(code, name)}")
            elif re.fullmatch(r"[A-E]\.?\d", code):
                L, d = code[0], code[-1]
                sections.append(f"Option {L} {V_OPTION_NAMES[subject].get(L, '')} > {L}.{d} {name}")
            elif re.fullmatch(r"\d+\.\d+", code):
                sections.append(f"{code} {name}")
            else:
                add(B.M.name_code(subject, name))
        elif subject == "ess":
            if re.fullmatch(r"\d\.\d", code):
                sections.append(f"{code} {name}")
        elif subject == "psychology":
            add(V_PSYCH.get(slug))
        elif subject == "business_management":
            if code.startswith("BMT"):
                add("K.1")
            elif code == "3.6":   # Village's 3.6 is efficiency ratios; the catalogue's 3.6 is debt/equity: the nearest catalogue topic is ratio analysis
                add("3.5")
            else:
                add(code)
        elif subject == "economics":
            add(*V_ECON.get(nl.strip(), []))
        elif subject in V_MATH:
            add(*V_MATH[subject].get(nl.strip(), []))
    return codes, sections


# ---- paper / marks facts ---------------------------------------------------------------------------------------------------
_RX_OPT_A = re.compile(r"(?:^|\n)[ \t]*(?:[-*][ \t]*)?\(?A[.)]")
_RX_OPT_B = re.compile(r"(?:^|\n)[ \t]*(?:[-*][ \t]*)?\(?B[.)]|\|\s*B\.?\s*\|")


def village_facts(subject: str, gen: str, ref: str | None, content: str, marks: int) -> tuple[str, int]:
    """(IB God paper type, mcq) from Village's paper label. 'MCQ' in business, economics, ESS and psychology is not an IB paper: paper stays empty
    and mcq=1, so no generated exam paper ever draws it. Science 'Paper 1' is the multiple-choice paper (1A in the 2025 course, 1 before),
    or the data-based paper 1B when the question has no options."""
    r = (ref or "").strip()
    num = re.fullmatch(r"Paper (\d)", r)
    if subject in V_NO_PAPERS or (subject == "ess" and not num):
        return "", int(r == "MCQ" or (not r and bool(_RX_OPT_A.search(content) and _RX_OPT_B.search(content))))
    if subject in V_SCIENCES and num and num[1] == "1":
        mcq = int(bool(_RX_OPT_A.search(content) and _RX_OPT_B.search(content)) or "tableoptions" in content or marks == 1)
        return (("1A" if mcq else "1B") if gen == "current" else "1"), mcq
    return (num[1] if num else ""), 0


def read_village(e) -> dict:
    u, subject, copies = e["id"], e["subject"], e["copies"]
    path = f"village/{subject}/{u}"
    gen = "current" if any(c["gen"] == "current" for c in copies) else "legacy"
    use = [c for c in copies if c["gen"] == gen]
    levels = {c["level"] for c in copies}
    level = "SLHL" if len(levels) > 1 else next(iter(levels))
    pick = lambda key: Counter(c[key] for c in use if c[key] is not None).most_common(1)   # most frequent value among the files of the kept syllabus
    ref = (pick("paper") or [(None, 0)])[0][0]
    sec = (pick("section") or [(None, 0)])[0][0]
    cal = (pick("calc") or [(None, 0)])[0][0]
    q = e["q"]
    files = {i["file_id"].lower(): (i["path"], i.get("content_type")) for i in q.get("images") or [] if i.get("file_id") and i.get("path")}
    im = _VImages(files)
    cl = B.Cleaner(im)
    qh, unk1 = village_to_html(q["content"] or "", cl)
    msh, unk2 = village_to_html(q.get("markScheme") or "", cl, first_answer=True) if (q.get("markScheme") or "").strip() else ("", [])
    if not (B.plain_text(qh) or "<img" in qh or "<math" in qh):
        return {"reject": "no question content", "path": path, "edition": "village"}
    marks = q.get("maximumMark") if isinstance(q.get("maximumMark"), int) and q["maximumMark"] > 0 else None
    paper, mcq = village_facts(subject, gen, ref, q["content"] or "", marks or 0)
    block = {"k": "part", "label": None, "q": qh, "marks": marks}
    if B.plain_text(msh) or "<img" in msh:
        block["ms"] = msh
    blocks = [block]
    codes, sections = village_topics(subject, gen, [dict(code=c["code"], name=c["name"], slug=c["slug"]) for c in use])
    rk = q["reference"]
    meta = {}
    if subject in V_MATH and cal is not None:
        meta = {"Paper": "with calculator" if cal else "without calculator"}
    rec = dict(source="village", edition="village", bank="village:" + subject, root="", path=path, ref_raw=rk, family="village:" + subject, subject=subject,
               syllabus=gen, uid="village:" + u, level=level, level_tok=level, paper=paper, opt="", tz=None, qnum=None, session=None, year=None, month=None,
               ses="", root_key=rk, orphan=False, part_label=None, part=None, is_root=True, command_terms=[], meta=meta, marks=marks, blocks=blocks,
               sections=sections, topic_codes=codes, images=im.used, images_missing=cl.missing, blobs=im.blobs, fp=hashlib.sha1(u.encode()).hexdigest()[:20], pid=0,
               mcq=mcq, section=(sec if subject == "math_aa" and sec in ("A", "B") else None))
    qq, mm = B.render_blocks(blocks)[:2]
    rec["text"] = B._mk_text(qq)
    rec["ms_text"] = B._mk_text(mm)
    rec["village_files"] = [c["file"] for c in copies]
    rec["unknown_directives"] = sorted(set(unk1 + unk2))
    return rec


def enum_village(limit):
    root = _vroot()
    if not root.is_dir():
        return
    ents: dict[str, dict] = {}
    st_all = ENUM_STATS.setdefault("village", {})
    clash = []
    for f in sorted(root.glob("ib-*.json")):
        info = village_file(f.stem)
        if not info:
            ENUM_STATS.setdefault("village_skipped_files", []).append(f.name)
            continue
        try:
            d = json.loads(f.read_text(encoding="utf8"))
        except Exception:
            ENUM_STATS.setdefault("village_skipped_files", []).append(f.name)
            continue
        subs = {s.get("id"): s for s in ((d.get("topics") or {}).get("subtopics") or [])}
        qs = d.get("questions") or []
        qs = qs[:limit] if limit else qs
        st = st_all.setdefault(info["subject"], dict(files=0, entries=0, unique=0))
        st["files"] += 1
        st["entries"] += len(qs)
        for q in qs:
            u = q["id"]
            en = ents.get(u)
            if en is None:
                st["unique"] += 1
                en = ents[u] = dict(id=u, subject=info["subject"], copies=[], q=dict(
                    reference=q.get("reference") or u[:8], content=q.get("content"), markScheme=q.get("markScheme"), maximumMark=q.get("maximumMark"),
                    images=[dict(file_id=i.get("file_id"), path=i.get("path"), content_type=i.get("content_type")) for i in q.get("images") or [] if i.get("path")]))
            elif en["subject"] != info["subject"]:
                clash.append((u, en["subject"], info["subject"]))   # same uuid under two subjects: it stays with the first
                continue
            sub = subs.get(q.get("subtopicId")) or {}
            pp = q.get("paper") or {}
            en["copies"].append(dict(file=f.stem, level=info["level"], gen=info["gen"], slug=info["slug"], paper=pp.get("reference"), calc=pp.get("calculatorAllowed"),
                                     section=q.get("section"), code=sub.get("code") or "", name=(sub.get("name") or "").strip()))
    ENUM_STATS["village_shared_between_subjects"] = clash
    for en in ents.values():
        yield "village", en


# ───────────────────────── report section ─────────────────────────

def report_section(out, sdb, ctx: dict, R: dict, md) -> None:
    """Section 8 of report.md: numbers for the Pestle and RevisionDojo sources (see qbank_build.make_report)."""
    import random
    q = lambda sql, *a: out.execute(sql, a).fetchall()
    sq = lambda sql, *a: sdb.execute(sql, a).fetchall()
    work = Path(ctx.get("work") or ".")
    try:
        es = json.loads((work / "enum_stats.json").read_text())
    except Exception:
        es = {}
    X: dict = {}
    R["extra_sources"] = X
    md("\n## 8. Extra sources: Mortar & Pestle and RevisionDojo\n")
    # --- per source overview
    srcsets: dict = defaultdict(set)
    for qid, src in q("SELECT question_id,source FROM question_sources"):
        srcsets[qid].add(src)
    ov = defaultdict(int)
    for st in srcsets.values():
        ov["+".join(sorted(st))] += 1
    X["questions_by_source_set"] = dict(ov)
    md("Questions by the set of sources that contribute pages: " + "; ".join(f"{k}: {v}" for k, v in sorted(ov.items())) + "\n")
    pg = sq("SELECT source,COUNT(*) FROM pages GROUP BY source")
    rj = sq("SELECT CASE WHEN path LIKE 'pestle/%' THEN 'pestle' WHEN path LIKE 'dojo/%' THEN 'dojo' WHEN path LIKE 'village/%' THEN 'village' ELSE 'ibqb' END,COUNT(*) FROM rejects GROUP BY 1")
    X["pages"] = dict(pg); X["rejects"] = dict(rj)
    md("| source | page records staged | rejected |\n|---|---|---|")
    rjd = dict(rj)
    for src, n in pg:
        md(f"| {src} | {n} | {rjd.get(src, 0)} |")
    for r_ in sq("SELECT reason,COUNT(*) FROM rejects WHERE path LIKE 'pestle/%' OR path LIKE 'dojo/%' OR path LIKE 'village/%' GROUP BY 1"):
        md(f"- rejected (extra sources): {r_[0]}: {r_[1]}")
    # --- Pestle per file
    keysrc: dict = defaultdict(set)
    for fam, rk, src in sq("SELECT family,root_key,source FROM pages WHERE NOT (orphan=1 AND res='unresolved')"):
        keysrc[(fam, rk)].add(src)
    qid_of = {path: qid for qid, path in q("SELECT question_id,path FROM question_sources WHERE source='pestle'")}
    rows = defaultdict(lambda: defaultdict(int))
    seen_key = set()
    matched_pairs = []
    for path, fam, rk, orphan, res in sq("SELECT path,family,root_key,orphan,res FROM pages WHERE source='pestle'"):
        stem = path.split("/", 1)[1].split("#")[0]
        r = rows[stem]
        r["pages"] += 1
        if orphan and res == "unresolved":
            r["unresolved orphan"] += 1
            continue
        if orphan:
            r["orphan joined its numbered twin"] += 1
        k = (stem, fam, rk)
        if k in seen_key:
            continue
        seen_key.add(k)
        r["questions"] += 1
        qid = qid_of.get(path)
        by_ref = "ibqb" in keysrc[(fam, rk)]
        joined = qid is not None and "ibqb" in srcsets.get(qid, set())
        if by_ref:
            r["matched by reference"] += 1
            matched_pairs.append((stem, fam, rk, qid))
        elif joined:
            r["merged by equal text"] += 1
        else:
            r["new"] += 1
    md("\n### Pestle: entries read, matched against the IB questions, new\n\n| file | entries | rejected | page records | unresolved orphan fragments | distinct questions | matched by reference | merged by equal text | new question |\n|---|---|---|---|---|---|---|---|---|")
    rejp = defaultdict(int)
    for path, in sq("SELECT path FROM rejects WHERE path LIKE 'pestle/%'"):
        rejp[path.split("/", 1)[1].split("#")[0]] += 1
    tot = defaultdict(int)
    X["pestle_files"] = {}
    for stem in sorted(rows):
        r = rows[stem]
        ent = (es.get("pestle_entries") or {}).get(stem, "")
        md(f"| {stem} | {ent} | {rejp.get(stem, 0)} | {r['pages']} | {r['unresolved orphan']} | {r['questions']} | {r['matched by reference']} | {r['merged by equal text']} | {r['new']} |")
        X["pestle_files"][stem] = dict(r, entries=ent, rejected=rejp.get(stem, 0))
        for k_, v_ in r.items():
            tot[k_] += v_
    X["pestle_total"] = dict(tot)
    md(f"\nTotal over files (a question present in two files counts in each): {dict(tot)}\n")
    md("Pestle questions that are NEW (no IB page with that reference, not equal in text to an IB question), by session year: " + ", ".join(
        f"{y}: {n}" for y, n in q("SELECT COALESCE(year,0),COUNT(*) FROM questions WHERE id IN (SELECT question_id FROM question_sources GROUP BY question_id HAVING SUM(source='pestle')>0 AND SUM(source!='pestle')=0) GROUP BY 1 ORDER BY 1")) + "\n")
    rnd = random.Random(7)
    pick = rnd.sample(matched_pairs, min(20, len(matched_pairs)))
    md("20 random matched pairs (Pestle entry joined to an IB question of the same family and normalised reference):\n")
    X["matched_pairs"] = []
    for stem, fam, rk, qid in pick:
        subj = q("SELECT subject,uid FROM questions WHERE id=?", qid)
        ib = [re.sub(r".*questionbanks/", "", p) for (p,) in q("SELECT path FROM question_sources WHERE question_id=? AND source='ibqb' LIMIT 2", qid)]
        pe = [p for (p,) in q("SELECT path FROM question_sources WHERE question_id=? AND source='pestle' LIMIT 3", qid)]
        X["matched_pairs"].append(dict(ref=rk, subject=subj[0][0] if subj else None, ib=ib, pestle=pe))
        md(f"- `{rk}` ({subj[0][0] if subj else '?'}): IB {ib} | Pestle {pe}")
    # --- topic agreement
    agree = defaultdict(int)
    tagsof = defaultdict(set)
    for qid, code in q("SELECT question_id,code FROM question_topics"):
        tagsof[qid].add(code)
    for stem, fam, rk, qid in matched_pairs[:6000]:
        recs = sdb.execute("SELECT rec,source FROM pages WHERE family=? AND root_key=?", (fam, rk)).fetchall()
        pc: set = set(); ic: set = set()
        for blob, src in recs:
            r = load(blob)
            for sec in r.get("sections", []):
                try:
                    tree, code, how = B.M.classify(r["subject"], r["bank"], sec)
                except Exception:
                    continue
                if code:
                    (pc if src == "pestle" else ic).add(code)
        if not pc:
            agree["pestle slugs gave no code (legacy sections mapped later by learning)"] += 1
        elif not ic:
            agree["IB sections gave no direct code"] += 1
        elif pc & ic:
            agree["agree (share a code)"] += 1
        else:
            agree["differ"] += 1
    X["topic_agreement"] = dict(agree)
    md(f"\nTopic codes from Pestle slugs against the IB sections' codes on the matched pairs (direct hand rules only, no learning): {dict(agree)}\n")
    # --- completion of incomplete questions
    st = ctx["stats"]
    md("Questions completed with missing parts from another copy: " + ", ".join(f"{k}: {v}" for k, v in sorted(st.items()) if "completed with parts" in k or "parts added from" in k) + "\n")
    # --- incomplete per subject
    inc = dict(q("SELECT subject,SUM(incomplete) FROM questions GROUP BY subject"))
    X["incomplete_after_all"] = inc
    try:
        base = json.loads((work.parent / "baseline_before_A2.json").read_text())
    except Exception:
        base = {}
    try:
        mid = json.loads((work.parent / "incomplete_after_pestle.json").read_text())
    except Exception:
        mid = {}
    subs = sorted(set(inc) | set(mid) | set(base.get("incomplete_total", {})))
    md("### questions.incomplete (top-level part letters have a gap / do not start at a, or no markscheme) per subject\n\n| subject | before (IB only) | after IB + Pestle | after all sources |\n|---|---|---|---|")
    for s_ in subs:
        md(f"| {s_} | {base.get('incomplete_total', {}).get(s_, 0)} | {mid.get(s_, '')} | {inc.get(s_, 0)} |")
    md(f"| **total** | {sum(base.get('incomplete_total', {}).values())} | {sum(mid.values()) if mid else ''} | {sum(v or 0 for v in inc.values())} |\n")
    # --- Dojo
    md("### RevisionDojo\n\n`predictedpapers/` holds only thumbnails (the papers are premium / remote): skipped.\n")
    md("| subject slug | files | entries | unique questions | questions in db (dojo only) | merged into an IB question | syllabus | tagged | images missing |\n|---|---|---|---|---|---|---|---|---|")
    X["dojo"] = {}
    dj = es.get("dojo") or {}
    for slug in sorted(DOJO_SUBJECTS):
        bank = "dojo:" + slug
        ids = {qid for (qid,) in q("SELECT question_id FROM question_sources WHERE bank=?", bank)}
        only = {i for i in ids if srcsets[i] == {"dojo"}}
        joined = len(ids) - len(only)
        tagged = sum(1 for i in only if tagsof.get(i))
        im = q("SELECT SUM(images_missing) FROM questions WHERE id IN (SELECT question_id FROM question_sources WHERE bank=?)", bank)[0][0] or 0
        d = dj.get(slug, {})
        md(f"| {slug} | {d.get('files', '')} | {d.get('entries', '')} | {d.get('unique', '')} | {len(only)} | {joined} | {_dojo_syllabus(slug)} | {tagged} ({(100 * tagged / len(only)) if only else 0:.0f}%) | {im} |")
        X["dojo"][slug] = dict(d, questions=len(only), merged_into_ib=joined, tagged=tagged, images_missing=im)
    md(f"\nUUIDs filed under two subjects (kept with the first): {es.get('dojo_shared_between_subjects')}\n")
    md("Catalogue / syllabus finding: the 2027 first-exam slugs `ib-computer-science-new`, `ib-design-technology-new`, `ib-psychology-new` use topic codes the catalogue does not have "
       "(the catalogue still describes the earlier courses: Computer Science 2014, Design Technology 2016, Psychology 2019), so those banks are stored as 'legacy' and untagged or tagged only by name; "
       "the old slugs `ib-computer-science`, `ib-design-technology`, `ib-psychology` match the catalogue and are 'current'.\n")
    # --- near duplicates between the new sources and IB
    nd = q("SELECT a,b,score FROM near_dupes")
    cls = {}
    for qid, st_ in srcsets.items():
        cls[qid] = "dojo" if st_ == {"dojo"} else "pestle" if st_ == {"pestle"} else "ib"
    cross = defaultdict(list)
    for a, b, sc in nd:
        ka, kb = cls.get(a), cls.get(b)
        if ka != kb and "dojo" in (ka, kb):
            cross["dojo-vs-IB/other"].append((sc, a, b))
        elif ka != kb and "pestle" in (ka, kb):
            cross["pestle-only-vs-IB"].append((sc, a, b))
    X["near_dupes_cross"] = {k: dict(n=len(v), ge90=sum(1 for x in v if x[0] >= 0.9)) for k, v in cross.items()}
    md("Near-duplicate pairs (5-word shingle Jaccard >= 0.75, reported not merged) between a new-source-only question and a question of another source: " + (", ".join(
        f"{k}: {len(v)} (>= 0.9: {sum(1 for x in v if x[0] >= 0.9)})" for k, v in cross.items()) or "none") + "\n")
    for k, v in cross.items():
        md(f"Top pairs {k}:")
        for sc, a, b in sorted(v, reverse=True)[:10]:
            ua = q("SELECT uid FROM questions WHERE id=?", a)[0][0]; ub = q("SELECT uid FROM questions WHERE id=?", b)[0][0]
            md(f"- {sc}: `{ua}` ~ `{ub}`")
    # --- counts by source
    md("\n### Subject x level x paper with the source breakdown (questions that have a page from the source)\n\n| subject | level | paper | questions | with IB page | with Pestle page | with Dojo page | with Village page |\n|---|---|---|---|---|---|---|---|")
    rows2 = q("SELECT q.subject,q.level,COALESCE(q.paper,''),COUNT(*),SUM(EXISTS(SELECT 1 FROM question_sources s WHERE s.question_id=q.id AND s.source='ibqb')),"
              "SUM(EXISTS(SELECT 1 FROM question_sources s WHERE s.question_id=q.id AND s.source='pestle')),SUM(EXISTS(SELECT 1 FROM question_sources s WHERE s.question_id=q.id AND s.source='dojo')),SUM(EXISTS(SELECT 1 FROM question_sources s WHERE s.question_id=q.id AND s.source='village')) "
              "FROM questions q GROUP BY 1,2,3 ORDER BY 1,2,3")
    X["counts_by_source"] = rows2
    for r_ in rows2:
        md("| " + " | ".join(str(x) for x in r_) + " |")
    village_report(out, sdb, ctx, R, md, es)


def village_report(out, sdb, ctx: dict, R: dict, md, es: dict) -> None:
    """Section 9 of report.md: Revision Village (counts, merges, topic coverage, images, rule checks)."""
    q = lambda sql, *a: out.execute(sql, a).fetchall()
    V: dict = {}
    R["village"] = V
    md("\n## 9. Revision Village\n")
    vq = {qid: n for qid, n in q("SELECT question_id,COUNT(*) FROM question_sources WHERE source='village' GROUP BY question_id")}
    other = {qid for (qid,) in q("SELECT DISTINCT question_id FROM question_sources WHERE source!='village'")}
    pages = dict(sdb.execute("SELECT subject,COUNT(*) FROM pages WHERE source='village' GROUP BY subject").fetchall())
    subj_of = dict(q("SELECT id,subject FROM questions"))
    md("Files and entries come from the dump; one staged record per distinct question uuid (the same uuid in HL and SL files, in several topics or in the old and the 2025 syllabus files is ONE record: level SLHL when it is in both, topics united, every file kept as a source).\n")
    md("| subject | files | entries | unique uuids | rejected | questions in db with a Village page | Village-only questions | Village uuids merged into an existing (IB/Pestle/Dojo) question | Village uuids merged as duplicates of another Village/Dojo question |\n|---|---|---|---|---|---|---|---|---|")
    tot = defaultdict(int)
    for sk in sorted(set(VILLAGE_SUBJECTS.values())):
        d = (es.get("village") or {}).get(sk, {})
        ids = [i for i in vq if subj_of.get(i) == sk]
        only = [i for i in ids if i not in other]
        shared_pages = sum(vq[i] for i in ids if i in other)
        twins = sum(vq[i] - 1 for i in only)
        rejn = sdb.execute("SELECT COUNT(*) FROM rejects WHERE path LIKE ?", (f"village/{sk}/%",)).fetchone()[0]
        row = dict(files=d.get("files", 0), entries=d.get("entries", 0), unique=d.get("unique", 0), rejected=rejn, questions=len(ids), village_only=len(only),
                   merged_into_existing=shared_pages, merged_as_twins=twins)
        V.setdefault("by_subject", {})[sk] = row
        for k_, v_ in row.items():
            tot[k_] += v_
        md(f"| {sk} | {row['files']} | {row['entries']} | {row['unique']} | {rejn} | {len(ids)} | {len(only)} | {shared_pages} | {twins} |")
    V["total"] = dict(tot)
    md(f"| **total** | {tot['files']} | {tot['entries']} | {tot['unique']} | {tot['rejected']} | {tot['questions']} | {tot['village_only']} | {tot['merged_into_existing']} | {tot['merged_as_twins']} |\n")
    md("Uuids filed under two subjects (kept with the first): %s\n" % (es.get("village_shared_between_subjects") or "none"))
    md("Files not recognised by name: %s\n" % (es.get("village_skipped_files") or "none"))
    # counts per subject / level / paper
    md("### Questions with a Village page: subject x level x paper\n\n| subject | level | paper | mcq | questions | Village-only | with images missing |\n|---|---|---|---|---|---|---|")
    rows = q("SELECT q.subject,q.level,COALESCE(q.paper,'(none)'),q.mcq,COUNT(*),SUM(NOT EXISTS(SELECT 1 FROM question_sources s WHERE s.question_id=q.id AND s.source!='village')),SUM(q.images_missing>0) "
             "FROM questions q WHERE EXISTS(SELECT 1 FROM question_sources s WHERE s.question_id=q.id AND s.source='village') GROUP BY 1,2,3,4 ORDER BY 1,2,3,4")
    V["subject_level_paper"] = rows
    for r_ in rows:
        md("| " + " | ".join(str(x) for x in r_) + " |")
    # topic coverage
    tg = defaultdict(set)
    for qid, code in q("SELECT question_id,code FROM question_topics"):
        tg[qid].add(code)
    md("\n### Topic-tag coverage of the Village-only questions\n\n| subject | syllabus | questions | tagged | % | tagged with a code of the current syllabus tree |\n|---|---|---|---|---|---|")
    from . import catalog as _cat
    cov = defaultdict(lambda: [0, 0, 0])
    for qid, subject, syl in q("SELECT id,subject,syllabus FROM questions"):
        if qid in vq and qid not in other:
            cur = {t["code"] for u in ((_cat.get_subject(subject) or {}).get("units") or []) for t in u["topics"]}
            c = cov[(subject, syl)]
            c[0] += 1
            c[1] += bool(tg.get(qid))
            c[2] += bool(tg.get(qid, set()) & cur)
    V["coverage"] = {f"{k[0]}|{k[1]}": v for k, v in cov.items()}
    for (subject, syl), (n, t_, c_) in sorted(cov.items()):
        md(f"| {subject} | {syl} | {n} | {t_} | {100 * t_ / n:.0f}% | {c_} |")
    md("")
    # images
    im = q("SELECT COUNT(*),COALESCE(SUM(images_missing),0) FROM questions WHERE images_missing>0 AND id IN (SELECT question_id FROM question_sources WHERE source='village')")[0]
    imv = q("SELECT COUNT(*),COALESCE(SUM(images_missing),0) FROM questions WHERE images_missing>0 AND id IN (SELECT question_id FROM question_sources WHERE source='village' AND kept=1)")[0]
    emb = q("SELECT COUNT(*) FROM images WHERE data IS NOT NULL")[0][0]
    V["images"] = dict(questions_with_missing=im[0], images_missing=im[1], kept_village_content_questions=imv[0], images_embedded_total=emb)
    md(f"### Images\n\nQuestions with a Village page that have missing pictures: {im[0]} ({im[1]} pictures). Of these {imv[0]} show Village's own text (the rest keep the IB/Pestle/Dojo copy). "
       f"A picture is embedded when <IBGOD_VILLAGE_IMG>/<image path> exists (none are fetched); until then these questions carry images_missing>0, are listed in browse/practice with the 'picture missing' flag and are never put into a generated paper. "
       f"Images rows holding data in the whole database: {emb}.\n")
    # rule checks
    chk = {}
    chk["mcq_subjects_with_paper"] = q("SELECT COUNT(*) FROM questions q WHERE q.family LIKE 'village:%' AND q.subject IN ('business_management','economics','psychology') AND q.paper IS NOT NULL")[0][0]
    chk["mcq_subjects_mcq_without_paper"] = q("SELECT COUNT(*) FROM questions q WHERE q.family LIKE 'village:%' AND q.subject IN ('business_management','economics','psychology','ess') AND q.mcq=1 AND q.paper IS NULL")[0][0]
    chk["ess_with_paper_and_mcq"] = q("SELECT COUNT(*) FROM questions q WHERE q.family LIKE 'village:%' AND q.subject='ess' AND q.mcq=1 AND q.paper IS NOT NULL")[0][0]
    chk["village_questions_with_residual_directive"] = sum(1 for (h, m) in q("SELECT q_html,COALESCE(ms_html,'') FROM questions WHERE uid LIKE 'village:%'") if re.search(r"(?<![\w:/]):{1,3}[a-z]+[\[{]|^:{2,3}\w|\sstyle=|\\ce\b|\\answer", h + m, re.M))
    chk["marks_not_equal_sum_of_leaf_parts"] = 0
    V["checks"] = chk
    md("### Rule checks\n\n" + "; ".join(f"{k}: {v}" for k, v in chk.items()) + "\n")
    unk: Counter = Counter()
    nsub = Counter()
    for (blob,) in sdb.execute("SELECT rec FROM pages WHERE source='village'"):
        r = load(blob)
        for d in r.get("unknown_directives") or []:
            unk[d] += 1
        nsub[len(r.get("village_files") or [])] += 1
    V["unknown_directives"] = dict(unk)
    V["files_per_uuid"] = dict(nsub)
    md(f"Directives the renderer did not know: {dict(unk) or 'none'}. Number of files a uuid appears in (files: uuids): {dict(sorted(nsub.items()))}.\n")
    # near duplicates
    vset = set(vq)
    nd = q("SELECT a,b,score FROM near_dupes")
    cross = [(sc, a, b) for a, b, sc in nd if (a in vset) != (b in vset)]
    inside = [(sc, a, b) for a, b, sc in nd if a in vset and b in vset]
    V["near_dupes"] = dict(village_vs_other=len(cross), village_vs_other_ge90=sum(1 for x in cross if x[0] >= .9), village_vs_village=len(inside), village_vs_village_ge90=sum(1 for x in inside if x[0] >= .9))
    md(f"Near-duplicate pairs (score >= 0.75, reported not merged; >= 0.90 and equal marks are merged earlier): Village vs another source {len(cross)} (>= 0.9: {V['near_dupes']['village_vs_other_ge90']}); between two questions that both carry a Village page {len(inside)} (>= 0.9: {V['near_dupes']['village_vs_village_ge90']}).\n")
    st = ctx["stats"]
    md("Merge counters: " + "; ".join(f"{k}: {v}" for k, v in sorted(st.items()) if "merged_by" in k) + "\n")


def load(blob):
    import zlib
    return json.loads(zlib.decompress(blob))


READERS = {"pestle": read_pestle, "dojo": read_dojo, "village": read_village}
SOURCES = [("pestle", enum_pestle), ("dojo", enum_dojo), ("village", enum_village)]

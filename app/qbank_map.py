"""Data tables for the question-bank build: subject families and topic mapping."""

# bank slug fragment -> exam family (anything not listed: the catalogue subject key is the family)
SLUG_FAMILY = [
    ("dp-mathematics-hl", "math_hl_old"),
    ("dp-mathematics-sl", "math_sl_old"),
    ("dp-mathematical-studies", "math_studies"),
    ("dp-further-mathematics", "further_math"),
    ("dp-mathematics-analysis-and-approaches", "math_aa"),
    ("dp-mathematics-applications-and-interpretation", "math_ai"),
]
# old exam families have one home catalogue subject (where the 4th-edition bank lives); a copy in another subject's bank
# becomes its own family 'family@subject' so nothing is ever merged across subjects.
FAMILY_HOME = {"math_hl_old": "math_aa", "math_sl_old": "math_aa", "further_math": "math_aa", "math_studies": "math_ai"}

import re

# maths papers: calculator allowed? keyed (family, first digit of paper). Old SL/HL and AA paper 1 = none; AI and Studies allow a GDC on paper 1.
CALCULATOR = {("math_aa", "1"): 0, ("math_aa", "2"): 1, ("math_aa", "3"): 1,
              ("math_ai", "1"): 1, ("math_ai", "2"): 1, ("math_ai", "3"): 1,
              ("math_sl_old", "1"): 0, ("math_sl_old", "2"): 1,
              ("math_hl_old", "1"): 0, ("math_hl_old", "2"): 1, ("math_hl_old", "3"): 1,
              ("math_studies", "1"): 1, ("math_studies", "2"): 1,
              ("further_math", "2"): 1, ("further_math", "3"): 1}
SECTIONED = {"math_aa", "math_sl_old", "math_hl_old"}   # AI and Studies papers are not split into sections (measured: AI paper 1 is all short, paper 2 all long)
SECTION_B_MIN = 10

# AA: IB sub-topic number ('SL 2.4', 'AHL 1.10') -> catalogue topic code (catalogue topics are coarser than the IB numbering).
AA = {
    "SL 1.1": "1.2", "SL 1.2": "1.1", "SL 1.3": "1.1", "SL 1.4": "1.1", "SL 1.5": "1.2", "SL 1.6": "1.4", "SL 1.7": "1.2", "SL 1.8": "1.1", "SL 1.9": "1.3",
    "AHL 1.10": "1.6", "AHL 1.11": "1.6", "AHL 1.12": "1.5", "AHL 1.13": "1.5", "AHL 1.14": "1.5", "AHL 1.15": "1.4", "AHL 1.16": "1.6",
    "SL 2.1": "2.1", "SL 2.2": "2.1", "SL 2.3": "2.1", "SL 2.4": "2.1", "SL 2.5": "2.1", "SL 2.6": "2.2", "SL 2.7": "2.2", "SL 2.8": "2.3", "SL 2.9": "2.3",
    "SL 2.10": "2.1", "SL 2.11": "2.4", "AHL 2.12": "2.5", "AHL 2.13": "2.6", "AHL 2.14": "2.6", "AHL 2.15": "2.6", "AHL 2.16": "2.6",
    "SL 3.1": "3.1", "SL 3.2": "3.1", "SL 3.3": "3.1", "SL 3.4": "3.2", "SL 3.5": "3.3", "SL 3.6": "3.3", "SL 3.7": "3.4", "SL 3.8": "3.3",
    "AHL 3.9": "3.5", "AHL 3.10": "3.5", "AHL 3.11": "3.5", "AHL 3.12": "3.6", "AHL 3.13": "3.6", "AHL 3.14": "3.6", "AHL 3.15": "3.6", "AHL 3.16": "3.6",
    "AHL 3.17": "3.6", "AHL 3.18": "3.6",
    "SL 4.1": "4.1", "SL 4.2": "4.1", "SL 4.3": "4.1", "SL 4.4": "4.2", "SL 4.5": "4.3", "SL 4.6": "4.3", "SL 4.7": "4.4", "SL 4.8": "4.4", "SL 4.9": "4.5",
    "SL 4.10": "4.2", "SL 4.11": "4.3", "SL 4.12": "4.5", "AHL 4.14": "4.6",
    "SL 5.1": "5.1", "SL 5.2": "5.3", "SL 5.3": "5.1", "SL 5.4": "5.3", "SL 5.5": "5.4", "SL 5.6": "5.2", "SL 5.7": "5.3", "SL 5.8": "5.3", "SL 5.9": "5.3",
    "SL 5.10": "5.4", "SL 5.11": "5.4", "AHL 5.12": "5.1", "AHL 5.13": "5.7", "AHL 5.14": "5.3", "AHL 5.15": "5.2", "AHL 5.16": "5.5", "AHL 5.17": "5.5",
    "AHL 5.18": "5.6", "AHL 5.19": "5.7",
}
AI = {
    "SL 1.1": "1.1", "SL 1.2": "1.2", "SL 1.3": "1.2", "SL 1.4": "1.2", "SL 1.5": "1.3", "SL 1.6": "1.1", "SL 1.7": "1.2", "SL 1.8": "1.2",
    "AHL 1.9": "1.3", "AHL 1.11": "1.2", "AHL 1.12": "1.4", "AHL 1.13": "1.4", "AHL 1.14": "1.5", "AHL 1.15": "1.5",
    "SL 2.1": "2.1", "SL 2.2": "2.1", "SL 2.3": "2.1", "SL 2.4": "2.1", "SL 2.5": "2.2", "SL 2.6": "2.3",
    "AHL 2.7": "2.5", "AHL 2.8": "2.5", "AHL 2.9": "2.4", "AHL 2.10": "2.4",
    "SL 3.1": "3.1", "SL 3.2": "3.1", "SL 3.3": "3.1", "SL 3.4": "3.2", "SL 3.5": "3.3", "SL 3.6": "3.3",
    "AHL 3.7": "3.2", "AHL 3.8": "3.2", "AHL 3.9": "3.6", "AHL 3.10": "3.4", "AHL 3.11": "3.4", "AHL 3.12": "3.4", "AHL 3.13": "3.4",
    "AHL 3.14": "3.5", "AHL 3.15": "3.5", "AHL 3.16": "3.5",
    "SL 4.1": "4.1", "SL 4.2": "4.1", "SL 4.3": "4.1", "SL 4.4": "4.2", "SL 4.5": "4.3", "SL 4.6": "4.3", "SL 4.7": "4.4", "SL 4.8": "4.4", "SL 4.9": "4.4",
    "SL 4.10": "4.2", "SL 4.11": "4.5", "AHL 4.12": "4.1", "AHL 4.13": "4.2", "AHL 4.14": "4.6", "AHL 4.15": "4.6", "AHL 4.16": "4.6", "AHL 4.17": "4.6",
    "AHL 4.18": "4.6", "AHL 4.19": "4.7",
    "SL 5.1": "5.1", "SL 5.2": "5.1", "SL 5.3": "5.1", "SL 5.4": "5.1", "SL 5.5": "5.2", "SL 5.6": "5.1", "SL 5.7": "5.1", "SL 5.8": "5.2",
    "AHL 5.9": "5.3", "AHL 5.10": "5.3", "AHL 5.11": "5.3", "AHL 5.12": "5.3", "AHL 5.13": "5.3",
    "AHL 5.14": "5.4", "AHL 5.15": "5.4", "AHL 5.16": "5.4", "AHL 5.17": "5.4", "AHL 5.18": "5.4",
}
MATH_TABLES = {"math_aa": AA, "math_ai": AI}

# ───────────────────────── topic resolver ─────────────────────────
# classify(subject, bank, path) -> (tree, code, how)
#   tree : 'current' | 'legacy'   which syllabus tree the section belongs to
#   code : catalogue topic code or None (parent-only sections like "Core" or "Unit 3: ..." carry no topic)
#   how  : 'page' (the section text itself carries the catalogue code) | 'mapped' (hand table) | None
# Legacy sections are mapped to current codes in qbank_build (learned from questions that carry both trees) plus HAND tables here.

_CODES: dict[str, set] = {}


def codes(subject: str) -> set:
    if subject not in _CODES:
        from . import catalog
        g = catalog.get_subject(subject) or {"units": []}
        _CODES[subject] = {t["code"] for u in g["units"] for t in u["topics"]}
    return _CODES[subject]


def _last_with(p: list[str], rx: re.Pattern):
    for el in reversed(p):
        m = rx.search(el)
        if m:
            return m
    return None


_RX_PHYS = re.compile(r"(?<![\w.])([A-E])\.(\d)(?!\d)")
_RX_CHEM = re.compile(r"(Structure|Reactivity)\s*(\d\.\d)")
_RX_BIO = re.compile(r"(?<![\w.])([A-D]\d\.\d)(?!\d)")
_RX_NUM2 = re.compile(r"^(\d+\.\d+)")
_RX_MATH = re.compile(r"^(SL|AHL|HL)\s*(\d+\.\d+)")
_TOOLS = re.compile(r"^(Tools|Inquiry)\b")

PSYCH = [("biological", "BIO"), ("cognitive", "COG"), ("sociocultural", "SOC"), ("research method", "RM"), ("abnormal", "ABN"),
         ("developmental", "DEV"), ("health psych", "HEA"), ("human relationships", "REL")]
HIST_WH = [("industrializ", "WH7"), ("independence movement", "WH8"), ("democratic states", "WH9"), ("authoritarian", "WH10"),
           ("20th-century wars", "WH11"), ("wars", "WH11"), ("cold war", "WH12")]
HIST_PS = {"1": "PS1", "2": "PS2", "3": "PS3", "4": "PS4", "5": "PS5"}
HIST_R = {"1": "R1", "2": "R2", "3": "R3", "4": "R4"}
GEO_OPT = re.compile(r"Option ([A-G])\b")
ESS_OLD = {"1.1": "1.1", "1.2": "1.2", "1.3": "1.2", "1.4": "1.3", "1.5": "1.3", "2.1": "2.1", "2.2": "2.1", "2.3": "2.2", "2.4": "2.4", "2.5": "2.1",
           "3.1": "3.1", "3.2": "3.1", "3.3": "3.2", "3.4": "3.3", "4.1": "4.1", "4.2": "4.2", "4.3": "4.3", "4.4": "4.4", "5.1": "5.1", "5.2": "5.2", "5.3": "5.1",
           "6.1": "6.1", "6.2": "6.4", "6.3": "8.3", "6.4": "6.1", "7.1": "7.2", "7.2": "6.2", "7.3": "6.3", "8.1": "8.1", "8.2": "7.1", "8.3": "7.3",
           "8.4": "8.1", "8.5": "7.1"}
SEHS_OLD = {"1": "B.1", "2": "A.3", "3": "A.2", "4": "B.2", "5": "C.2", "6": "C.1", "7": "B.3", "8": "C.4", "9": "C.5", "10": "B.2", "11": "C.2",
            "A": "A.3", "B": "C.5", "C": "A.1", "D": "A.2"}


def classify(subject: str, bank: str, path: str) -> tuple[str, str | None, str | None]:
    p = [x.strip() for x in path.split(" > ")]
    top, last = p[0], p[-1]
    ok = codes(subject)
    if subject in ("physics", "chemistry", "biology"):
        if "first-assessment-2025" not in bank:
            c = old_science_code(subject, p)
            return "legacy", c, ("mapped" if c else None)
        if _TOOLS.match(top):
            return "current", "T.1", "page"
        if subject == "physics":
            m = _last_with(p, _RX_PHYS)
            c = f"{m[1]}.{m[2]}" if m else None
        elif subject == "chemistry":
            m = _last_with(p, _RX_CHEM)
            c = ("S" if m[1] == "Structure" else "R") + m[2] if m else None
        else:
            m = _last_with(p, _RX_BIO)
            c = m[1] if m else None
        return "current", (c if c in ok else None), ("page" if c in ok else None)
    if subject in MATH_TABLES:
        if any(s in bank for s in ("dp-mathematics-hl", "dp-mathematics-sl", "dp-mathematical-studies", "dp-further-mathematics")):
            c = old_math_code(subject, p)
            return "legacy", c, ("mapped" if c else None)
        m = _RX_MATH.match(last)
        if not m:
            return "current", None, None
        c = MATH_TABLES[subject].get(f"{'SL' if m[1] == 'SL' else 'AHL'} {m[2]}")
        return "current", c, ("mapped" if c else None)
    if subject == "economics":
        if top.startswith("Last exams"):
            return "legacy", None, None
        m = _RX_NUM2.match(last)
        return "current", (m[1] if m and m[1] in ok else None), ("page" if m and m[1] in ok else None)
    if subject == "business_management":
        if top.startswith("Last exams"):
            return "legacy", None, None
        m = _RX_NUM2.match(last)
        return "current", (m[1] if m and m[1] in ok else None), ("page" if m and m[1] in ok else None)
    if subject == "computer_science":
        m = re.match(r"^([A-D])\.\d", last)
        if m:
            return "current", m[1], "page"
        m = _RX_NUM2.match(last)
        return "current", (m[1] if m and m[1] in ok else None), ("page" if m and m[1] in ok else None)
    if subject == "design_technology":
        m = re.match(r"^(\d+)\.\d", last)
        return "current", (m[1] if m and m[1] in ok else None), ("page" if m and m[1] in ok else None)
    if subject == "digital_society":
        m = re.match(r"^(\d)\.(\d)", last)
        if m:
            c = {"2": "2.1-2.7", "4": "4.1-4.7"}.get(m[1], f"{m[1]}.{m[2]}")
            if c in ok:
                return "current", c, "page"
        if last.startswith("Topic 5") or top.startswith("Topic 5"):
            return "current", "5", "page"
        return "current", None, None
    if subject == "psychology":
        tree = "legacy" if top.startswith("Last exams") else "current"
        for el in reversed(p):
            for kw, c in PSYCH + [("qualitative", "RM"), ("quantitative", "RM"), ("research", "RM"), ("ethic", "RM")]:
                if kw in el.lower():
                    return tree, c, "mapped"
        return tree, None, None
    if subject == "geography":
        old = re.match(r"^(Last exams 2018|Core|Optional themes|HL extension)", top)
        if old:
            m = _last_with(p, GEO_OPT)
            return "legacy", (m[1] if m else None), ("mapped" if m else None)
        m = _last_with(p, GEO_OPT)
        if m:
            return "current", m[1], "page"
        m = _last_with(p, re.compile(r"Unit (\d)\b"))
        if m and m[1] in ok:
            return "current", m[1], "page"
        return "current", None, None
    if subject == "history":
        if top.startswith("Last exams"):
            return "legacy", None, None
        t = top.lower()
        if t.startswith("prescribed"):
            m = _last_with(p, re.compile(r"^(\d)\."))
            return "current", (HIST_PS.get(m[1]) if m else None), ("mapped" if m else None)
        if t.startswith("hl options"):
            m = _last_with(p, re.compile(r"HL option (\d)"))
            return "current", (HIST_R.get(m[1]) if m else None), ("mapped" if m else None)
        if t.startswith("world history"):
            for el in reversed(p):
                for kw, c in HIST_WH:
                    if kw in el.lower():
                        return "current", c, "mapped"
        return "current", None, None
    if subject == "ess":
        m = re.match(r"^(\d\.\d)", last)
        return "legacy", (ESS_OLD.get(m[1]) if m else None), ("mapped" if m else None)
    if subject == "sehs":
        for el in reversed(p[1:]):   # deepest sub-section first; the topic / option number is only the fallback
            c = name_code("sehs", el)
            if c:
                return "legacy", c, "mapped"
        m = re.match(r"^Topic (\d+)", top) or re.match(r"^Option ([A-D])", top)
        return "legacy", (SEHS_OLD.get(m[1]) if m else None), ("mapped" if m else None)
    return "legacy", None, None



# ───────────────────────── hand tables: old (pre-2025) science syllabus -> current catalogue codes ─────────────────────────
# key = old sub-topic number as it appears in the section name ("10.1 Fundamentals of organic chemistry"); options keyed 'Opt:<letter>'.
# Data-learned pairs (qbank_build.learn_and_tag) win where they are strong; the build reports how often the two agree.
OLD_PHYSICS = {"1.1": "T.1", "1.2": "T.1", "1.3": "A.1", "2.1": "A.1", "2.2": "A.2", "2.3": "A.3", "2.4": "A.2", "3.1": "B.1", "3.2": "B.3",
               "4.1": "C.1", "4.2": "C.2", "4.3": "C.2", "4.4": "C.3", "4.5": "C.4", "5.1": "D.2", "5.2": "B.5", "5.3": "B.5", "5.4": "D.2",
               "6.1": "A.2", "6.2": "D.1", "7.1": "E.3", "7.2": "E.4", "7.3": "E.1", "8.1": "A.3", "8.2": "B.2", "9.1": "C.1", "9.2": "C.3",
               "9.3": "C.3", "9.4": "C.3", "9.5": "C.5", "10.1": "D.1", "10.2": "D.2", "11.1": "D.4", "11.2": "D.4", "11.3": "D.4", "12.1": "E.2",
               "12.2": "E.3", "Opt:A": "A.5", "Opt:B": "A.4", "Opt:D": "E.5"}
OLD_CHEM = {"1.1": "S1.1", "1.2": "S1.4", "1.3": "R2.1", "2.1": "S1.2", "2.2": "S1.3", "3.1": "S3.1", "3.2": "S3.1", "4.1": "S2.1", "4.2": "S2.2",
            "4.3": "S2.2", "4.4": "S2.2", "4.5": "S2.3", "5.1": "R1.1", "5.2": "R1.2", "5.3": "R1.2", "6.1": "R2.2", "7.1": "R2.3", "8.1": "R3.1",
            "8.2": "R3.1", "8.3": "R3.1", "8.4": "R3.1", "8.5": "R3.1", "9.1": "R3.2", "9.2": "R3.2", "10.1": "S3.2", "10.2": "S3.2", "11.1": "T.1",
            "11.2": "T.1", "11.3": "S3.2", "12.1": "S1.3", "12.2": "S1.3", "13.1": "S3.1", "13.2": "R3.4", "14.1": "S2.2", "14.2": "S2.2",
            "15.1": "R1.2", "15.2": "R1.4", "16.1": "R2.2", "16.2": "R2.2", "16.3": "R2.2", "17.1": "R2.3", "18.1": "R3.4", "18.2": "R3.1",
            "18.3": "R3.1", "19.1": "R3.2", "20.1": "R3.4", "20.2": "S3.2", "20.3": "S3.2", "21.1": "S3.2",
            "Opt:A": "S2.4", "Opt:B": "S3.2", "Opt:C": "R1.3", "Opt:D": "S3.2"}
OLD_BIO = {"1.1": "A2.2", "1.2": "A2.2", "1.3": "B2.1", "1.4": "B2.1", "1.5": "A2.1", "1.6": "D2.1", "2.1": "B1.1", "2.2": "A1.1", "2.3": "B1.1",
           "2.4": "B1.2", "2.5": "C1.1", "2.6": "A1.2", "2.7": "D1.1", "2.8": "C1.2", "2.9": "C1.3", "3.1": "D1.3", "3.2": "D3.2", "3.3": "D3.1",
           "3.4": "D3.2", "3.5": "D1.3", "4.1": "C4.1", "4.2": "C4.2", "4.3": "C4.2", "4.4": "D4.3", "5.1": "A4.1", "5.2": "D4.1", "5.3": "A3.2",
           "5.4": "A3.2", "6.1": "C3.1", "6.2": "B3.2", "6.3": "C3.2", "6.4": "B3.1", "6.5": "C2.2", "6.6": "D3.3", "7.1": "D1.1", "7.2": "D2.2",
           "7.3": "D1.2", "8.1": "C1.1", "8.2": "C1.2", "8.3": "C1.3", "9.1": "B3.2", "9.2": "B3.2", "9.3": "B3.2", "9.4": "D3.1", "10.1": "D3.1",
           "10.2": "D3.2", "10.3": "A4.1", "11.1": "C3.2", "11.2": "B3.3", "11.3": "D3.3", "11.4": "D3.1",
           "Opt:A": "C2.2", "Opt:B": "D1.3", "Opt:C": "C4.1", "Opt:D": "C3.1"}
OLD_SCI = {"physics": OLD_PHYSICS, "chemistry": OLD_CHEM, "biology": OLD_BIO}


def _tokens(t: str) -> set:
    return set(re.findall(r"[a-z]{4,}", t.lower()))


def name_score(subject: str, code: str, text: str) -> int:
    """How well a section NAME fits one catalogue topic (0 = not at all)."""
    from . import catalog
    g = catalog.get_subject(subject)
    t = re.sub(r"^[A-Za-z]?\.?\d+(\.\d+)*\s*[-–:.]*\s*", "", text.strip()).lower()
    for u in (g or {"units": []})["units"]:
        for tp in u["topics"]:
            if tp["code"] == code:
                nm = tp["name"].lower()
                return (4 if t and (nm in t or t in nm) else 0) + sum(2 for k in tp.get("kw", []) if k in t) + len(_tokens(nm) & _tokens(t))
    return 0


def name_fits(subject: str, code: str, text: str) -> bool:
    """True when `code` is (one of) the best catalogue matches for the section NAME; a learned or tabled code that some other topic
    fits better is a wrong rule."""
    from . import catalog
    g = catalog.get_subject(subject)
    mine = name_score(subject, code, text)
    if not g or mine <= 0:
        return False
    return all(mine >= name_score(subject, tp["code"], text) for u in g["units"] for tp in u["topics"])


def name_code(subject: str, text: str) -> str | None:
    """Catalogue topic that a section NAME ('B.2 – Thermodynamics') points to: whole topic name, or its key words, must be in the text.
    Needs a clear winner; None otherwise."""
    from . import catalog
    g = catalog.get_subject(subject)
    if not g:
        return None
    t = re.sub(r"^[A-Za-z]?\.?\d+(\.\d+)*\s*[-–:.]*\s*", "", text.strip()).lower()
    if len(t) < 4:
        return None
    sc = []
    for u in g["units"]:
        for tp in u["topics"]:
            nm = tp["name"].lower()
            s_ = (4 if nm in t or t in nm else 0) + sum(2 for k in tp.get("kw", []) if k in t) + len(_tokens(nm) & _tokens(t))
            sc.append((s_, tp["code"]))
    sc.sort(reverse=True)
    if sc and sc[0][0] >= 3 and (len(sc) < 2 or sc[0][0] > sc[1][0]):
        return sc[0][1]
    return None


def old_science_code(subject: str, p: list[str]) -> str | None:
    """Old (pre-2025) science section path -> current catalogue code, DEEPEST level first. An option letter table is only a last resort
    for a path that has no sub-section at all; it never overrides a sub-section ('B.2 - Thermodynamics')."""
    t = OLD_SCI[subject]
    for last in reversed(p):
        m = re.match(r"^(\d+\.\d+)", last)
        if m and not re.match(r"^[A-D]\.", last):
            if m[1] in t:
                return t[m[1]]
            continue
        mo = re.match(r"^([A-D])\.(\d)", last)
        if mo:
            c = name_code(subject, last)
            if c:
                return c
            return None   # a known sub-section with no mapping: untagged beats a wrong option-level guess
    last = p[-1]
    mo = re.match(r"(?i)^option\s+([A-D])\b", last)
    if mo:
        return t.get("Opt:" + mo[1].upper())
    return None


def bank_tree(subject: str, bank: str, edition: str) -> str:
    """Syllabus of a question that carries no section at all: decided by the bank it came from."""
    if subject in ("physics", "chemistry", "biology"):
        return "current" if "first-assessment-2025" in bank else "legacy"
    if subject in ("math_aa", "math_ai"):
        return "legacy" if any(s in bank for s in ("dp-mathematics-hl", "dp-mathematics-sl", "dp-mathematical-studies", "dp-further-mathematics")) else "current"
    if subject in ("ess", "sehs") or edition == "4":
        return "legacy"
    return "current"

# ───────────────────────── old maths (SL, HL, Studies, Further): keyword rules on the section name ─────────────────────────
# first matching rule wins; applied to the deepest section name, then to the whole path.  Agreement with the data-learned mapping is reported.
_AA_RULES = [
    (r"maclaurin|l.?h[oô]pital", "5.7"), (r"differential equation|euler|separable", "5.6"), (r"volume", "5.5"), (r"chain rule|product rule|quotient rule", "5.2"),
    (r"increasing|decreasing|stationary|optimi|maxim|minim|inflexion|concav|second derivative|kinematic|rates? of change", "5.3"),
    (r"integra|anti-?differentiation|area under|area between|trapezoid", "5.4"), (r"limit|derivative|differentiat|gradient|tangent|normal to", "5.1"),
    (r"bayes|continuous random|probability density", "4.6"), (r"binomial distribution|discrete random|expected value", "4.4"), (r"normal distribution|standardi[sz]", "4.5"),
    (r"regression|correlation|scatter", "4.2"), (r"probability|conditional|independent event|venn|tree diagram|sample space|mutually exclusive", "4.3"),
    (r"mean|median|mode|quartile|histogram|box|cumulative|standard deviation|variance|sampling|frequency|statistic", "4.1"),
    (r"vector|dot product|scalar product|cross product|lines in 2d|lines in 3d", "3.6"), (r"compound angle|reciprocal trig|arcsin|arccos|arctan|inverse trig|cosec|secant|cotangent", "3.5"),
    (r"identit|double angle|trigonometric equation|solving trig", "3.3"), (r"radian|arc|sector", "3.2"), (r"circular function|trigonometric function|amplitude|sinusoidal|period", "3.4"),
    (r"trigonometr|triangle|sine rule|cosine rule|elevation|bearing|right-angled|pythagoras|volume", "3.1"),
    (r"complex|argand|de moivre|polar form", "1.5"), (r"proof|induction|contradiction", "1.4"), (r"binomial|pascal", "1.3"),
    (r"permutation|combination|counting|partial fraction|system of linear|simultaneous|matri|determinant", "1.6"), (r"sequence|series|arithmetic|geometric|sigma|financial|compound interest", "1.1"),
    (r"exponent|logarithm|laws of exponents|surd|standard form", "1.2"), (r"polynomial|factor theorem|remainder theorem|sum and product of roots", "2.5"),
    (r"inequalit|modulus|absolute value|odd and even|self-inverse|rational function", "2.6"), (r"quadratic|discriminant|parabola", "2.2"),
    (r"transformation|translation|reflection|stretch", "2.4"), (r"exponential function|logarithmic function|asymptote", "2.3"),
    (r"function|inverse|composite|domain|range|graph|equation|straight line|linear", "2.1"),
]
_AI_RULES = [
    (r"integra|trapezoid", "5.2"), (r"derivative|differentiat|gradient of a curve|tangent|stationary|optimi|maxim|minim|calculus", "5.1"),
    (r"chi.?squared|hypothesis|t-test|goodness of fit|contingency", "4.5"), (r"binomial|normal distribution|standardi[sz]|z-score", "4.4"),
    (r"regression|correlation|scatter|spearman|least squares", "4.2"), (r"probability|venn|tree diagram|conditional|independent|sample space|mutually exclusive|logic|truth table|set", "4.3"),
    (r"mean|median|mode|quartile|histogram|box|cumulative|standard deviation|sampling|frequency|descriptive|data|statistic", "4.1"),
    (r"voronoi", "3.3"), (r"arc|sector|circle", "3.2"), (r"trigonometr|triangle|sine rule|cosine rule|elevation|bearing|pythagoras|volume|surface area|3-?d|geometr", "3.1"),
    (r"quadratic|exponential|cubic|sinusoidal", "2.2"), (r"model", "2.3"), (r"function|linear|straight line|gradient|equation of a line|graph|domain|range", "2.1"),
    (r"logarithm|exponent|laws of", "1.3"), (r"sequence|series|arithmetic|geometric|interest|loan|depreciation|financial|annuity", "1.2"),
    (r"approximat|rounding|decimal place|significant figure|standard form|error|estimat|percentage|unit conversion|number|algebra", "1.1"),
]


def old_math_code(subject: str, p: list[str]) -> str | None:
    if subject == "math_aa" and any(re.search(r"(?i)sets|relations|groups|discrete|graph theory|linear algebra|geometry", x) for x in p[:2]) and not re.search(r"(?i)calculus|statistic", p[0]):
        return None   # old Further Mathematics topics with no AA counterpart
    rules = _AA_RULES if subject == "math_aa" else _AI_RULES
    for text in (p[-1], " ".join(p)):
        t = text.lower()
        for rx, c in rules:
            if re.search(rx, t):
                return c
    return None


# learned legacy -> current (subject, deepest legacy section path): [(code, number of paired questions)], from the build's own paired questions (snapshot; the build recomputes it every run)
LEARNED: dict = {
    ('biology', 'Additional higher level > Topic 10: Genetics and evolution > 10.1 Meiosis'): [('D2.1', 8), ('D3.2', 4), ('B1.2', 2)],
    ('biology', 'Additional higher level > Topic 10: Genetics and evolution > 10.2 Inheritance'): [('D3.2', 27), ('A2.2', 6), ('D2.1', 4)],
    ('biology', 'Additional higher level > Topic 10: Genetics and evolution > 10.3 Gene pools and speciation'): [('A4.1', 8), ('D1.1', 4), ('D4.1', 2)],
    ('biology', 'Additional higher level > Topic 11: Animal physiology > 11.1 Antibody production and vaccination'): [('C3.2', 16), ('C2.2', 3), ('A2.3', 2)],
    ('biology', 'Additional higher level > Topic 11: Animal physiology > 11.2 Movement'): [('B3.3', 15), ('A3.2', 2), ('B2.3', 2)],
    ('biology', 'Additional higher level > Topic 11: Animal physiology > 11.3 The kidney and osmoregulation'): [('D3.3', 21), ('B3.1', 4), ('B3.2', 4)],
    ('biology', 'Additional higher level > Topic 11: Animal physiology > 11.4 Sexual reproduction'): [('D3.1', 12), ('D2.1', 4), ('B2.3', 2)],
    ('biology', 'Additional higher level > Topic 7: Nucleic acids > 7.1 DNA structure and replication'): [('A1.2', 11), ('D1.1', 9), ('D1.2', 8)],
    ('biology', 'Additional higher level > Topic 7: Nucleic acids > 7.2 Transcription and gene expression'): [('D1.2', 13), ('D2.2', 6), ('A1.2', 4)],
    ('biology', 'Additional higher level > Topic 7: Nucleic acids > 7.3 Translation'): [('B1.2', 10), ('D1.2', 9), ('C2.1', 6)],
    ('biology', 'Additional higher level > Topic 8: Metabolism, cell respiration and photosynthesis > 8.1 Metabolism'): [('C1.1', 14), ('D1.1', 4), ('B2.1', 2)],
    ('biology', 'Additional higher level > Topic 8: Metabolism, cell respiration and photosynthesis > 8.2 Cell respiration'): [('C1.2', 23), ('C1.3', 10), ('B2.2', 6)],
    ('biology', 'Additional higher level > Topic 8: Metabolism, cell respiration and photosynthesis > 8.3 Photosynthesis'): [('C1.3', 18), ('B3.2', 5), ('B2.2', 4)],
    ('biology', 'Additional higher level > Topic 9: Plant biology > 9.1 Transport in the xylem of plants'): [('B3.2', 14), ('B3.1', 9), ('A1.1', 8)],
    ('biology', 'Additional higher level > Topic 9: Plant biology > 9.2 Transport in the phloem of plants'): [('B3.2', 13), ('A1.1', 4), ('B2.3', 3)],
    ('biology', 'Additional higher level > Topic 9: Plant biology > 9.3 Growth in plants'): [('C3.1', 12), ('D3.1', 2), ('B1.1', 2)],
    ('biology', 'Additional higher level > Topic 9: Plant biology > 9.4 Reproduction in plants'): [('D3.1', 9), ('A3.2', 2), ('B1.1', 2)],
    ('biology', 'Core > Topic 1: Cell biology > 1.1 Introduction to cells'): [('A2.2', 9), ('B2.3', 7), ('C1.2', 4)],
    ('biology', 'Core > Topic 1: Cell biology > 1.2 Ultrastructure of cells'): [('A2.2', 35), ('B2.2', 6), ('D2.1', 6)],
    ('biology', 'Core > Topic 1: Cell biology > 1.3 Membrane structure'): [('B2.1', 14), ('B1.1', 11), ('A2.2', 5)],
    ('biology', 'Core > Topic 1: Cell biology > 1.4 Membrane transport'): [('B2.1', 18), ('D2.3', 10), ('B3.2', 4)],
    ('biology', 'Core > Topic 1: Cell biology > 1.5 The origin of cells'): [('A2.2', 23), ('D2.1', 6), ('B1.1', 5)],
    ('biology', 'Core > Topic 1: Cell biology > 1.6 Cell division'): [('D2.1', 45), ('A2.2', 6), ('C2.2', 5)],
    ('biology', 'Core > Topic 2: Molecular biology > 2.1 Molecules to metabolism'): [('B1.2', 12), ('C1.1', 10), ('B1.1', 7)],
    ('biology', 'Core > Topic 2: Molecular biology > 2.2 Water'): [('A1.1', 16), ('D3.3', 7), ('B3.2', 4)],
    ('biology', 'Core > Topic 2: Molecular biology > 2.3 Carbohydrates and lipids'): [('B1.1', 24), ('C1.3', 6), ('B1.2', 4)],
    ('biology', 'Core > Topic 2: Molecular biology > 2.4 Proteins'): [('B1.2', 18), ('C1.1', 9), ('D2.2', 6)],
    ('biology', 'Core > Topic 2: Molecular biology > 2.5 Enzymes'): [('C1.1', 31), ('B1.2', 6), ('B1.1', 6)],
    ('biology', 'Core > Topic 2: Molecular biology > 2.6 Structure of DNA and RNA'): [('A1.2', 18), ('D3.2', 6), ('D1.3', 4)],
    ('biology', 'Core > Topic 2: Molecular biology > 2.7 DNA replication, transcription and translation'): [('D1.2', 21), ('D1.1', 13), ('A1.2', 8)],
    ('biology', 'Core > Topic 2: Molecular biology > 2.8 Cell respiration'): [('C1.2', 21), ('A2.2', 7), ('B3.2', 6)],
    ('biology', 'Core > Topic 2: Molecular biology > 2.9 Photosynthesis'): [('C1.3', 42), ('C4.2', 9), ('B3.2', 5)],
    ('biology', 'Core > Topic 3: Genetics > 3.1 Genes'): [('D3.2', 10), ('A1.2', 5), ('A2.2', 4)],
    ('biology', 'Core > Topic 3: Genetics > 3.2 Chromosomes'): [('A2.2', 18), ('D2.1', 16), ('A3.1', 10)],
    ('biology', 'Core > Topic 3: Genetics > 3.3 Meiosis'): [('D2.1', 22), ('A2.2', 6), ('A3.1', 4)],
    ('biology', 'Core > Topic 3: Genetics > 3.4 Inheritance'): [('D3.2', 63), ('D3.1', 8), ('D1.2', 7)],
    ('biology', 'Core > Topic 3: Genetics > 3.5 Genetic modification and biotechnology'): [('D1.1', 12), ('D4.1', 4), ('C2.2', 2)],
    ('biology', 'Core > Topic 4: Ecology > 4.1 Species, communities and ecosystems'): [('D4.2', 12), ('C1.3', 10), ('B4.2', 6)],
    ('biology', 'Core > Topic 4: Ecology > 4.2 Energy flow'): [('C4.2', 32), ('C1.3', 6), ('D2.1', 4)],
    ('biology', 'Core > Topic 4: Ecology > 4.3 Carbon cycling'): [('C4.2', 20), ('D4.3', 10), ('A3.2', 2)],
    ('biology', 'Core > Topic 4: Ecology > 4.4 Climate change'): [('D4.3', 19), ('C4.2', 5), ('C1.3', 4)],
    ('biology', 'Core > Topic 5: Evolution and biodiversity'): [('A4.1', 3), ('C4.2', 2)],
    ('biology', 'Core > Topic 5: Evolution and biodiversity > 5.1 Evidence for evolution'): [('A4.1', 15), ('D4.1', 4), ('B3.2', 2)],
    ('biology', 'Core > Topic 5: Evolution and biodiversity > 5.2 Natural selection'): [('A4.1', 12), ('D4.1', 10), ('C3.2', 8)],
    ('biology', 'Core > Topic 5: Evolution and biodiversity > 5.3 Classification of biodiversity'): [('A3.2', 15), ('D3.1', 6), ('C3.2', 6)],
    ('biology', 'Core > Topic 5: Evolution and biodiversity > 5.4 Cladistics'): [('A3.2', 21), ('A4.1', 6), ('B2.3', 4)],
    ('biology', 'Core > Topic 6: Human physiology > 6.1 Digestion and absorption'): [('C2.2', 4), ('B1.2', 4), ('C1.3', 2)],
    ('biology', 'Core > Topic 6: Human physiology > 6.2 The blood system'): [('B3.2', 31), ('C3.2', 8), ('D3.3', 6)],
    ('biology', 'Core > Topic 6: Human physiology > 6.3 Defence against infectious disease'): [('C3.2', 48), ('B3.2', 9), ('D1.2', 7)],
    ('biology', 'Core > Topic 6: Human physiology > 6.4 Gas exchange'): [('B3.1', 18), ('B2.3', 6), ('B1.2', 6)],
    ('biology', 'Core > Topic 6: Human physiology > 6.5 Neurons and synapses'): [('C2.2', 37), ('B2.1', 7), ('B1.1', 6)],
    ('biology', 'Core > Topic 6: Human physiology > 6.6 Hormones, homeostasis and reproduction'): [('D3.1', 26), ('D3.3', 20), ('B1.2', 6)],
    ('biology', 'Option C: Ecology and conservation > Option C: Ecology and conservation (Additional higher level topics) > C.5 Population ecology'): [('C4.1', 6)],
    ('biology', 'Option C: Ecology and conservation > Option C: Ecology and conservation (Core topics) > C.2 Communities and ecosystems'): [('A4.2', 2), ('C4.1', 2), ('C4.2', 2)],
    ('biology', 'Option C: Ecology and conservation > Option C: Ecology and conservation (Core topics) > C.3 Impacts of humans on ecosystems'): [('A4.2', 2), ('C4.1', 2), ('D4.2', 2)],
    ('biology', 'Option D: Human physiology > Option D: Human physiology (Additional higher level topics) > D.5 Hormones and metabolism'): [('A3.2', 2), ('A4.2', 2), ('C3.2', 2)],
    ('biology', 'Option D: Human physiology > Option D: Human physiology (Additional higher level topics) > D.6 Transport of respiratory gases'): [('B3.2', 3), ('B3.1', 2), ('C3.1', 2)],
    ('biology', 'Option D: Human physiology > Option D: Human physiology (Core topics) > D.1 Human nutrition'): [('A3.2', 2), ('A4.2', 2), ('C3.2', 2)],
    ('biology', 'Option D: Human physiology > Option D: Human physiology (Core topics) > D.2 Digestion'): [('A3.2', 2), ('A4.2', 2), ('C3.2', 2)],
    ('biology', 'Option D: Human physiology > Option D: Human physiology (Core topics) > D.3 Functions of the liver'): [('A3.2', 2), ('A4.2', 2), ('C3.2', 2)],
    ('biology', 'Option D: Human physiology > Option D: Human physiology (Core topics) > D.4 The heart'): [('B2.3', 2), ('B3.2', 2), ('A3.2', 2)],
    ('business_management', 'Last exams 2023 > Unit 1: Business organization and environment > 1.1 Introduction to business management > Primary, secondary, tertiary and quaternary sectors'): [('1.1', 2), ('1.5', 2), ('3.5', 2)],
    ('business_management', 'Last exams 2023 > Unit 1: Business organization and environment > 1.1 Introduction to business management > Problems that a new business or enterprise may face'): [('1.1', 2), ('3.7', 2)],
    ('business_management', 'Last exams 2023 > Unit 1: Business organization and environment > 1.2 Types of organizations'): [('1.2', 5), ('1.3', 3)],
    ('business_management', 'Last exams 2023 > Unit 1: Business organization and environment > 1.2 Types of organizations > Distinction between the private and the public sectors'): [('1.2', 3), ('2.2', 2), ('2.4', 2)],
    ('business_management', 'Last exams 2023 > Unit 1: Business organization and environment > 1.2 Types of organizations > The main features of the following types of for-profit (commercial) organizations: sole traders, partnerships, companies/corporations'): [('1.2', 7), ('1.5', 3), ('5.3', 2)],
    ('business_management', 'Last exams 2023 > Unit 1: Business organization and environment > 1.2 Types of organizations > The main features of the following types of for-profit social enterprises: cooperatives, microfinance providers, public-private partner'): [('1.2', 3), ('4.5', 2), ('5.5', 2)],
    ('business_management', 'Last exams 2023 > Unit 1: Business organization and environment > 1.3 Organizational objectives > Ansoff matrix for different growth strategies of a given organization'): [('2.4', 2), ('4.5', 2), ('1.3', 2)],
    ('business_management', 'Last exams 2023 > Unit 1: Business organization and environment > 1.3 Organizational objectives > Ethical objectives and corporate social responsibility (CSR)'): [('1.3', 3), ('1.2', 2), ('3.5', 2)],
    ('business_management', 'Last exams 2023 > Unit 1: Business organization and environment > 1.3 Organizational objectives > The evolving role and nature of CSR'): [('1.2', 2), ('1.3', 2)],
    ('business_management', 'Last exams 2023 > Unit 1: Business organization and environment > 1.3 Organizational objectives > The need for organizations to change objectives and innovate in response to changes in internal and external environments'): [('1.5', 8), ('1.2', 7), ('4.5', 7)],
    ('business_management', 'Last exams 2023 > Unit 1: Business organization and environment > 1.3 Organizational objectives > The reasons why organizations set ethical objectives and the impact of implementing them'): [('1.3', 4), ('1.2', 2)],
    ('business_management', 'Last exams 2023 > Unit 1: Business organization and environment > 1.3 Organizational objectives > Vision statement and mission statement'): [('1.3', 5), ('1.5', 2), ('4.5', 2)],
    ('business_management', 'Last exams 2023 > Unit 1: Business organization and environment > 1.5 External environment > Consequences of a change in any of the STEEPLE factors for a business’s objectives and strategy'): [('1.3', 3), ('1.5', 2)],
    ('business_management', 'Last exams 2023 > Unit 1: Business organization and environment > 1.6 Growth and evolution > Economies and diseconomies of scale'): [('1.5', 5), ('3.4', 2), ('3.2', 2)],
    ('business_management', 'Last exams 2023 > Unit 1: Business organization and environment > 1.6 Growth and evolution > The difference between internal and external growth'): [('1.5', 5), ('4.1', 2)],
    ('business_management', 'Last exams 2023 > Unit 1: Business organization and environment > 1.6 Growth and evolution > The following external growth methods: mergers and acquisitions (M&As) and takeovers, joint ventures, strategic alliances, franchising'): [('1.5', 11), ('2.4', 4), ('1.2', 3)],
    ('business_management', 'Last exams 2023 > Unit 1: Business organization and environment > 1.6 Growth and evolution > The impact of MNCs on the host countries'): [('1.6', 3), ('1.5', 2)],
    ('business_management', 'Last exams 2023 > Unit 1: Business organization and environment > 1.6 Growth and evolution > The merits of small versus large organizations'): [('1.5', 3)],
    ('business_management', 'Last exams 2023 > Unit 1: Business organization and environment > 1.7 Organizational planning tools (HL only) > The following planning tools in a given situation: fishbone diagram, decision tree, force field analysis, Gantt chart'): [('1.5', 3), ('5.3', 2)],
    ('business_management', 'Last exams 2023 > Unit 2: Human resource management > 2.1 Functions and evolution of human resource management > Labour turnover'): [('2.4', 4), ('4.5', 2)],
    ('business_management', 'Last exams 2023 > Unit 2: Human resource management > 2.2 Organizational structure > Changes in organizational structures (such as project-based organization, Handy’s “Shamrock Organization”)'): [('1.2', 2), ('2.2', 2)],
    ('business_management', 'Last exams 2023 > Unit 2: Human resource management > 2.2 Organizational structure > The following terminology to facilitate understanding of different types of organizational structures: delegation, span of control, levels of hie'): [('2.2', 4), ('1.5', 2), ('3.5', 2)],
    ('business_management', 'Last exams 2023 > Unit 2: Human resource management > 2.3 Leadership and management > The following leadership styles: autocratic, paternalistic, democratic, laissez-faire, situational'): [('2.3', 4), ('2.4', 2)],
    ('business_management', 'Last exams 2023 > Unit 2: Human resource management > 2.4 Motivation > The following motivation theories: Taylor, Maslow, Herzberg (motivation–hygiene theory), Adams (equity theory), Pink'): [('2.4', 3), ('1.2', 2)],
    ('business_management', 'Last exams 2023 > Unit 2: Human resource management > 2.4 Motivation > The following types of financial rewards: salary, wages (time and piece rates), commission, profit-related pay, performance-related pay (PRP), employee share o'): [('2.4', 4), ('2.2', 2), ('3.4', 2)],
    ('business_management', 'Last exams 2023 > Unit 2: Human resource management > 2.5 Organizational (corporate) culture (HL only) > The reasons for, and consequences of, cultural clashes within organizations when they grow, merge and when leadership styles '): [('2.5', 2)],
    ('business_management', 'Last exams 2023 > Unit 2: Human resource management > 2.6 Industrial/employee relations (HL only) > Human resource strategies for reducing the impact of change and resistance to change (such as getting agreement/ownership, plannin'): [('1.2', 2), ('2.1', 2)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.1 Sources of finance > Role of finance for businesses: capital expenditure, revenue expenditure'): [('3.1', 3)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.1 Sources of finance > The appropriateness, advantages and disadvantages of sources of finance for a given situation'): [('3.2', 3), ('1.5', 2)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.1 Sources of finance > The following external sources of finance: share capital, loan capital, overdrafts, trade credit, grants, subsidies, debt factoring, leasing, venture capita'): [('3.2', 7), ('5.5', 3), ('2.3', 2)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.2 Costs and revenues > The following types of cost, using examples: fixed, variable, semi-variable, direct, indirect/overhead'): [('3.3', 2), ('5.5', 2)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.2 Costs and revenues > Total revenue and revenue streams, using examples'): [('3.3', 2)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.3 Break-even analysis > A break-even chart and the following aspects of break-even analysis: break-even quantity/point, profit or loss, margin of safety, target profit output, tar'): [('5.5', 11), ('1.2', 4), ('1.5', 2)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.3 Break-even analysis > The benefits and limitations of breakeven analysis'): [('5.5', 3)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.3 Break-even analysis > The effects of changes in price or cost on the break-even quantity, profit and margin of safety, using graphical and quantitative methods'): [('5.5', 3)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.3 Break-even analysis > Total contribution versus contribution per unit'): [('5.5', 6), ('5.6', 2), ('1.2', 2)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.4 Final accounts (some HL only)'): [('3.4', 2)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.4 Final accounts (some HL only) > Different types of intangible assets'): [('1.3', 2), ('3.4', 2), ('3.5', 2)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.4 Final accounts (some HL only) > Final accounts: profit and loss account, balance sheet'): [('3.4', 12), ('3.5', 8), ('2.2', 4)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.5 Profitability and liquidity ratio analysis > Possible strategies to improve these ratios'): [('3.5', 5), ('3.4', 3), ('3.7', 3)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.5 Profitability and liquidity ratio analysis > The following liquidity ratios: current, acid-test/quick'): [('3.5', 4), ('3.4', 3)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.5 Profitability and liquidity ratio analysis > The following profitability and efficiency ratios: gross profit margin, net profit margin, ROCE'): [('3.5', 7), ('3.4', 5), ('1.5', 4)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.6 Efficiency ratio analysis (HL only) > The following further efficiency ratios: inventory/stock turnover, debtor days, creditor days, gearing ratio'): [('3.6', 2)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.7 Cash flow > Cash flow forecasts'): [('3.7', 5)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.7 Cash flow > The difference between profit and cash flow'): [('3.4', 2), ('3.7', 2)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.7 Cash flow > The following strategies for dealing with cash flow problems: reducing cash outflow, improving cash inflows, looking for additional finance'): [('3.7', 3)],
    ('business_management', 'Last exams 2023 > Unit 3: Finance and accounts > 3.8 Investment appraisal (some HL only) > Investment opportunities using payback period and average rate of return (ARR)'): [('3.8', 6), ('1.5', 3), ('5.4', 3)],
    ('business_management', 'Last exams 2023 > Unit 4: Marketing > 4.1 The role of marketing > Market orientation versus product orientation'): [('4.1', 2)],
    ('business_management', 'Last exams 2023 > Unit 4: Marketing > 4.1 The role of marketing > Market share'): [('1.5', 4), ('4.1', 3)],
    ('business_management', 'Last exams 2023 > Unit 4: Marketing > 4.2 Marketing planning (including introduction to the four Ps) > How organizations can differentiate themselves and their products from competitors'): [('4.2', 3)],
    ('business_management', 'Last exams 2023 > Unit 4: Marketing > 4.2 Marketing planning (including introduction to the four Ps) > The importance of having a unique selling point/proposition (USP)'): [('4.2', 3), ('4.5', 2)],
    ('business_management', 'Last exams 2023 > Unit 4: Marketing > 4.4 Market research > The following methods of sampling: quota, random, stratified, cluster, snowballing, convenience'): [('4.4', 2)],
    ('business_management', 'Last exams 2023 > Unit 4: Marketing > 4.4 Market research > The following methods/techniques of primary market research: surveys, interviews, focus groups, observations'): [('4.4', 6), ('4.2', 3), ('4.5', 2)],
    ('business_management', 'Last exams 2023 > Unit 4: Marketing > 4.4 Market research > The following methods/techniques of secondary market research: market analyses, academic journals, government publications, media articles'): [('4.4', 2)],
    ('business_management', 'Last exams 2023 > Unit 4: Marketing > 4.5 The four Ps (product, price, promotion, place)'): [('4.5', 2)],
    ('business_management', 'Last exams 2023 > Unit 4: Marketing > 4.5 The four Ps (product, price, promotion, place) > Price > The appropriateness of the following pricing strategies: cost-plus (mark-up), penetration, skimming, psychological, loss leader, pr'): [('3.5', 2), ('4.5', 2)],
    ('business_management', 'Last exams 2023 > Unit 4: Marketing > 4.5 The four Ps (product, price, promotion, place) > Product > Boston Consulting Group (BCG) matrix on an organization’s products'): [('4.4', 2), ('4.5', 2)],
    ('business_management', 'Last exams 2023 > Unit 4: Marketing > 4.5 The four Ps (product, price, promotion, place) > Product > The following aspects of branding: awareness, development, loyalty, value'): [('4.5', 2)],
    ('business_management', 'Last exams 2023 > Unit 4: Marketing > 4.5 The four Ps (product, price, promotion, place) > Product > The product life cycle'): [('4.5', 3)],
    ('business_management', 'Last exams 2023 > Unit 4: Marketing > 4.5 The four Ps (product, price, promotion, place) > Promotion > The following aspects of promotion: above the line promotion, below the line promotion, promotional mix'): [('4.5', 3), ('1.2', 2)],
    ('business_management', 'Last exams 2023 > Unit 4: Marketing > 4.5 The four Ps (product, price, promotion, place) > Promotion > The impact of changing technology on promotional strategies (such as viral marketing, social media marketing and social network'): [('1.5', 4), ('4.5', 3), ('2.4', 2)],
    ('business_management', 'Last exams 2023 > Unit 4: Marketing > 4.8 E-commerce > The costs and benefits of e-commerce to firms and consumers'): [('1.5', 2), ('4.1', 2), ('3.8', 2)],
    ('business_management', 'Last exams 2023 > Unit 5: Operations management > 5.2 Production methods > The following production methods: job/customized production, batch production, mass/flow/process production, cellular manufacturing'): [('5.2', 6), ('1.5', 3), ('2.2', 3)],
    ('business_management', 'Last exams 2023 > Unit 5: Operations management > 5.3 Lean production and quality management (HL only) > The following methods of managing quality: quality circle, benchmarking, total quality management (TQM)'): [('5.3', 2)],
    ('business_management', 'Last exams 2023 > Unit 5: Operations management > 5.4 Location > The following ways of reorganizing production, both nationally and internationally: outsourcing/zubcontracting, offshoring, insourcing'): [('5.4', 2)],
    ('business_management', 'Last exams 2023 > Unit 5: Operations management > 5.4 Location > The reasons for a specific location of production'): [('5.4', 3)],
    ('business_management', 'Last exams 2023 > Unit 5: Operations management > 5.5 Production planning (HL only) > Capacity utilization rate'): [('5.6', 4)],
    ('business_management', 'Last exams 2023 > Unit 5: Operations management > 5.5 Production planning (HL only) > Cost to buy (CTB)'): [('5.6', 2)],
    ('business_management', 'Last exams 2023 > Unit 5: Operations management > 5.5 Production planning (HL only) > Cost to make (CTM)'): [('5.6', 2)],
    ('business_management', 'Last exams 2023 > Unit 5: Operations management > 5.6 Research and development (HL only) > The following types of innovation: product, process, positioning, paradigm'): [('1.3', 2), ('5.8', 2)],
    ('chemistry', 'Additional higher level (AHL) > Topic 12: Atomic structure > 12.1 Electrons in atoms'): [('S1.3', 23), ('S1.2', 8), ('S3.1', 8)],
    ('chemistry', 'Additional higher level (AHL) > Topic 13: The periodic table—the transition metals > 13.1 First-row d-block elements'): [('S3.1', 8), ('R3.2', 2), ('S1.2', 2)],
    ('chemistry', 'Additional higher level (AHL) > Topic 13: The periodic table—the transition metals > 13.2 Coloured complexes'): [('S3.1', 13), ('S1.2', 4), ('S2.4', 2)],
    ('chemistry', 'Additional higher level (AHL) > Topic 14: Chemical bonding and structure > 14.1 Covalent bonding and electron domain and molecular geometries'): [('S2.2', 30), ('S3.1', 8), ('R3.1', 6)],
    ('chemistry', 'Additional higher level (AHL) > Topic 14: Chemical bonding and structure > 14.2 Hybridization'): [('S2.2', 18), ('S3.2', 6), ('S3.1', 6)],
    ('chemistry', 'Additional higher level (AHL) > Topic 15: Energetics/thermochemistry > 15.1 Energy cycles'): [('R1.2', 6)],
    ('chemistry', 'Additional higher level (AHL) > Topic 15: Energetics/thermochemistry > 15.2 Entropy and spontaneity'): [('R1.4', 34), ('R2.3', 8), ('R2.2', 6)],
    ('chemistry', 'Additional higher level (AHL) > Topic 16: Chemical kinetics > 16.1 Rate expression and reaction mechanism'): [('R2.2', 40), ('T.1', 18), ('R2.3', 6)],
    ('chemistry', 'Additional higher level (AHL) > Topic 17: Equilibrium > 17.1 The equilibrium law'): [('R2.3', 19), ('R1.4', 8), ('R3.4', 4)],
    ('chemistry', 'Additional higher level (AHL) > Topic 18: Acids and bases > 18.1 Lewis acids and bases'): [('R3.4', 15), ('R3.1', 12), ('R2.3', 4)],
    ('chemistry', 'Additional higher level (AHL) > Topic 18: Acids and bases > 18.2 Calculations involving acids and bases'): [('R3.1', 10), ('R3.4', 4), ('S2.2', 4)],
    ('chemistry', 'Additional higher level (AHL) > Topic 18: Acids and bases > 18.3 pH curves'): [('R3.1', 17), ('R3.4', 4), ('S2.2', 4)],
    ('chemistry', 'Additional higher level (AHL) > Topic 19: Redox processes > 19.1 Electrochemical cells'): [('R3.2', 35), ('S1.2', 6), ('S3.2', 4)],
    ('chemistry', 'Additional higher level (AHL) > Topic 20: Organic chemistry > 20.1 Types of organic reactions'): [('R3.4', 26), ('S2.2', 14), ('S3.2', 10)],
    ('chemistry', 'Additional higher level (AHL) > Topic 20: Organic chemistry > 20.2 Synthetic routes'): [('S3.2', 4), ('R2.3', 2), ('R3.2', 2)],
    ('chemistry', 'Additional higher level (AHL) > Topic 20: Organic chemistry > 20.3 Stereoisomerism'): [('S3.2', 23), ('R3.4', 8), ('S2.2', 8)],
    ('chemistry', 'Additional higher level (AHL) > Topic 21: Measurement and analysis > 21.1 Spectroscopic identification of organic compounds'): [('S3.2', 21), ('S2.2', 8), ('S1.3', 4)],
    ('chemistry', 'Core > Topic 10: Organic chemistry > 10.1 Fundamentals of organic chemistry'): [('S3.2', 48), ('R3.1', 16), ('S2.2', 16)],
    ('chemistry', 'Core > Topic 10: Organic chemistry > 10.2 Functional group chemistry'): [('R3.4', 34), ('S3.2', 21), ('S2.4', 19)],
    ('chemistry', 'Core > Topic 11: Measurement and data processing > 11.1 Uncertainties and errors in measurement and results'): [('T.1', 30), ('R3.2', 8), ('R3.1', 6)],
    ('chemistry', 'Core > Topic 11: Measurement and data processing > 11.2 Graphical techniques'): [('T.1', 24), ('R2.2', 12), ('R2.3', 6)],
    ('chemistry', 'Core > Topic 11: Measurement and data processing > 11.3 Spectroscopic identification of organic compounds'): [('S3.2', 20), ('R3.4', 6), ('S2.2', 6)],
    ('chemistry', 'Core > Topic 1: Stoichiometric relationships > 1.1 Introduction to the particulate nature of matter and chemical change'): [('R2.1', 29), ('S2.2', 14), ('T.1', 14)],
    ('chemistry', 'Core > Topic 1: Stoichiometric relationships > 1.2 The mole concept'): [('S1.4', 32), ('T.1', 12), ('S3.2', 11)],
    ('chemistry', 'Core > Topic 1: Stoichiometric relationships > 1.3 Reacting masses and volumes'): [('S1.5', 27), ('T.1', 25), ('S1.4', 18)],
    ('chemistry', 'Core > Topic 2: Atomic structure > 2.1 The nuclear atom'): [('S1.2', 36), ('S3.1', 13), ('S1.3', 12)],
    ('chemistry', 'Core > Topic 2: Atomic structure > 2.2 Electron configuration'): [('S1.3', 34), ('S3.1', 20), ('S2.2', 12)],
    ('chemistry', 'Core > Topic 3: Periodicity > 3.1 Periodic table'): [('S3.1', 21), ('S1.3', 10), ('R2.1', 6)],
    ('chemistry', 'Core > Topic 3: Periodicity > 3.2 Periodic trends'): [('S3.1', 57), ('S1.3', 20), ('R3.2', 16)],
    ('chemistry', 'Core > Topic 4: Chemical bonding and structure > 4.1 Ionic bonding and structure'): [('S2.1', 32), ('S2.2', 24), ('S3.1', 10)],
    ('chemistry', 'Core > Topic 4: Chemical bonding and structure > 4.2 Covalent bonding'): [('S2.2', 31), ('S2.1', 16), ('R2.3', 8)],
    ('chemistry', 'Core > Topic 4: Chemical bonding and structure > 4.3 Covalent structures'): [('S2.2', 46), ('R2.3', 14), ('R3.1', 10)],
    ('chemistry', 'Core > Topic 4: Chemical bonding and structure > 4.4 Intermolecular forces'): [('S2.2', 33), ('S3.1', 10), ('R3.4', 9)],
    ('chemistry', 'Core > Topic 4: Chemical bonding and structure > 4.5 Metallic bonding'): [('S2.3', 14), ('S1.3', 8), ('S3.1', 8)],
    ('chemistry', 'Core > Topic 5: Energetics/thermochemistry > 5.1 Measuring energy changes'): [('R1.1', 20), ('T.1', 17), ('R1.2', 6)],
    ('chemistry', 'Core > Topic 5: Energetics/thermochemistry > 5.2 Hess’s Law'): [('R1.2', 22), ('R2.1', 8), ('R1.4', 4)],
    ('chemistry', 'Core > Topic 5: Energetics/thermochemistry > 5.3 Bond enthalpies'): [('R1.2', 18), ('R2.2', 14), ('S2.2', 12)],
    ('chemistry', 'Core > Topic 6: Chemical kinetics > 6.1 Collision theory and rates of reaction'): [('R2.2', 65), ('T.1', 35), ('R2.3', 18)],
    ('chemistry', 'Core > Topic 7: Equilibrium > 7.1 Equilibrium'): [('R2.3', 53), ('S2.2', 17), ('R3.1', 16)],
    ('chemistry', 'Core > Topic 8: Acids and bases > 8.1 Theories of acids and bases'): [('R3.1', 35), ('R2.3', 16), ('S2.2', 14)],
    ('chemistry', 'Core > Topic 8: Acids and bases > 8.2 Properties of acids and bases'): [('R3.1', 5), ('R3.2', 4), ('R2.2', 3)],
    ('chemistry', 'Core > Topic 8: Acids and bases > 8.3 The pH scale'): [('R3.1', 28), ('S2.2', 10), ('T.1', 8)],
    ('chemistry', 'Core > Topic 8: Acids and bases > 8.4 Strong and weak acids and bases'): [('R3.1', 19), ('R2.3', 17), ('S2.2', 12)],
    ('chemistry', 'Core > Topic 8: Acids and bases > 8.5 Acid deposition'): [('S3.1', 19), ('R2.1', 13), ('R2.2', 8)],
    ('chemistry', 'Core > Topic 9: Redox processes > 9.1 Oxidation and reduction'): [('R3.2', 39), ('S3.1', 22), ('T.1', 16)],
    ('chemistry', 'Core > Topic 9: Redox processes > 9.2 Electrochemical cells'): [('R3.2', 40), ('R2.3', 7), ('T.1', 4)],
    ('chemistry', 'Nature of Science'): [('S3.1', 12), ('T.1', 10), ('R2.2', 8)],
    ('chemistry', 'Options > B: Biochemistry > B.5 Vitamins'): [('R1.3', 2), ('S2.2', 2), ('S3.2', 2)],
    ('chemistry', 'Options > C: Energy > C.1 Energy sources'): [('R1.3', 4), ('R2.1', 2), ('R2.2', 2)],
    ('economics', 'Last exams 2021 > Section 1: Microeconomics > 1.1 Competitive markets: Demand and supply > Market Equilibrium > Calculating and illustrating equilibrium using linear equations'): [('3.3', 2), ('3.6', 2)],
    ('economics', 'Last exams 2021 > Section 1: Microeconomics > 1.1 Competitive markets: Demand and supply > Market Equilibrium > Equilibrium and changes to equilibrium'): [('2.3', 3)],
    ('economics', 'Last exams 2021 > Section 1: Microeconomics > 1.1 Competitive markets: Demand and supply > Market efficiency > Allocative efficiency'): [('2.3', 5), ('2.11', 2), ('2.8', 2)],
    ('economics', 'Last exams 2021 > Section 1: Microeconomics > 1.1 Competitive markets: Demand and supply > Market efficiency > Consumer surplus'): [('2.3', 3), ('4.2', 2)],
    ('economics', 'Last exams 2021 > Section 1: Microeconomics > 1.1 Competitive markets: Demand and supply > Market efficiency > Producer surplus'): [('2.3', 3), ('4.2', 2)],
    ('economics', 'Last exams 2021 > Section 1: Microeconomics > 1.2 Elasticity > Price elasticity of demand (PED) > Applications of price elasticity of demand'): [('2.5', 6)],
    ('economics', 'Last exams 2021 > Section 1: Microeconomics > 1.3 Government intervention > Indirect taxes > Specific (fixed amount) taxes and ad valorem (percentage) taxes and their impact on markets'): [('2.7', 4)],
    ('economics', 'Last exams 2021 > Section 1: Microeconomics > 1.3 Government intervention > Price controls > Price ceilings (maximum prices): rationale, consequences and examples'): [('2.7', 3)],
    ('economics', 'Last exams 2021 > Section 1: Microeconomics > 1.3 Government intervention > Price controls > Price floors (minimum prices): rationale, consequences and examples'): [('2.7', 6)],
    ('economics', 'Last exams 2021 > Section 1: Microeconomics > 1.3 Government intervention > Subsidies > Impact on markets'): [('2.7', 8), ('4.3', 2), ('3.4', 2)],
    ('economics', 'Last exams 2021 > Section 1: Microeconomics > 1.4 Market failure > Types of market failure > Common access resources and the threat to sustainability'): [('2.8', 4)],
    ('economics', 'Last exams 2021 > Section 1: Microeconomics > 1.4 Market failure > Types of market failure > Negative externalities of production and consumption'): [('2.8', 7), ('4.10', 5), ('2.7', 3)],
    ('economics', 'Last exams 2021 > Section 1: Microeconomics > 1.4 Market failure > Types of market failure > Positive externalities of production and consumption'): [('2.8', 6), ('4.10', 3), ('3.1', 2)],
    ('economics', 'Last exams 2021 > Section 1: Microeconomics > 1.5 Theory of the firm and market structures (HL only) > Monopoly > Revenue maximization'): [('2.11', 2)],
    ('economics', 'Last exams 2021 > Section 1: Microeconomics > 1.5 Theory of the firm and market structures (HL only) > Monopoly > The advantages and disadvantages of monopoly compared with perfect competition'): [('2.11', 4)],
    ('economics', 'Last exams 2021 > Section 1: Microeconomics > 1.5 Theory of the firm and market structures (HL only) > Perfect competition > Profit maximization in the long run'): [('2.11', 2)],
    ('economics', 'Last exams 2021 > Section 1: Microeconomics > 1.5 Theory of the firm and market structures (HL only) > Production and costs > Costs of production in the long run'): [('2.11', 3)],
    ('economics', 'Last exams 2021 > Section 1: Microeconomics > 1.5 Theory of the firm and market structures (HL only) > Production and costs > Production in the long run: returns to scale'): [('2.11', 3)],
    ('economics', 'Last exams 2021 > Section 1: Microeconomics > 1.5 Theory of the firm and market structures (HL only) > Revenues > Total revenue, average revenue and marginal revenue'): [('2.11', 2)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.1 The level of overall economic activity > Economic activity > Measures of economic activity: gross domestic product (GDP), and gross national product (GNP) or gross national income '): [('3.1', 12), ('3.3', 6), ('4.10', 5)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.1 The level of overall economic activity > Economic activity > The circular flow of income model'): [('3.1', 4), ('3.3', 2)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.2 Aggregate demand and aggregate supply > Aggregate demand (AD) > The components of AD'): [('4.2', 2)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.2 Aggregate demand and aggregate supply > Aggregate demand (AD) > The determinants of AD or causes of shifts in the AD curve'): [('3.2', 10), ('3.3', 4), ('3.5', 4)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.2 Aggregate demand and aggregate supply > Aggregate supply (AS) > The meaning of aggregate supply'): [('4.6', 2)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.2 Aggregate demand and aggregate supply > Equilibrium > Equilibrium in the Keynesian model'): [('3.2', 3)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.2 Aggregate demand and aggregate supply > Equilibrium > Equilibrium in the monetarist/new classical model'): [('3.2', 5), ('4.6', 2)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.2 Aggregate demand and aggregate supply > The Keynesian multiplier > The nature of the Keynesian multiplier'): [('3.6', 6), ('3.3', 4), ('3.7', 3)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.3 Macroeconomic objectives > Economic growth > Causes of economic growth'): [('3.3', 9), ('3.1', 5), ('3.2', 5)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.3 Macroeconomic objectives > Economic growth > Consequences of economic growth'): [('3.3', 3)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.3 Macroeconomic objectives > Economic growth > The meaning of economic growth'): [('3.3', 4), ('4.10', 3), ('2.8', 2)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.3 Macroeconomic objectives > Equity in the distribution of income > Indicators of income equality/inequality'): [('3.4', 6), ('4.10', 3), ('3.1', 2)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.3 Macroeconomic objectives > Equity in the distribution of income > Other measures to promote equity'): [('3.4', 2)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.3 Macroeconomic objectives > Equity in the distribution of income > Poverty'): [('3.4', 3), ('4.10', 3), ('2.11', 2)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.3 Macroeconomic objectives > Equity in the distribution of income > The relationship between equity and efficiency'): [('3.4', 4)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.3 Macroeconomic objectives > Equity in the distribution of income > The role of taxation in promoting equity'): [('3.4', 3), ('3.3', 2)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.3 Macroeconomic objectives > Low and stable rate of inflation > Consequences of inflation'): [('3.3', 3)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.3 Macroeconomic objectives > Low and stable rate of inflation > Possible relationships between unemployment and inflation'): [('3.3', 5), ('3.1', 3), ('3.6', 2)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.3 Macroeconomic objectives > Low and stable rate of inflation > The meaning of inflation, disinflation and deflation'): [('3.3', 5), ('3.1', 4), ('3.4', 2)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.3 Macroeconomic objectives > Low and stable rate of inflation > Types and causes of inflation'): [('3.3', 4), ('3.1', 2), ('3.6', 2)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.3 Macroeconomic objectives > Low unemployment > Consequences of unemployment'): [('3.3', 3)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.3 Macroeconomic objectives > Low unemployment > The meaning of unemployment'): [('3.3', 5), ('3.1', 3), ('3.6', 3)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.3 Macroeconomic objectives > Low unemployment > Types and causes of unemployment'): [('3.3', 5), ('3.6', 5), ('3.5', 4)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.4 Fiscal policy > The government budget > The budget outcome'): [('3.3', 3), ('4.5', 2), ('4.6', 2)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.4 Fiscal policy > The role of fiscal policy > Evaluation of fiscal policy'): [('3.1', 2), ('3.6', 2), ('4.10', 2)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.4 Fiscal policy > The role of fiscal policy > Fiscal policy and its impact on potential output'): [('3.6', 3)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.4 Fiscal policy > The role of fiscal policy > Fiscal policy and short-term demand management'): [('3.6', 3), ('4.6', 2)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.5 Monetary policy > Interest rates > Interest rate determination and the role of a central bank'): [('3.5', 6), ('4.6', 4), ('3.6', 3)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.5 Monetary policy > The role of monetary policy > Evaluation of monetary policy'): [('3.5', 3)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.5 Monetary policy > The role of monetary policy > Monetary policy and short-term demand management'): [('3.5', 4), ('3.2', 3), ('3.3', 2)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.6 Supply-side policies > Evaluation of supply-side policies > The strengths and weaknesses of supply-side policies'): [('3.7', 3), ('3.6', 2)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.6 Supply-side policies > Interventionist supply-side policies > Investment in infrastructure'): [('3.3', 2), ('3.4', 2), ('3.7', 2)],
    ('economics', 'Last exams 2021 > Section 2: Macroeconomics > 2.6 Supply-side policies > Market-based supply-side policies > Policies to encourage competition'): [('3.4', 2), ('3.7', 2)],
    ('economics', 'Last exams 2021 > Section 3: International economics > 3.1 International trade > Free trade > Absolute and comparative advantage'): [('4.1', 5), ('2.11', 3), ('3.3', 2)],
    ('economics', 'Last exams 2021 > Section 3: International economics > 3.1 International trade > Free trade > The World Trade Organization (WTO)'): [('4.4', 3), ('4.2', 2)],
    ('economics', 'Last exams 2021 > Section 3: International economics > 3.1 International trade > Restrictions on free trade: Trade protection > Arguments for and against trade protection (arguments against and for free trade)'): [('4.2', 6), ('4.3', 3), ('2.3', 2)],
    ('economics', 'Last exams 2021 > Section 3: International economics > 3.1 International trade > Restrictions on free trade: Trade protection > Types of trade protection'): [('4.2', 10), ('4.3', 5), ('4.1', 5)],
    ('economics', 'Last exams 2021 > Section 3: International economics > 3.2 Exchange rates > Freely floating exchange rates > Causes of changes in the exchange rate'): [('4.5', 9), ('4.6', 7), ('3.2', 5)],
    ('economics', 'Last exams 2021 > Section 3: International economics > 3.2 Exchange rates > Freely floating exchange rates > Determination of freely floating exchange rates'): [('4.5', 3), ('4.1', 2), ('4.2', 2)],
    ('economics', 'Last exams 2021 > Section 3: International economics > 3.2 Exchange rates > Freely floating exchange rates > The effects of exchange rate changes'): [('4.5', 6), ('3.2', 4), ('4.6', 3)],
    ('economics', 'Last exams 2021 > Section 3: International economics > 3.3 The balance of payments > Current account deficits > Implications of a persistent current account deficit'): [('4.6', 3), ('4.5', 2)],
    ('economics', 'Last exams 2021 > Section 3: International economics > 3.3 The balance of payments > Current account deficits > Methods to correct a persistent current account deficit'): [('4.1', 2), ('4.6', 2)],
    ('economics', 'Last exams 2021 > Section 3: International economics > 3.3 The balance of payments > Current account deficits > The Marshall-Lerner condition and the J-curve effect'): [('4.1', 2), ('4.6', 2)],
    ('economics', 'Last exams 2021 > Section 3: International economics > 3.3 The balance of payments > The structure of the balance of payments > The components of the balance of payments accounts'): [('4.6', 6), ('4.5', 4), ('3.6', 3)],
    ('economics', 'Last exams 2021 > Section 3: International economics > 3.4 Economic integration > Forms of economic integration > Trading blocs'): [('4.1', 2), ('4.4', 2)],
    ('economics', 'Last exams 2021 > Section 4: Development economics > 4.1 Economic development > The nature of economic growth and economic development > Common characteristics of economically less developed countries'): [('4.10', 4), ('4.9', 4), ('2.8', 3)],
    ('economics', 'Last exams 2021 > Section 4: Development economics > 4.2 Measuring development > Measurement methods > Composite indicators'): [('4.8', 2), ('2.8', 2), ('3.1', 2)],
    ('economics', 'Last exams 2021 > Section 4: Development economics > 4.2 Measuring development > Measurement methods > Single indicators'): [('3.1', 2), ('3.4', 2), ('4.10', 2)],
    ('economics', 'Last exams 2021 > Section 4: Development economics > 4.4 The role of international trade > International trade and economic development > Trade problems facing many economically less developed countries'): [('4.9', 2)],
    ('economics', 'Last exams 2021 > Section 4: Development economics > 4.4 The role of international trade > International trade and economic development > Trade strategies for economic growth and economic development'): [('2.7', 2), ('4.4', 2), ('3.3', 2)],
    ('economics', 'Last exams 2021 > Section 4: Development economics > 4.5 The role of foreign direct investment (FDI) > Foreign direct investment and multinational corporations (MNCs) > Advantages and disadvantages of FDI for economically less dev'): [('4.10', 3), ('2.8', 2), ('3.5', 2)],
    ('economics', 'Last exams 2021 > Section 4: Development economics > 4.5 The role of foreign direct investment (FDI) > Foreign direct investment and multinational corporations (MNCs) > The meaning of FDI and MNCs'): [('4.10', 2)],
    ('economics', 'Last exams 2021 > Section 4: Development economics > 4.6 The roles of foreign aid and multilateral development assistance > Foreign aid > Evaluation of foreign aid'): [('4.10', 2)],
    ('economics', 'Last exams 2021 > Section 4: Development economics > 4.6 The roles of foreign aid and multilateral development assistance > Multilateral development assistance > The roles of the International Monetary Fund (IMF) and the World Ban'): [('4.10', 2)],
    ('economics', 'Last exams 2021 > Section 4: Development economics > 4.8 The balance between markets and intervention > Strengths and weaknesses of interventionist policies > Market with government intervention'): [('4.10', 3), ('3.1', 2)],
    ('economics', 'Last exams 2021 > Section 4: Development economics > 4.8 The balance between markets and intervention > Strengths and weaknesses of interventionist policies > Strengths'): [('4.10', 3), ('3.3', 2)],
    ('economics', 'Last exams 2021 > Section 4: Development economics > 4.8 The balance between markets and intervention > Strengths and weaknesses of interventionist policies > Weaknesses'): [('4.10', 3), ('3.3', 2)],
    ('economics', 'Last exams 2021 > Section 4: Development economics > 4.8 The balance between markets and intervention > Strengths and weaknesses of market-oriented policies > Strengths'): [('4.10', 3), ('3.4', 2)],
    ('economics', 'Last exams 2021 > Section 4: Development economics > 4.8 The balance between markets and intervention > Strengths and weaknesses of market-oriented policies > Weaknesses'): [('4.10', 3), ('3.4', 2)],
    ('math_aa', 'Topic 1 - Algebra > 1.1 > Arithmetic sequences and series; sum of finite arithmetic series; geometric sequences and series; sum of finite and infinite geometric series.'): [('1.1', 5)],
    ('math_aa', 'Topic 1 - Core: Algebra > 1.3'): [('1.3', 3), ('1.6', 2)],
    ('math_aa', 'Topic 1 - Core: Algebra > 1.3 > Counting principles, including permutations and combinations.'): [('1.6', 2), ('1.3', 2)],
    ('math_aa', 'Topic 1 - Core: Algebra > 1.4 > Proof by mathematical induction.'): [('1.4', 4)],
    ('math_aa', 'Topic 1 - Core: Algebra > 1.7 > Powers of complex numbers: de Moivre’s theorem.'): [('1.5', 4)],
    ('math_aa', 'Topic 2 - Core: Functions and equations > 2.1 > Concept of function \\(f:x \\mapsto f\\left( x \\right)\\) : domain, range; image (value)'): [('1.4', 2)],
    ('math_aa', 'Topic 2 - Core: Functions and equations > 2.2 > The graph of a function; its equation \\(y = f\\left( x \\right)\\) .'): [('2.1', 4), ('2.2', 2), ('5.3', 2)],
    ('math_aa', 'Topic 2 - Core: Functions and equations > 2.6 > Solving polynomial equations both graphically and algebraically.'): [('2.1', 2)],
    ('math_aa', 'Topic 2 - Functions and equations > 2.7 > Solving equations, both graphically and analytically.'): [('2.1', 4), ('5.4', 2), ('1.1', 2)],
    ('math_aa', 'Topic 3 - Circular functions and trigonometry > 3.1 > The circle: radian measure of angles; length of an arc; area of a sector.'): [('3.2', 3)],
    ('math_aa', 'Topic 3 - Circular functions and trigonometry > 3.5 > Solving trigonometric equations in a finite interval, both graphically and analytically.'): [('3.3', 2)],
    ('math_aa', 'Topic 3 - Circular functions and trigonometry > 3.6 > The cosine rule.'): [('3.2', 2)],
    ('math_aa', 'Topic 3 - Core: Circular functions and trigonometry > 3.6 > Algebraic and graphical methods of solving trigonometric equations in a finite interval, including the use of trigonometric identities and factorization.'): [('3.3', 3)],
    ('math_aa', 'Topic 4 - Vectors > 4.3 > Vector equation of a line in two and three dimensions: \\(r = a + tb\\) .'): [('3.6', 5)],
    ('math_aa', 'Topic 5 - Core: Statistics and probability > 5.3 > Combined events; the formula for \\(P\\left( {A \\cup B} \\right)\\) .'): [('4.3', 4)],
    ('math_aa', 'Topic 5 - Core: Statistics and probability > 5.4 > Conditional probability; the definition \\(P\\left( {\\left. A \\right|P} \\right) = \\frac{{P\\left( {A\\mathop \\cap \\nolimits B} \\right)}}{{P\\left( B \\right)}}\\) .'): [('4.3', 2), ('4.4', 2)],
    ('math_aa', 'Topic 5 - Core: Statistics and probability > 5.5'): [('4.6', 2)],
    ('math_aa', 'Topic 5 - Core: Statistics and probability > 5.5 > Concept of discrete and continuous random variables and their probability distributions.'): [('4.6', 4), ('4.4', 3)],
    ('math_aa', 'Topic 5 - Core: Statistics and probability > 5.6 > Binomial distribution, its mean and variance.'): [('4.4', 3)],
    ('math_aa', 'Topic 5 - Statistics and probability > 5.6 > Combined events, \\(P\\left( {A \\cup B} \\right)\\) .'): [('4.3', 2)],
    ('math_aa', 'Topic 5 - Statistics and probability > 5.7 > Concept of discrete random variables and their probability distributions.'): [('4.4', 3)],
    ('math_aa', 'Topic 5 - Statistics and probability > 5.9 > Normal distributions and curves.'): [('4.5', 3), ('4.4', 2)],
    ('math_aa', 'Topic 6 - Calculus > 6.2 > Derivative of \\({x^n}\\left( {n \\in \\mathbb{Q}} \\right)\\) , \\(\\sin x\\) , \\(\\cos x\\) , \\(\\tan x\\) , \\({{\\text{e}}^x}\\) and \\(\\ln x\\) .'): [('5.1', 5), ('5.2', 2), ('2.1', 2)],
    ('math_aa', 'Topic 6 - Calculus > 6.3 > Local maximum and minimum points.'): [('5.3', 2)],
    ('math_aa', 'Topic 6 - Calculus > 6.6 > Kinematic problems involving displacement \\(s\\), velocity \\(v\\) and acceleration \\(a\\).'): [('5.3', 4), ('5.4', 3), ('5.2', 2)],
    ('math_aa', 'Topic 6 - Core: Calculus > 6.1 > Informal ideas of limit, continuity and convergence.'): [('5.3', 8), ('2.6', 2)],
    ('math_aa', 'Topic 6 - Core: Calculus > 6.2 > Implicit differentiation.'): [('5.3', 4), ('5.1', 2)],
    ('math_aa', 'Topic 6 - Core: Calculus > 6.2 > The product and quotient rules.'): [('5.1', 5), ('5.2', 5), ('5.3', 2)],
    ('math_aa', 'Topic 6 - Core: Calculus > 6.5 > Anti-differentiation with a boundary condition to determine the constant of integration.'): [('5.4', 2)],
    ('math_aa', 'Topic 6 - Core: Calculus > 6.5 > Area of the region enclosed by a curve and the \\(x\\)-axis or \\(y\\)-axis in a given interval; areas of regions enclosed by curves.'): [('5.4', 2)],
    ('math_aa', 'Topic 6 - Core: Calculus > 6.5 > Definite integrals.'): [('5.4', 2)],
    ('math_ai', 'Topic 2 - Descriptive statistics > 2.6 > Measures of dispersion: range, interquartile range, standard deviation.'): [('4.1', 3)],
    ('math_ai', 'Topic 3 - Logic, sets and probability > 3.7 > Probability of combined events, mutually exclusive events, independent events.'): [('4.3', 8), ('5.2', 4)],
    ('math_ai', 'Topic 4 - Statistical applications > 4.3 > The regression line for \\(y \\) on \\(x \\).'): [('4.2', 3)],
    ('math_ai', 'Topic 4 - Statistical applications > 4.4 > The \\({\\chi ^2}\\) test for independence: formulation of null and alternative hypotheses; significance levels; contingency tables; expected frequencies; degrees of freedom; \\(p\\)-values.'): [('4.5', 3), ('4.1', 2)],
    ('math_ai', 'Topic 5 - Geometry and trigonometry > 5.3 > Use of the sine rule: \\(\\frac{a}{{\\sin A}} = \\frac{b}{{\\sin B}} = \\frac{c}{{\\sin C}}\\).'): [('3.1', 3), ('1.1', 2)],
    ('math_ai', 'Topic 6 - Mathematical models > 6.2 > Linear models.'): [('2.2', 4)],
    ('math_ai', 'Topic 6 - Mathematical models > 6.5 > Models using functions of the form \\(f\\left( x \\right) = a{x^m} + b{x^n} + \\ldots \\); \\(m,n \\in \\mathbb{Z}\\) .'): [('2.2', 2), ('5.1', 2)],
    ('math_ai', "Topic 7 - Introduction to differential calculus > 7.2 > The principle that \\(f\\left( x \\right) = a{x^n} \\Rightarrow f'\\left( x \\right) = an{x^{n - 1}}\\) ."): [('2.2', 2), ('5.1', 2)],
    ('math_ai', 'Topic 7 - Introduction to differential calculus > 7.3 > Equation of the tangent at a given point.'): [('5.1', 3)],
    ('math_ai', 'Topic 7 - Introduction to differential calculus > 7.5 > Values of x where the gradient of a curve is zero.'): [('2.2', 5), ('5.1', 5), ('2.1', 3)],
    ('math_ai', 'Topic 7 - Introduction to differential calculus > 7.6 > Optimization problems.'): [('2.2', 2), ('5.1', 2)],
    ('physics', 'Additional higher level (AHL) > Topic 10: Fields > 10.1 – Describing fields'): [('D.2', 16), ('D.1', 13), ('A.4', 3)],
    ('physics', 'Additional higher level (AHL) > Topic 10: Fields > 10.2 – Fields at work'): [('D.1', 28), ('D.2', 18), ('A.2', 4)],
    ('physics', 'Additional higher level (AHL) > Topic 11: Electromagnetic induction > 11.1 – Electromagnetic induction'): [('D.4', 29), ('B.4', 4), ('B.5', 3)],
    ('physics', 'Additional higher level (AHL) > Topic 11: Electromagnetic induction > 11.2 – Power generation and transmission'): [('B.5', 2), ('B.4', 2), ('D.4', 2)],
    ('physics', 'Additional higher level (AHL) > Topic 11: Electromagnetic induction > 11.3 – Capacitance'): [('D.2', 4), ('A.5', 2), ('C.1', 2)],
    ('physics', 'Additional higher level (AHL) > Topic 12: Quantum and nuclear physics > 12.1 – The interaction of matter with radiation'): [('E.2', 35), ('E.1', 5), ('B.5', 2)],
    ('physics', 'Additional higher level (AHL) > Topic 12: Quantum and nuclear physics > 12.2 – Nuclear physics'): [('E.3', 19), ('E.1', 10), ('C.3', 3)],
    ('physics', 'Additional higher level (AHL) > Topic 9: Wave phenomena'): [('C.3', 5), ('T.1', 2)],
    ('physics', 'Additional higher level (AHL) > Topic 9: Wave phenomena > 9.1 – Simple harmonic motion'): [('C.1', 25), ('C.3', 7), ('A.4', 4)],
    ('physics', 'Additional higher level (AHL) > Topic 9: Wave phenomena > 9.2 – Single-slit diffraction'): [('C.3', 14), ('A.2', 2), ('A.4', 2)],
    ('physics', 'Additional higher level (AHL) > Topic 9: Wave phenomena > 9.3 – Interference'): [('C.3', 13), ('A.2', 2), ('A.4', 2)],
    ('physics', 'Additional higher level (AHL) > Topic 9: Wave phenomena > 9.4 – Resolution'): [('C.3', 4)],
    ('physics', 'Additional higher level (AHL) > Topic 9: Wave phenomena > 9.5 – Doppler effect'): [('C.5', 13), ('C.3', 7), ('A.4', 3)],
    ('physics', 'Core > Topic 1: Measurements and uncertainties > 1.1 – Measurements in physics'): [('T.1', 16), ('A.1', 7), ('A.2', 7)],
    ('physics', 'Core > Topic 1: Measurements and uncertainties > 1.2 – Uncertainties and errors'): [('T.1', 17), ('A.2', 3), ('E.2', 2)],
    ('physics', 'Core > Topic 1: Measurements and uncertainties > 1.3 – Vectors and scalars'): [('A.2', 11), ('T.1', 8), ('A.1', 7)],
    ('physics', 'Core > Topic 2: Mechanics > 2.1 – Motion'): [('A.1', 54), ('A.2', 30), ('A.3', 14)],
    ('physics', 'Core > Topic 2: Mechanics > 2.2 – Forces'): [('A.2', 83), ('A.3', 26), ('A.1', 21)],
    ('physics', 'Core > Topic 2: Mechanics > 2.3 – Work, energy, and power'): [('A.3', 69), ('A.2', 47), ('A.1', 17)],
    ('physics', 'Core > Topic 2: Mechanics > 2.4 – Momentum and impulse'): [('A.2', 39), ('A.3', 25), ('A.1', 16)],
    ('physics', 'Core > Topic 3: Thermal physics > 3.1 – Thermal concepts'): [('B.1', 38), ('B.3', 10), ('A.3', 7)],
    ('physics', 'Core > Topic 3: Thermal physics > 3.2 – Modelling a gas'): [('B.3', 51), ('B.1', 17), ('B.2', 5)],
    ('physics', 'Core > Topic 4: Waves > 4.1 – Oscillations'): [('C.1', 31), ('C.2', 16), ('C.4', 10)],
    ('physics', 'Core > Topic 4: Waves > 4.2 – Travelling waves'): [('C.2', 25), ('C.3', 15), ('C.4', 14)],
    ('physics', 'Core > Topic 4: Waves > 4.3 – Wave characteristics'): [('C.3', 12), ('C.1', 6), ('C.2', 6)],
    ('physics', 'Core > Topic 4: Waves > 4.4 – Wave behaviour'): [('C.3', 29), ('C.1', 6), ('C.2', 6)],
    ('physics', 'Core > Topic 4: Waves > 4.5 – Standing waves'): [('C.4', 31), ('C.1', 12), ('B.5', 10)],
    ('physics', 'Core > Topic 5: Electricity and magnetism > 5.1 – Electric fields'): [('D.2', 25), ('D.3', 12), ('B.5', 11)],
    ('physics', 'Core > Topic 5: Electricity and magnetism > 5.2 – Heating effect of electric currents'): [('B.5', 47), ('E.3', 6), ('A.3', 4)],
    ('physics', 'Core > Topic 5: Electricity and magnetism > 5.3 – Electric cells'): [('B.5', 14), ('A.5', 2), ('E.3', 2)],
    ('physics', 'Core > Topic 5: Electricity and magnetism > 5.4 – Magnetic effects of electric currents'): [('D.3', 34), ('B.5', 8), ('A.2', 6)],
    ('physics', 'Core > Topic 6: Circular motion and gravitation > 6.1 – Circular motion'): [('A.2', 41), ('D.1', 10), ('A.3', 8)],
    ('physics', 'Core > Topic 6: Circular motion and gravitation > 6.2 – Newton’s law of gravitation'): [('D.1', 27), ('A.2', 10), ('A.3', 4)],
    ('physics', 'Core > Topic 7: Atomic, nuclear and particle physics > 7.1 – Discrete energy and radioactivity'): [('E.3', 45), ('E.1', 25), ('C.1', 9)],
    ('physics', 'Core > Topic 7: Atomic, nuclear and particle physics > 7.2 – Nuclear reactions'): [('E.3', 16), ('A.3', 5), ('E.4', 5)],
    ('physics', 'Core > Topic 7: Atomic, nuclear and particle physics > 7.3 – The structure of matter'): [('C.1', 2), ('E.3', 2)],
    ('physics', 'Core > Topic 8: Energy production > 8.1 – Energy sources'): [('A.3', 8), ('E.4', 7), ('B.5', 4)],
    ('physics', 'Core > Topic 8: Energy production > 8.2 – Thermal energy transfer'): [('B.2', 28), ('B.1', 20), ('D.1', 6)],
    ('physics', 'Option A: Relativity > Option A: Relativity (Core topics) > A.1 – The beginnings of relativity'): [('B.5', 9), ('D.2', 6), ('A.2', 4)],
    ('physics', 'Option B: Engineering physics > Option B: Engineering physics (Additional higher level option topics) > B.4 – Forced vibrations and resonance (HL only)'): [('C.4', 3)],
}


# Hand fixes for old-syllabus sections whose learned mapping was clearly wrong (found in the topic audit, 2026-12-11).
# (subject, words in the deepest section name, current code or None = leave untagged). Checked before every other rule.
SECTION_FIXES = [
    ("math_aa", "power series", "5.7"),             # Maclaurin series (HL), not 1.1 Sequences and series
    ("math_ai", "derivative of functions", "5.1"),  # differentiation, not 1.3 Exponents and logarithms
    ("sehs", "measurement and evaluation", None),   # no clear current topic; was C.1 Individual differences
]


def section_fix(subject: str, section: str):
    """(True, code) when a hand fix covers this section, else (False, None)."""
    low = section.lower()
    for s_, words, code in SECTION_FIXES:
        if s_ == subject and words in low:
            return True, code
    return False, None

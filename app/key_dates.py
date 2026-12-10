"""School key dates for the IB24 class (tests, coursework deadlines, final exam papers).

This is the core list. At start-up it is copied into the `key_dates` table, and every account
gets the dates that match its subjects and levels (see app/keydates.py). Edit this file, not
the database, and redeploy.

Sources (uploaded by the admin on 2026-12-09):
  - "IB24 Test schedule and deadlines" (day-by-day school calendar)          -> src "schedule"
  - "IB24 Internal Assessment (IA) and EE deadlines 2026-2027" (by week)      -> src "ia-list"
  - IB "May 2027 final examination schedule"                                  -> app/key_dates_exams.py

Rules used when copying the school lists:
  - Individual orals (IOs) are left out: they are booked per student.
  - Catch-up sessions, trips, contests and school events are left out.
  - "subjects": catalogue keys this date is for. None means every student (TOK, EE, CAS).
    English A / Swedish A list both the Language and Literature and the Literature keys,
    because the school lists them only as "Eng A" / "Swedish A".
  - "levels": ["HL"], ["SL"] or None for both. A level is only set when the school list names it.
  - The IA list gives only a week for most deadlines. Those are set to the Monday of that week
    (so nobody is late) and the note says so.
  - "topics": {subject key: [catalogue topic codes]} when the test names chapters or units,
    taken from the class textbook's contents (filled in from app/key_dates_topics.py).
"""
from __future__ import annotations

WEEK_ONLY = "The school list gives only week {w} ({span}), so it is set to the Monday. Check the exact day with your teacher."
ENG_A = ["lang_a_ll:English", "lang_a_lit:English"]
SWE_A = ["lang_a_ll:Swedish", "lang_a_lit:Swedish"]


def T(id, date, subjects, title, levels=None, note=None, prep=None, src="schedule"):
    return dict(id=id, date=date, kind="test", subjects=subjects, levels=levels, title=title, note=note, prep=prep, src=src)


def D(id, date, subjects, title, levels=None, note=None, prep=None, src="schedule"):
    return dict(id=id, date=date, kind="deadline", subjects=subjects, levels=levels, title=title, note=note, prep=prep, src=src)


KEY_DATES: list[dict] = [
    # ───────────── tests (school test schedule) ─────────────
    T("t-2026-10-02-eng-p2", "2026-10-02", ENG_A, "Paper 2 (school test)", ["SL"]),
    T("t-2026-10-05-bm-rev", "2026-10-05", ["business_management"], "Revision test"),
    T("t-2026-10-07-aa-sl-ch8", "2026-10-07", ["math_aa"], "Test: chapter 8", ["SL"]),
    T("t-2026-10-12-bm-p2", "2026-10-12", ["business_management"], "Paper 2 (school test)"),
    T("t-2026-10-14-chem-17-13", "2026-10-14", ["chemistry"], "Chapters 17 and 13"),
    T("t-2026-10-23-hist-p2", "2026-10-23", ["history"], "Paper 2 (school test)"),
    T("t-2026-11-03-phys-e", "2026-11-03", ["physics"], "Unit E"),
    T("t-2026-11-09-aa-hl-1", "2026-11-09", ["math_aa"], "HL test 1", ["HL"]),
    T("t-2026-11-12-chem-18-15", "2026-11-12", ["chemistry"], "Chapters 18 and 15", ["SL"],
      "The schedule lists the HL version of this test on Thu 26 Nov."),
    T("t-2026-11-17-cs-a4", "2026-11-17", ["computer_science"], "A4 Machine learning and databases"),
    T("t-2026-11-18-ess-5-8", "2026-11-18", ["ess"], "Topics 5 and 8"),
    T("t-2026-11-26-chem-18-15-hl", "2026-11-26", ["chemistry"], "Chapters 18 and 15 (HL)", ["HL"]),
    T("t-2026-12-04-bm-rev", "2026-12-04", ["business_management"], "Revision test"),
    T("t-2026-12-07-bm-p3", "2026-12-07", ["business_management"], "Paper 3 (school test)", ["HL"]),
    T("t-2026-12-16-ai-sl-10-11", "2026-12-16", ["math_ai"], "Test: chapters 10 and 11", ["SL"]),
    T("t-2026-12-16-ai-hl-8-10", "2026-12-16", ["math_ai"], "HL test: chapters 8, 9 and 10", ["HL"],
      "Listed as 'AI. Mathematics HL Test chapters 8+9+10', next to the AI SL test."),
    T("t-2026-12-18-chem", "2026-12-18", ["chemistry"], "Chemistry test", None, "Last day before the Christmas break."),
    T("t-2027-01-12-phys-ab", "2027-01-12", ["physics"], "Units A and B (HL)", ["HL"], prep=120),
    T("t-2027-02-03-aa-hl-2", "2027-02-03", ["math_aa"], "HL test 2", ["HL"], prep=120),
    T("t-2027-02-04-chem-20", "2027-02-04", ["chemistry"], "Chapter 20"),
    T("t-2027-02-12-bm-p2", "2027-02-12", ["business_management"], "Paper 2 (school test)"),
    T("t-2027-02-26-bm-p1", "2027-02-26", ["business_management"], "Paper 1 (school test)"),
    T("t-2027-03-02-chem-11", "2027-03-02", ["chemistry"], "Chapter 11"),
    T("t-2027-03-10-eng-p2", "2027-03-10", ENG_A, "Paper 2 (school test)", ["SL"]),
    T("t-2027-03-17-ai-hl", "2027-03-17", ["math_ai"], "HL test", ["HL"], prep=120),
    T("t-2027-03-19-psy-culture", "2027-03-19", ["psychology"], "Culture, emic and etic"),
    T("t-2027-03-23-phys-cde", "2027-03-23", ["physics"], "Units C, D and E (HL)", ["HL"], prep=150),
    T("t-2027-03-24-eng-p1", "2027-03-24", ENG_A, "Paper 1 (school test)", ["SL"]),
    T("t-2027-04-08-chem-21-22", "2027-04-08", ["chemistry"], "Chapters 21 and 22"),

    # ───────────── deadlines (test schedule gives the day) ─────────────
    D("d-2026-09-02-ai-ia-proposal", "2026-09-02", ["math_ai"], "IA proposal", ["HL"]),
    D("d-2026-10-22-ee-first", "2026-10-22", None, "Extended Essay first draft", note="Due 18:00.", prep=240),
    D("d-2026-11-06-swe-a-essay-first", "2026-11-06", SWE_A, "HL essay first draft", ["HL"]),
    D("d-2026-11-29-phys-ia-first", "2026-11-29", ["physics"], "IA first draft"),
    D("d-2026-12-11-psy-ia-final", "2026-12-11", ["psychology"], "IA final draft",
      note="The IA deadline list says week 45; the newer test schedule says Fri 11 Dec."),
    D("d-2026-12-11-ai-ia-first", "2026-12-11", ["math_ai"], "IA first draft",
      note="The test schedule gives Fri 11 Dec for HL; the IA list puts SL and HL in the same week."),
    D("d-2027-01-15-tok-first", "2027-01-15", None, "TOK essay first draft", prep=300),
    D("d-2027-01-22-swe-a-essay-final-draft", "2027-01-22", SWE_A, "HL essay final draft", ["HL"]),
    D("d-2027-02-05-phys-ia-final", "2027-02-05", ["physics"], "IA final draft", prep=240),
    D("d-2027-02-10-ai-ia-final", "2027-02-10", ["math_ai"], "IA final", prep=300,
      note="The test schedule gives Wed 10 Feb for HL; the IA list puts SL and HL in week 6."),
    D("d-2027-03-01-cas-reflection", "2027-03-01", None, "CAS final reflection", prep=60),
    D("d-2027-03-04-tok-final", "2027-03-04", None, "TOK essay final draft and PPF", prep=240,
      note="The test schedule lists this for IB24B. Check your class's date."),
    D("d-2027-03-10-ee-tok-upload", "2027-03-10", None, "EE and TOK essay: final upload", prep=60,
      note="Final checks only: formatting, references, word count."),
    D("d-2027-03-10-group1-hl-essay", "2027-03-10", ENG_A + SWE_A, "HL essay: final upload", ["HL"], prep=60),

    # ───────────── deadlines (IA list, week only) ─────────────
    D("d-w36-eng-a-essay-first", "2026-08-31", ENG_A, "HL essay first draft", ["HL"], WEEK_ONLY.format(w=36, span="31 Aug-4 Sep"), src="ia-list"),
    D("d-w37-bm-ia-first", "2026-09-07", ["business_management"], "IA first draft", None, WEEK_ONLY.format(w=37, span="7-11 Sep"), src="ia-list"),
    D("d-w37-hist-ia-first", "2026-09-07", ["history"], "IA first draft", None, WEEK_ONLY.format(w=37, span="7-11 Sep"), src="ia-list"),
    D("d-w39-psy-ia-first", "2026-09-21", ["psychology"], "IA first draft", None, WEEK_ONLY.format(w=39, span="21-25 Sep"), src="ia-list"),
    D("d-w40-eng-a-essay", "2026-09-28", ENG_A, "HL essay", ["HL"], WEEK_ONLY.format(w=40, span="28 Sep-2 Oct"), src="ia-list"),
    D("d-w45-ess-ia-first", "2026-11-02", ["ess"], "IA first draft", None, WEEK_ONLY.format(w=45, span="2-6 Nov"), src="ia-list"),
    D("d-w48-bio-ia-first", "2026-11-23", ["biology"], "IA first draft", None, WEEK_ONLY.format(w=48, span="23-27 Nov"), src="ia-list"),
    D("d-w49-cs-ia-first", "2026-11-30", ["computer_science"], "IA first draft", None, WEEK_ONLY.format(w=49, span="30 Nov-4 Dec"), src="ia-list"),
    D("d-w49-chem-ia-first", "2026-11-30", ["chemistry"], "IA first draft", None, WEEK_ONLY.format(w=49, span="30 Nov-4 Dec"), src="ia-list"),
    D("d-w50-aa-ia-first", "2026-12-07", ["math_aa"], "IA first draft", None, WEEK_ONLY.format(w=50, span="7-11 Dec"), src="ia-list"),
    D("d-w50-va-ia-first", "2026-12-07", ["visual_arts"], "IA first draft", None, WEEK_ONLY.format(w=50, span="7-11 Dec"), src="ia-list"),
    D("d-w51-hist-ia-final", "2026-12-14", ["history"], "IA final draft", None, WEEK_ONLY.format(w=51, span="14-18 Dec"), 240, src="ia-list"),
    D("d-w51-bm-ia-final", "2026-12-14", ["business_management"], "IA final draft", None, WEEK_ONLY.format(w=51, span="14-18 Dec"), 240, src="ia-list"),
    D("d-w51-ee-final", "2026-12-14", None, "Extended Essay final draft", None, WEEK_ONLY.format(w=51, span="14-18 Dec") + " Hand it to your supervisor.", 300, src="ia-list"),
    D("d-w04-bio-ia-final", "2027-01-25", ["biology"], "IA final draft", None, WEEK_ONLY.format(w=4, span="25-29 Jan"), 240, src="ia-list"),
    D("d-w04-cas-complete", "2027-01-25", None, "CAS: all experiences complete", None, WEEK_ONLY.format(w=4, span="25-29 Jan"), 60, src="ia-list"),
    D("d-w04-ess-ia-final", "2027-01-25", ["ess"], "IA final", None, WEEK_ONLY.format(w=4, span="25-29 Jan"), 240, src="ia-list"),
    D("d-w05-cs-ia-final", "2027-02-01", ["computer_science"], "IA final draft", None, WEEK_ONLY.format(w=5, span="1-5 Feb"), 240, src="ia-list"),
    D("d-w05-swe-a-essay-final", "2027-02-01", SWE_A, "HL essay final", ["HL"], WEEK_ONLY.format(w=5, span="1-5 Feb"), src="ia-list"),
    D("d-w06-aa-ia-final", "2027-02-08", ["math_aa"], "IA final", None, WEEK_ONLY.format(w=6, span="8-12 Feb"), 300, src="ia-list"),
    D("d-w08-chem-ia-final", "2027-02-22", ["chemistry"], "IA final draft", None, WEEK_ONLY.format(w=8, span="22-26 Feb"), 240, src="ia-list"),
    D("d-w08-swe-b-ia-final", "2027-02-22", ["lang_b:Swedish"], "IA final", None,
      WEEK_ONLY.format(w=8, span="22-26 Feb") + " The school list is hard to read for Swedish B; it also mentions weeks 5, 6 and 9.", src="ia-list"),
    D("d-w09-va-early", "2027-03-01", ["visual_arts"], "Early components (AIP) final", None, WEEK_ONLY.format(w=9, span="1-5 Mar"), src="ia-list"),
    D("d-w12-va-ia-final", "2027-03-22", ["visual_arts"], "IA final", None, WEEK_ONLY.format(w=12, span="22-26 Mar"), 240, src="ia-list"),
]

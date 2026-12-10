"""Syllabus topics each school test covers: {key date id: {subject key: [catalogue topic codes]}}.

Chapter numbers were matched to the class textbooks' contents (Chemistry: Owen, Cambridge 2023;
Maths AI: Oxford 2019; Maths AA SL: Pearson 2019). Units map directly for Physics.
"""

TEST_TOPICS: dict[str, dict[str, list[str]]] = {'t-2026-10-07-aa-sl-ch8': {'math_aa': ['4.3']},
 't-2026-10-14-chem-17-13': {'chemistry': ['R2.2', 'R1.2']},
 't-2026-11-03-phys-e': {'physics': ['E.1', 'E.2', 'E.3', 'E.4', 'E.5']},
 't-2026-11-12-chem-18-15': {'chemistry': ['R2.3', 'R1.4']},
 't-2026-11-17-cs-a4': {'computer_science': ['A']},
 't-2026-11-18-ess-5-8': {'ess': ['5.1', '5.2', '8.1', '8.2', '8.3']},
 't-2026-11-26-chem-18-15-hl': {'chemistry': ['R2.3', 'R1.4']},
 't-2026-12-16-ai-hl-8-10': {'math_ai': ['2.2', '3.2', '1.4', '1.5', '3.6', '4.7', '5.1', '5.3']},
 't-2026-12-16-ai-sl-10-11': {'math_ai': ['1.3', '2.2']},
 't-2027-01-12-phys-ab': {'physics': ['A.1', 'A.2', 'A.3', 'A.4', 'A.5', 'B.1', 'B.2', 'B.3', 'B.4', 'B.5']},
 't-2027-02-04-chem-20': {'chemistry': ['R3.2']},
 't-2027-03-02-chem-11': {'chemistry': ['S3.2']},
 't-2027-03-19-psy-culture': {'psychology': ['SOC']},
 't-2027-03-23-phys-cde': {'physics': ['C.1', 'C.2', 'C.3', 'C.4', 'C.5', 'D.1', 'D.2', 'D.3', 'D.4', 'E.1', 'E.2', 'E.3', 'E.4', 'E.5']},
 't-2027-04-08-chem-21-22': {'chemistry': ['R3.3', 'R3.4']}}

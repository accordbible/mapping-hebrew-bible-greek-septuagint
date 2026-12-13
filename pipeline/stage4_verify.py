#!/usr/bin/env python3
"""Stage 4: automatic verification gates on the word alignment.

Checks per book (1-39):
  - base coverage: matched / unmapped word counts
  - unmapped word frequency (top 15 Hebrew, top 15 Greek, per book)
  - mean / histogram of confidence among paired words
  - gloss-agreement rate (token overlap > 0 among paired words)
  - order-inversion rate within verse (monotonicity violations)
Plus landmark-verse spot checks printed in full.

Output: word_mapping/stage4_verification_report.md (+ stdout summary)
"""
import sqlite3, os, re, json
from collections import defaultdict, Counter

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)

he = sqlite3.connect(f"file:{os.path.join(BASE, 'morphology.sqlite')}?mode=ro", uri=True)
gr = sqlite3.connect(f"file:{os.path.join(BASE, 'morphologyLXX.sqlite')}?mode=ro", uri=True)
a = sqlite3.connect(os.path.join(HERE, "stage2_alignments.sqlite"))

HINFO = {w: (b, c, v, word, gl, mc) for w, b, c, v, word, gl, mc in he.execute(
    "SELECT WordID, Book, Chapter, Verse, Word, Interlinear, MorphologyCode FROM morphology WHERE Book<=39")}
GINFO = {w: (b, c, v, word, gl1, gl2, mc) for w, b, c, v, word, gl1, gl2, mc in gr.execute(
    "SELECT WordID, Book, Chapter, Verse, Word, Interlinear, LiteralTranslation, MorphologyCode "
    "FROM morphology WHERE Book<=39 AND Source='main'")}

pair_rows = list(a.execute("SELECT HeWordID, GrWordID, MoveType, Score, Conf FROM pairs"))
gap_rows = list(a.execute("SELECT Side, WordID, Word FROM gaps"))

TOK = re.compile(r"[A-Za-z][A-Za-z'-]*")
def toks(s):
    return frozenset(t.lower() for t in TOK.findall(s or "") if len(t) > 2)

stats = defaultdict(lambda: defaultdict(int))
unm_h = defaultdict(Counter); unm_g = defaultdict(Counter)
conf_hist = defaultdict(Counter)
inv = defaultdict(lambda: [0, 0])  # book -> [inverted_pairs, verse_windows_checked]
gloss_hit = defaultdict(lambda: [0, 0])

for hid, gid, mv, sc, cf in pair_rows:
    hb, hc, hv = HINFO[hid][0], HINFO[hid][1], HINFO[hid][2]
    gb, gc, gv = GINFO[gid][0], GINFO[gid][1], GINFO[gid][2]
    stats[hb]["pairs"] += 1
    conf_hist[hb][min(9, cf // 10)] += 1
    s = toks(HINFO[hid][4]) & (toks(GINFO[gid][4]) | toks(GINFO[gid][5]))
    gloss_hit[hb][0] += 1 if s else 0
    gloss_hit[hb][1] += 1

for side, wid, word in gap_rows:
    b = (HINFO if side == "H" else GINFO).get(wid)
    if not b:
        continue    # gap word of the other side (e.g. group-level) - skip
    book = b[0]
    stats[book]["gap_" + side] += 1
    (unm_h if side == "H" else unm_g)[book][word] += 1

for b in HINFO.values():
    stats[b[0]]["he_words"] += 1
for w, (b, c, v, *_ ) in GINFO.items():
    stats[b]["gr_words"] += 1

# order inversions within verse-pair groups
vers_h = defaultdict(list); vers_g = defaultdict(list)
for hid, gid, *_ in pair_rows:
    key = (HINFO[hid][0], HINFO[hid][1], HINFO[hid][2])
    vers_h[key].append((hid, gid))
for key, lst in vers_h.items():
    # collect greek ids in hebrew order; count descents
    gs = [g for _, g in sorted([(hid, gid) for hid, gid in lst])]
    for k in range(1, len(gs)):
        inv[key[0]][1] += 1
        if gs[k] < gs[k - 1]:
            inv[key[0]][0] += 1

BOOKS = {1: "Genesis", 2: "Exodus", 3: "Leviticus", 4: "Numbers", 5: "Deuteronomy",
         6: "Joshua", 7: "Judges", 8: "Ruth", 9: "1Samuel", 10: "2Samuel", 11: "1Kings",
         12: "2Kings", 13: "1Chronicles", 14: "2Chronicles", 15: "Ezra", 16: "Nehemiah",
         17: "Esther", 18: "Job", 19: "Psalms", 20: "Proverbs", 21: "Ecclesiastes",
         22: "Song", 23: "Isaiah", 24: "Jeremiah", 25: "Lamentations", 26: "Ezekiel",
         27: "Daniel", 28: "Hosea", 29: "Joel", 30: "Amos", 31: "Obadiah", 32: "Jonah",
         33: "Micah", 34: "Nahum", 35: "Habakkuk", 36: "Zephaniah", 37: "Haggai",
         38: "Zechariah", 39: "Malachi"}

rep = os.path.join(HERE, "stage4_verification_report.md")
tot_h = tot_g = 0
lines = ["# Stage 4 — automatic verification report\n",
         "| Book | name | pairs | heb words | gr words | H unmapped | G unmapped | gloss>0 | inversions |\n",
         "|---|---|---|---|---|---|---|---|---|\n"]
for b in range(1, 40):
    s = stats[b]
    tot_h += s["he_words"]; tot_g += s["gr_words"]
    gh, gN = gloss_hit[b]
    iv, ic = inv[b]
    lines.append(
        f"| {b} | {BOOKS[b]} | {s['pairs']} | {s['he_words']} | {s['gr_words']} | "
        f"{s['gap_H']} | {s['gap_G']} | {gh}/{gN} ({100*gh/max(1,gN):.0f}%) | {iv}/{ic} |\n")

tot_pairs = sum(stats[b]["pairs"] for b in stats)
tot_gh = sum(v[0] for v in gloss_hit.values()); tot_gN = sum(v[1] for v in gloss_hit.values())
tot_iv = sum(v[0] for v in inv.values()); tot_ic = sum(v[1] for v in inv.values())
lines.append(f"\n**Total pairs: {tot_pairs}**; gloss-agreement {tot_gh}/{tot_gN} "
             f"({100*tot_gh/max(1,tot_gN):.0f}%); inversions {tot_iv}/{tot_ic} "
             f"({100*tot_iv/max(1,tot_ic):.1f}%)\n")

lines.append("\n## Top unmapped Hebrew words (whole OT)\n")
allh = Counter()
for c in unm_h.values(): allh.update(c)
for w, n in allh.most_common(20):
    lines.append(f"- `{w}` × {n}\n")
lines.append("\n## Top unmapped Greek words (whole OT)\n")
allg = Counter()
for c in unm_g.values(): allg.update(c)
for w, n in allg.most_common(20):
    lines.append(f"- `{w}` × {n}\n")

lines.append("\n## Confidence distribution (per book, decile buckets 0-9)\n")
lines.append("| Book | " + " | ".join(str(i) for i in range(10)) + " |\n|---|" + "---|" * 10 + "\n")
for b in range(1, 40):
    h = conf_hist[b]
    lines.append(f"| {b} | " + " | ".join(str(h.get(i, 0)) for i in range(10)) + " |\n")

# landmark spot checks
marks = [(1, 1, 1), (1, 1, 3), (2, 20, 13), (19, 22, 1), (23, 7, 14), (23, 53, 1),
         (24, 29, 11), (27, 3, 28), (40, None, None)]
lm = ["\n## Landmark verses (Hebrew word -> Greek words)\n"]
for b, c, v in [(1, 1, 1), (19, 22, 1), (23, 7, 14), (24, 29, 11), (18, 1, 1)]:
    rows = defaultdict(list)
    for hid, gid, mv, sc, cf in pair_rows:
        hb, hc, hv, *_ = HINFO[hid]
        if (hb, hc, hv) == (b, c, v):
            rows[hid].append(GINFO[gid][3])
    # Hebrew words may be unmapped; include gaps
    for hid in sorted(rows):
        lm.append(f"- {b}:{c}:{v} `{HINFO[hid][3]}` -> {' '.join(rows[hid])}\n")
lines += lm

open(rep, "w", encoding="utf-8").write("".join(lines))
print("pairs:", tot_pairs, "| he words:", tot_h, "| gr words:", tot_g,
      "| gloss-agreement:", f"{100*tot_gh/max(1,tot_gN):.0f}%",
      "| inversions:", f"{100*tot_iv/max(1,tot_ic):.1f}%")
print("report:", rep)

#!/usr/bin/env python3
"""Stage 1: versification audit — pair every MT-grid verse (Books 1-39)
between morphology.sqlite (Hebrew) and morphologyLXX.sqlite (Greek, main).

Outputs (word_mapping/):
  stage1_verse_pairs.tsv        one row per verse pair + flags + word counts
  stage1_verse_pairs.sqlite     tables verse_pairs, meta
  versification_report.md       per-book human-readable audit
"""
import sqlite3, os, re
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
HE_DB = f"file:{os.path.join(HERE, '..', 'morphology.sqlite')}?mode=ro"
GR_DB = f"file:{os.path.join(HERE, '..', 'morphologyLXX.sqlite')}?mode=ro"

he = sqlite3.connect(HE_DB, uri=True)
gr = sqlite3.connect(GR_DB, uri=True)

he_v = set(he.execute("SELECT DISTINCT Book, Chapter, Verse FROM morphology WHERE Book<=39"))
gr_v = set(gr.execute("SELECT DISTINCT Book, Chapter, Verse FROM morphology WHERE Book<=39 AND Source='main'"))

he_wc = {(b, c, v): n for b, c, v, n in he.execute(
    "SELECT Book, Chapter, Verse, count(1) FROM morphology WHERE Book<=39 GROUP BY Book, Chapter, Verse")}
gr_wc = {(b, c, v): n for b, c, v, n in gr.execute(
    "SELECT Book, Chapter, Verse, count(1) FROM morphology WHERE Book<=39 AND Source='main' GROUP BY Book, Chapter, Verse")}

# Rahlfs refs per Greek verse (take the set; a verse normally has one)
gr_rahlfs = defaultdict(set)
rh = re.compile(r"^(\d+):(\d+)$")
for b, c, v, ref in gr.execute(
        "SELECT DISTINCT Book, Chapter, Verse, VerseRahlfs FROM morphology WHERE Book<=39 AND Source='main'"):
    gr_rahlfs[(b, c, v)].add(ref)

both = sorted(he_v & gr_v)
he_only = sorted(he_v - gr_v)
gr_only = sorted(gr_v - he_v)

# verses whose Rahlfs ref differs from the grid position (order-shift zones)
rahlfs_shift = []
for (b, c, v) in sorted(gr_v):
    refs = set()
    for r in gr_rahlfs[(b, c, v)]:
        m = rh.match(r or "")
        if m:
            rr = (int(m.group(1)), int(m.group(2)))
            if rr != (c, v):
                refs.add(rr)
    if refs:
        rahlfs_shift.append((b, c, v, ";".join(f"{a}:{o}" for a, o in sorted(refs))))

out_tsv = os.path.join(HERE, "stage1_verse_pairs.tsv")
with open(out_tsv, "w", encoding="utf-8") as f:
    f.write("Book\tChapter\tVerse\tInHebrew\tInGreek\tGreekVerseRahlfs\tShiftedInRahlfs\tHebrewWords\tGreekWords\n")
    for (b, c, v) in sorted(he_v | gr_v):
        ih = (b, c, v) in he_v
        ig = (b, c, v) in gr_v
        refs = ";".join(sorted(gr_rahlfs.get((b, c, v), [])))
        shift = "Y" if (b, c, v) in {r[:3] for r in rahlfs_shift} else ("N" if ig else "")
        f.write(f"{b}\t{c}\t{v}\t{'Y' if ih else 'N'}\t{'Y' if ig else 'N'}\t{refs}\t{shift}\t"
                f"{he_wc.get((b, c, v), '')}\t{gr_wc.get((b, c, v), '')}\n")

# per-book report
def book_stats():
    by_book = defaultdict(lambda: [0, 0, 0, 0])  # both, he_only, gr_only, rahlfs_shift
    for (b, c, v) in both: by_book[b][0] += 1
    for (b, c, v) in he_only: by_book[b][1] += 1
    for (b, c, v) in gr_only: by_book[b][2] += 1
    for r in rahlfs_shift: by_book[r[0]][3] += 1
    return by_book

bs = book_stats()
rep = os.path.join(HERE, "versification_report.md")
with open(rep, "w", encoding="utf-8") as f:
    f.write("# Versification audit (Stage 1)\n\n")
    f.write("Grid: both DBs use the harmonized MT-based grid. 'shifts' = verses whose\n"
            "Rahlfs reference differs from the grid position (order-difference zones).\n\n")
    f.write("| Book | verses both | Hebrew-only | Greek-only | Rahlfs shifts |\n|---|---|---|---|---|\n")
    for b in range(1, 40):
        s = bs[b]
        f.write(f"| {b} | {s[0]} | {s[1]} | {s[2]} | {s[3]} |\n")
    f.write(f"\nTotals: both={len(both)}, hebrew-only={len(he_only)}, greek-only={len(gr_only)}, "
            f"rahlfs-shift={len(rahlfs_shift)}\n")
    f.write("\n## Rahlfs-shift verses (book:ch:v -> rahlfs ref)\n\n")
    agg = defaultdict(list)
    for b, c, v, refs in rahlfs_shift:
        agg[b].append(f"{c}:{v}->{refs}")
    for b in sorted(agg):
        f.write(f"- **Book {b} ({len(agg[b])})**: {', '.join(agg[b])}\n")
    if he_only:
        f.write("\n## Hebrew-only verses (grid positions absent from the LXX, per book)\n")
        hb = defaultdict(list)
        for (b, c, v) in he_only: hb[b].append(f"{c}:{v}")
        for b in sorted(hb):
            f.write(f"- **Book {b} ({len(hb[b])})**: {', '.join(hb[b] if len(hb[b])<=60 else hb[b][:60]+['...'])}\n")
    if gr_only:
        f.write("\n## Greek-only verses (LXX verse positions with no MT-grid verse, per book)\n")
        gb = defaultdict(list)
        for (b, c, v) in gr_only: gb[b].append(f"{c}:{v}")
        for b in sorted(gb):
            f.write(f"- **Book {b} ({len(gb[b])})**: {', '.join(gb[b] if len(gb[b])<=60 else gb[b][:60]+['...'])}\n")

# sqlite
shift_set = {r[:3] for r in rahlfs_shift}
rows = []
for (b, c, v) in sorted(he_v | gr_v):
    rows.append((b, c, v,
                 1 if (b, c, v) in he_v else 0,
                 1 if (b, c, v) in gr_v else 0,
                 ";".join(sorted(gr_rahlfs.get((b, c, v), []))),
                 1 if (b, c, v) in shift_set else (0 if (b, c, v) in gr_v else -1),
                 he_wc.get((b, c, v)), gr_wc.get((b, c, v))))
db_path = os.path.join(HERE, "stage1_verse_pairs.sqlite")
if os.path.exists(db_path):
    os.remove(db_path)
db = sqlite3.connect(db_path)
db.execute("CREATE TABLE verse_pairs (Book INT, Chapter INT, Verse INT, "
           "InHebrew INT, InGreek INT, GreekVerseRahlfs TEXT, ShiftedInRahlfs INT, "
           "HebrewWords INT, GreekWords INT, PRIMARY KEY(Book, Chapter, Verse))")
db.executemany("INSERT OR REPLACE INTO verse_pairs VALUES (?,?,?,?,?,?,?,?,?)", rows)
db.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
db.executemany("INSERT INTO meta VALUES (?,?)", [
    ("both_verses", len(both)), ("hebrew_only", len(he_only)),
    ("greek_only", len(gr_only)), ("rahlfs_shift", len(rahlfs_shift)),
    ("he_word_rows_1_39", sum(he_wc.values())), ("gr_word_rows_1_39_main", sum(gr_wc.values())),
])
db.commit(); db.close()
print(f"both={len(both)} he_only={len(he_only)} gr_only={len(gr_only)} rahlfs_shift={len(rahlfs_shift)}")
print("wrote", out_tsv, rep, "stage1_verse_pairs.sqlite")

#!/usr/bin/env python3
"""Stage 3: emit the four deliverables from stage2_alignments.sqlite.

  hebrew_to_greek_main.tsv / .sqlite    base = Hebrew word order (books 1-39)
  greek_main_to_hebrew.tsv / .sqlite    base = LXX Greek word order (main stream)

Row semantics: one row per (base word, counterpart word) pair; n/m matches
emit repeated base rows; words with no counterpart emit ONE row with the
other-side columns empty (Move='none').
"""
import sqlite3, os
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)

# ALT=1: emit deliverables for the ALTERNATE LXX stream (books 6/7/27 vs
# Hebrew books 6/7/27) from stage2_alignments_alternate.sqlite, writing
# *_alternate.tsv/.sqlite.  Default = main stream, unchanged.
ALT = bool(os.environ.get("ALT"))
SUF = "_alternate" if ALT else ""
HEB_CONDS = "Book IN (6,7,27)" if ALT else "Book<=39"
GR_CONDS = ("Book IN (6,7,27) AND Source='alternate'" if ALT
            else "Book<=39 AND Source='main'")

he = sqlite3.connect(f"file:{os.path.join(BASE, 'morphology.sqlite')}?mode=ro", uri=True)
gr = sqlite3.connect(f"file:{os.path.join(BASE, 'morphologyLXX.sqlite')}?mode=ro", uri=True)
a = sqlite3.connect(os.path.join(HERE, f"stage2_alignments{SUF}.sqlite"))

HREF = {w: (b, c, v) for w, b, c, v in he.execute(f"SELECT WordID, Book, Chapter, Verse FROM morphology WHERE {HEB_CONDS}")}
GREF = {w: (b, c, v) for w, b, c, v in gr.execute(f"SELECT WordID, Book, Chapter, Verse FROM morphology WHERE {GR_CONDS}")}
HW = {w: t for w, t in he.execute(f"SELECT WordID, Word FROM morphology WHERE {HEB_CONDS}")}
GW = {w: t for w, t in gr.execute(f"SELECT WordID, Word FROM morphology WHERE {GR_CONDS}")}

pairs_by_h = defaultdict(list)
pairs_by_g = defaultdict(list)
for hid, gid, mv, sc, cf in a.execute("SELECT HeWordID, GrWordID, MoveType, Score, Conf FROM pairs ORDER BY HeWordID"):
    pairs_by_h[hid].append((gid, mv, sc, cf))
    pairs_by_g[gid].append((hid, mv, sc, cf))
gap_h = {w for (s, w) in a.execute("SELECT Side, WordID FROM gaps WHERE Side='H'")}
gap_g = {w for (s, w) in a.execute("SELECT Side, WordID FROM gaps WHERE Side='G'")}

def emit(base_id, pair_list, gap_set, is_hebrew):
    """yield (12-col) rows for one base word"""
    if is_hebrew:
        b, c, v = HREF[base_id]; wtxt = HW[base_id]
        def ref_of(x): return (x,) + GREF[x] + (GW[x],)
    else:
        b, c, v = GREF[base_id]; wtxt = GW[base_id]
        def ref_of(x): return (x,) + HREF[x] + (HW[x],)
    if pair_list:
        for x, mv, sc, cf in pair_list:
            pid, pb, pc, pv, ptxt = ref_of(x)
            if is_hebrew:
                row = (base_id, b, c, v, wtxt, pid, pb, pc, pv, ptxt)
            else:
                row = (base_id, b, c, v, wtxt, pid, pb, pc, pv, ptxt)
            yield row + (mv, cf)
    elif base_id in gap_set:
        if is_hebrew:
            yield (base_id, b, c, v, wtxt, "", "", "", "", "", "none", "")
        else:
            yield (base_id, b, c, v, wtxt, "", "", "", "", "", "none", "")

HDR_H = ("HebrewWordID\tHebrewBook\tHebrewChapter\tHebrewVerse\tHebrewWord\t"
         "GreekWordID\tGreekBook\tGreekChapter\tGreekVerse\tGreekWord\tMove\tConf")
HDR_G = ("GreekWordID\tGreekBook\tGreekChapter\tGreekVerse\tGreekWord\t"
         "HebrewWordID\tHebrewBook\tHebrewChapter\tHebrewVerse\tHebrewWord\tMove\tConf")

h_ids = sorted(HREF)
g_ids = sorted(GREF)

def build(is_hebrew, header, name, ids):
    tsv = os.path.join(HERE, name + ".tsv")
    sq = os.path.join(HERE, name + ".sqlite")
    cols_h = ("(HebrewWordID INT, HebrewBook INT, HebrewChapter INT, HebrewVerse INT, HebrewWord TEXT, "
              "GreekWordID INT, GreekBook INT, GreekChapter INT, GreekVerse INT, GreekWord TEXT, Move TEXT, Conf INT)")
    n_rows = 0
    with open(tsv, "w", encoding="utf-8") as f:
        f.write(header + "\n")
        if os.path.exists(sq):
            os.remove(sq)
        db = sqlite3.connect(sq)
        db.execute(f"CREATE TABLE mapping {cols_h}")
        for wid in ids:
            pairs = pairs_by_h.get(wid) if is_hebrew else pairs_by_g.get(wid)
            gaps = gap_h if is_hebrew else gap_g
            for row in emit(wid, pairs, gaps, is_hebrew):
                f.write("\t".join(str(x) for x in row) + "\n")
                db.execute("INSERT INTO mapping VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", row)
                n_rows += 1
        base = "hebrew" if is_hebrew else "greek"
        other = "greek" if is_hebrew else "hebrew"
        id_col = f"{base.capitalize()}WordID"
        db.execute(f"CREATE INDEX idx_id ON mapping ({id_col})")
        db.execute(f"CREATE INDEX idx_ref ON mapping ({base.capitalize()}Book, {base.capitalize()}Chapter, {base.capitalize()}Verse)")
        matched = sum(1 for w in ids if (pairs_by_h.get(w) if is_hebrew else pairs_by_g.get(w)))
        unmapped = sum(1 for w in ids if (gap_h if is_hebrew else gap_g).__contains__(w))
        db.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
        db.executemany("INSERT INTO meta VALUES (?,?)", [
            ("base_side", base), ("counterpart_side", other),
            ("words_base", len(ids)), ("words_with_pairs", matched),
            ("words_unmapped", unmapped), ("rows", n_rows),
            ("source", f"stage2_alignments{SUF}.sqlite (EM alignment, see stage2_pass_stats{SUF}.json)"),
        ])
        db.commit(); db.close()
    print(name + ": rows", n_rows, "| base words", len(ids),
          "| with pairs", matched, "| unmapped", unmapped)

build(True, HDR_H, "hebrew_to_greek_alternate" if ALT else "hebrew_to_greek_main", h_ids)
build(False, HDR_G, "greek_alternate_to_hebrew" if ALT else "greek_main_to_hebrew", g_ids)

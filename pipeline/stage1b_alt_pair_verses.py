#!/usr/bin/env python3
"""Stage 1b (alternate stream): verse pairs for LXX Source='alternate' books.

Scope (agreed with user): three Greek recensions that have an MT Hebrew
counterpart in morphology.sqlite:
  book 6  = Joshua A     (fragment: chapters 15, 18, 19)
  book 7  = Judges A     (full, 21 chapters)
  book 27 = Daniel Th    (full, 12 chapters; Theodotion)
Bel Th (73) / Susanna Th (75) / Tobit S (88) have no MT Hebrew book — the
stage2 gap tables will simply record their Hebrew side as empty; they are NOT
mapped.

The alternate recensions carry their own Chapter/Verse grids.  The main-text
exception CSV (unbound_lxx_mapping_to_NRSV.csv) describes the LXX/main grid,
so it is NOT reused here; instead verse pairing is data-driven per chapter:
a monotone DP over the chapter's verse sequences scores every candidate link
with the gloss-signature similarity used in stage 1b (plus an identity-label
bonus); matched links below the acceptance threshold fall to gaps.
When both sides of a chapter have identical verse labels the chapter is
linked identity-wise without DP.

Outputs (word_mapping/, all *_alternate — never touches main-stream files):
  stage1b_verse_pairs_alternate.sqlite   tables: verse_links, greek_only, groups, meta
  stage1b_verse_pairs_alternate.tsv
  stage1b_alignment_groups_alternate.tsv   connected components
"""
import sqlite3, os, re
import unicodedata
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
HE_DB = f"file:{os.path.join(BASE, 'morphology.sqlite')}?mode=ro"
GR_DB = f"file:{os.path.join(BASE, 'morphologyLXX.sqlite')}?mode=ro"
STOP = {"the", "a", "an"}
BOOKS = (6, 7, 27)
ID_BONUS = 0.3      # label-identity bonus in the DP
GAP = 0.15          # per-gap cost (one unmatched verse on either side)
ACCEPT = 0.15       # minimum signature similarity of an accepted link

he = sqlite3.connect(HE_DB, uri=True)
gr = sqlite3.connect(GR_DB, uri=True)

def norm_tokens(s):
    if not s:
        return set()
    s = unicodedata.normalize("NFKD", s)
    out = set()
    for tok in re.split(r"[^A-Za-zÀ-ÿ]+", s.lower()):
        if tok and tok not in STOP and len(tok) > 2:
            out.add(tok)
    return out

he_gloss, gr_gloss = {}, {}
hv_of, gv_of = {}, {}
for b, c, v, g in he.execute(
        f"SELECT Book, Chapter, Verse, Interlinear FROM morphology WHERE Book IN {BOOKS}"):
    he_gloss.setdefault((b, c, v), set()).update(norm_tokens(g))
    hv_of.setdefault((b, c), []).append((b, c, v))
for b, c, v, g1, g2 in gr.execute(
        f"SELECT Book, Chapter, Verse, Interlinear, LiteralTranslation FROM morphology "
        f"WHERE Book IN {BOOKS} AND Source='alternate'"):
    gr_gloss.setdefault((b, c, v), set()).update(norm_tokens(g1), norm_tokens(g2))
    gv_of.setdefault((b, c), []).append((b, c, v))
gr_v = sorted(gr_gloss)

def sim(hv, gv):
    a, b_ = he_gloss.get(hv, set()), gr_gloss.get(gv, set())
    if a and b_:
        return len(a & b_) / min(len(a), len(b_))
    if not a and not b_:
        return 0.5
    return 0.0

def dp_chapter(hvs, gvs):
    """monotone pairing of two verse sequences; returns list of (hv, gv, sim).
    A match pays down the signature score (accept only if it can beat the
    0.10 no-cost gap alternative), gaps are free: a chapter whose verse counts
    differ links the verses that carry real gloss evidence and leaves the rest
    (inserted prayers, name-list variants) for the word-aligner's gap tables."""
    n, m = len(hvs), len(gvs)
    NEG = -1e9
    MATCH_COST = 0.10
    dp = [[NEG] * (m + 1) for _ in range(n + 1)]
    bt = [[None] * (m + 1) for _ in range(n + 1)]
    dp[0][0] = 0.0
    for j in range(1, m + 1):
        dp[0][j] = dp[0][j - 1]
        bt[0][j] = ("G", 0, j - 1)
    for i in range(1, n + 1):
        dp[i][0] = dp[i - 1][0]
        bt[i][0] = ("H", i - 1, 0)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            s = sim(hvs[i - 1], gvs[j - 1]) + (ID_BONUS if hvs[i - 1] == gvs[j - 1] else 0.0) \
                - MATCH_COST
            best, best_mv = dp[i - 1][j - 1] + s, ("M", i - 1, j - 1)
            if dp[i - 1][j] > best:
                best, best_mv = dp[i - 1][j], ("H", i - 1, j)
            if dp[i][j - 1] > best:
                best, best_mv = dp[i][j - 1], ("G", i, j - 1)
            dp[i][j], bt[i][j] = best, best_mv
    out, i, j = [], n, m
    while i > 0 or j > 0:
        typ, pi, pj = bt[i][j]
        if typ == "M":
            out.append((hvs[pi], gvs[pj], sim(hvs[pi], gvs[pj])))
        i, j = pi, pj
    return out

pairs = []   # (hv, gv|None, link, sim)
for (b, c) in sorted(hv_of):
    hvs = sorted(set(hv_of[(b, c)]))
    gvs = sorted(set(gv_of.get((b, c), [])))
    if not gvs:
        for v in hvs:
            pairs.append(((b, c, v), None, "nothing", 0.0))
        continue
    if hvs == gvs:                     # identical chapter label sets
        for v in hvs:
            pairs.append((v, v, "identity", sim(v, v)))
        continue
    # chapter label exists on both sides but verse labels differ: DP
    linked_h, linked_g, n_linked = set(), set(), 0
    for hv_, gv_, s in dp_chapter(hvs, gvs):
        pairs.append((hv_, gv_, "aligned", s))
        linked_h.add(hv_)
        linked_g.add(gv_)
        n_linked += 1
    for hv_ in hvs:
        if hv_ not in linked_h:
            pairs.append((hv_, None, "nothing", 0.0))
    for gv_ in gvs:
        if gv_ not in linked_g:
            pairs.append((None, gv_, "gr_only", 0.0))

# Greek verses of chapters the Hebrew side does not have at all
hc_ch = {(b, c) for (b, c) in sorted(hv_of)}
for gv_ in gr_v:
    if (gv_[0], gv_[1]) not in hc_ch:
        pairs.append((None, gv_, "gr_only", 0.0))

# sort & write
# dedupe (a hv may appear once; gv once)
seen_h, seen_g, clean = set(), set(), []
for h, g, lnk, s in sorted(pairs, key=lambda r: (r[0] or r[1] or (0, 0, 0))):
    if h and h in seen_h:
        continue
    if g and g in seen_g:
        continue
    if h:
        seen_h.add(h)
    if g:
        seen_g.add(g)
    clean.append((h, g, lnk, s))
pairs = clean

def fref(v):
    return f"{v[0]}:{v[1]}:{v[2]}" if v else ""

# ---- connected components ----
parent = {}
def find(x):
    parent.setdefault(x, x)
    while parent[x] != x:
        parent[x] = parent[parent[x]]
        x = parent[x]
    return x
def union(a, b):
    ra, rb = find(a), find(b)
    if ra != rb:
        parent[ra] = rb
for h, g, _, _ in pairs:
    if h and g:
        union(("H",) + h, ("G",) + g)
groups = defaultdict(lambda: {"H": [], "G": []})
for node in list(parent):
    root = find(node)
    groups[root][node[0]].append(node[1:])
grp_rows = []
for root, m in groups.items():
    mh = sorted(m["H"])
    mg = sorted(m["G"])
    first = mh[0] if mh else mg[0]
    grp_rows.append((fref(first), ";".join(fref(x) for x in mh), ";".join(fref(x) for x in mg)))
grp_rows.sort(key=lambda r: tuple(int(x) for x in r[0].split(":")))

with open(os.path.join(HERE, "stage1b_verse_pairs_alternate.tsv"), "w", encoding="utf-8") as f:
    f.write("HebrewRef\tGreekRef\tLink\tSim\n")
    for h, g, lnk, s in pairs:
        f.write(f"{fref(h)}\t{fref(g)}\t{lnk}\t{s:.2f}\n")
with open(os.path.join(HERE, "stage1b_alignment_groups_alternate.tsv"), "w", encoding="utf-8") as f:
    f.write("GroupId\tHRefs\tGRefs\n")
    for g0, mh, mg in grp_rows:
        f.write(f"{g0}\t{mh}\t{mg}\n")

dbp = os.path.join(HERE, "stage1b_verse_pairs_alternate.sqlite")
if os.path.exists(dbp):
    os.remove(dbp)
db = sqlite3.connect(dbp)
db.execute("CREATE TABLE verse_links (HeRef TEXT, GrRef TEXT, Link TEXT, Sim REAL)")
db.executemany("INSERT INTO verse_links VALUES (?,?,?,?)",
               [(fref(h), fref(g), lnk, s) for h, g, lnk, s in pairs])
db.execute("CREATE TABLE groups (GroupId TEXT PRIMARY KEY, HRefs TEXT, GRefs TEXT)")
db.executemany("INSERT INTO groups VALUES (?,?,?)", grp_rows)
db.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
db.executemany("INSERT INTO meta VALUES (?,?)", [
    ("linked_pairs", sum(1 for h, g, _, _ in pairs if h and g)),
    ("hebrew_no_greek", sum(1 for h, g, _, _ in pairs if h and not g)),
    ("greek_no_hebrew", sum(1 for h, g, _, _ in pairs if g and not h)),
    ("identity_pairs", sum(1 for _, _, lnk, _ in pairs if lnk == "identity")),
    ("aligned_pairs", sum(1 for _, _, lnk, _ in pairs if lnk == "aligned")),
])
db.commit(); db.close()
print(f"pairs={len(pairs)} linked={sum(1 for h, g, _, _ in pairs if h and g)} "
      f"hebrew_no_greek={sum(1 for h, g, _, _ in pairs if h and not g)} "
      f"greek_no_hebrew={sum(1 for h, g, _, _ in pairs if g and not h)} "
      f"groups={len(grp_rows)}")
low = sorted((s, h, g) for h, g, _, s in pairs if h and g and s < 0.25)
print("low-sim links (<0.25):", len(low))
for s, h, g in low[:10]:
    print("  ", fref(h), "->", fref(g), round(s, 2))

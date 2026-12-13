#!/usr/bin/env python3
"""Stage 1b: build authoritative verse pairs (Books 1-39).

Sources:
  - morphology.sqlite (Hebrew, MT-style grid), books 1-39
  - morphologyLXX.sqlite (Greek, Rahlfs/LXX grid), books 1-39, Source='main'
  - 08_versification/resources_on_mapping/unbound_lxx_mapping_to_NRSV.csv:
    exception links  (nrsva_book, nrsva_ch, nrsva_v) <-> (orig_book, orig_ch, orig_v)
    nrsva_* = Hebrew/MT side, orig_* = LXX/Rahlfs side. is_null=1 = MT verse has
    no LXX counterpart. Rows absent -> identity (same grid label).

Outputs (word_mapping/):
  stage1b_verse_pairs.sqlite  tables: verse_links, meta
  stage1b_verse_pairs.tsv     Book,Chapter,Verse,H->LXX links, flags, signature sim
  stage1b_alignment_groups.tsv  connected components (word-alignment groups)
"""
import sqlite3, os, re, csv
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)                   # 21_new_lxx_updates
REPO = os.path.dirname(BASE)                   # LXX-Rahlfs-1935
HE_DB = f"file:{os.path.join(BASE, 'morphology.sqlite')}?mode=ro"
GR_DB = f"file:{os.path.join(BASE, 'morphologyLXX.sqlite')}?mode=ro"
UNBOUND = os.path.join(REPO, "08_versification", "resources_on_mapping", "unbound_lxx_mapping_to_NRSV.csv")

BOOK_RE = re.compile(r"^(\d\d)O$")
STOP = {"the", "a", "an"}

def he_conn():
    return sqlite3.connect(HE_DB, uri=True)

def gr_conn():
    return sqlite3.connect(GR_DB, uri=True)

he = he_conn()
gr = gr_conn()

he_v = sorted(he.execute("SELECT DISTINCT Book, Chapter, Verse FROM morphology WHERE Book<=39"))
gr_v = sorted(gr.execute("SELECT DISTINCT Book, Chapter, Verse FROM morphology WHERE Book<=39 AND Source='main'"))
he_v = [(b, c, v) for b, c, v in he_v]
gr_v = [(b, c, v) for b, c, v in gr_v]
gr_vset = set(gr_v)

# ---- parse exception links ----
links = defaultdict(set)   # he (b,c,v) -> set of gr (b,c,v)
gr_links = defaultdict(set)
nulls = set()              # he verses explicitly without LXX counterpart
for row in csv.reader(open(UNBOUND, encoding="utf-8"), delimiter="\t"):
    if not row or row[0].startswith("#"):
        continue
    nb, nc, nv, ob, oc, ov, sub, isn = row[:8]
    if not BOOK_RE.match(nb or "") or not BOOK_RE.match(ob or ""):
        continue
    hb = int(nb[:2]); gb = int(ob[:2])
    if hb > 39 or gb > 39:
        continue
    try:
        hc, hv, gc, gv = int(nc), int(nv), int(oc), int(ov)
    except (ValueError, TypeError):
        continue
    if gv <= 0:
        nulls.add((hb, hc, hv))
        continue
    # Rahlfs has Ezra-Nehemiah as one book (2 Esdras): the morphologyLXX grid
    # splits it as book 15 = Esdras B ch.1-10, book 16 = ch.11-23 renumbered 1-13
    if gb == 15 and gc >= 11:
        gb, gc = 16, gc - 10
    links[(hb, hc, hv)].add((gb, gc, gv))
    gr_links[(gb, gc, gv)].add((hb, hc, hv))

# ---- signature similarity for verification ----
import unicodedata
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
for b, c, v, g in he.execute("SELECT Book, Chapter, Verse, Interlinear FROM morphology WHERE Book<=39"):
    he_gloss.setdefault((b, c, v), set()).update(norm_tokens(g))
for b, c, v, g1, g2 in gr.execute(
        "SELECT Book, Chapter, Verse, Interlinear, LiteralTranslation FROM morphology WHERE Book<=39 AND Source='main'"):
    gr_gloss.setdefault((b, c, v), set()).update(norm_tokens(g1), norm_tokens(g2))

def sim(pairs):
    s = 0.0
    for hv, gv in pairs:
        a, b_ = he_gloss.get(hv, set()), gr_gloss.get(gv, set())
        if a and b_:
            s += len(a & b_) / min(len(a), len(b_))
        elif not a and not b_:
            s += 0.5
        # empty-vs-nonempty: 0 (both word sets empty is rare)
    return s / len(pairs) if pairs else -1

# ---- verse pairing per Hebrew verse ----
pairs = []           # (he_v, gr_v, source, sim)
for hv in he_v:
    targets = set(links.get(hv, []))
    if targets:
        tgts = sorted(g for g in targets if g in gr_vset)
        src = "exception" if targets != {hv} else "identity"
        if not tgts:
            pairs.append((hv, None, "nothing", 0.0))
        elif len(tgts) == 1 and targets == {hv}:
            pairs.append((hv, tgts[0], "identity", sim([(hv, tgts[0])])))
        else:
            for g in tgts:
                pairs.append((hv, g, "exception", sim([(hv, g)])))
    elif hv in gr_vset:
        pairs.append((hv, hv, "identity", sim([(hv, hv)])))
    else:
        pairs.append((hv, None, "nothing", 0.0))

# ---- Greek verses with no Hebrew link (LXX-only) ----
gr_paired = {g for _, g, _, _ in pairs if g}
gr_only = [g for g in gr_v if g not in gr_paired]

# ---- connected components (word-alignment groups) ----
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
for hv, gv, _, _ in pairs:
    if gv:
        union(("H",) + hv, ("G",) + gv)
groups = defaultdict(lambda: {"H": [], "G": []})
node2group = {}
for node in list(parent):
    root = find(node)
    groups[root][node[0]].append(node[1:])
    node2group[node] = root

def fref(v):
    return f"{v[0]}:{v[1]}:{v[2]}" if v else ""

out_tsv = os.path.join(HERE, "stage1b_verse_pairs.tsv")
n_multi = n_nothing = n_identity = n_exception = n_gronly = 0
with open(out_tsv, "w", encoding="utf-8") as f:
    f.write("HebrewRef\tGreekRef\tLink\tSim\n")
    for hv, gv, src, s in sorted(pairs):
        if gv is None:
            n_nothing += 1
            f.write(f"{fref(hv)}\t\t{src}\t{s:.2f}\n")
        else:
            f.write(f"{fref(hv)}\t{fref(gv)}\t{src}\t{s:.2f}\n")
    for gv in gr_only:
        n_gronly += 1
        f.write(f"\t{fref(gv)}\tgr_only\t0.00\n")

grp_rows = []
for root, m in groups.items():
    mh = sorted(m["H"], key=lambda x: x[:3])
    mg = sorted(m["G"], key=lambda x: x[:3])
    first = mh[0] if mh else mg[0]
    grp_rows.append((fref(first), ";".join(fref(x) for x in mh), ";".join(fref(x) for x in mg)))
grp_rows.sort(key=lambda r: (int(r[0].split(":")[0]), int(r[0].split(":")[1]), int(r[0].split(":")[2])))

grp_tsv = os.path.join(HERE, "stage1b_alignment_groups.tsv")
with open(grp_tsv, "w", encoding="utf-8") as f:
    f.write("GroupId\tHRefs\tGRefs\n")
    for g, mh, mg in grp_rows:
        f.write(f"{g}\t{mh}\t{mg}\n")

# ---- sqlite ----
dbp = os.path.join(HERE, "stage1b_verse_pairs.sqlite")
if os.path.exists(dbp):
    os.remove(dbp)
db = sqlite3.connect(dbp)
db.execute("CREATE TABLE verse_links (HeRef TEXT, GrRef TEXT, Link TEXT, Sim REAL)")
db.executemany("INSERT INTO verse_links VALUES (?,?,?,?)",
               [(fref(hv), fref(gv) if gv else "", src, s) for hv, gv, src, s in pairs])
db.execute("CREATE TABLE greek_only (GrRef TEXT PRIMARY KEY)")
db.executemany("INSERT INTO greek_only VALUES (?)", [(fref(g),) for g in gr_only])
db.execute("CREATE TABLE groups (GroupId TEXT PRIMARY KEY, HRefs TEXT, GRefs TEXT)")
db.executemany("INSERT INTO groups VALUES (?,?,?)", grp_rows)
db.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
db.executemany("INSERT INTO meta VALUES (?,?)", [
    ("linked_pairs", sum(1 for _, g, _, _ in pairs if g)),
    ("multi_links", sum(1 for _, g, s, _ in pairs if g and s == "multi")),
    ("hebrew_no_greek", n_nothing), ("greek_no_hebrew", n_gronly),
    ("identity_pairs", sum(1 for _, g, s, _ in pairs if g and s == "identity")),
    ("exception_pairs", sum(1 for _, g, s, _ in pairs if g and s == "exception")),
])
db.commit(); db.close()
print(f"pairs={len(pairs)} greek-only={n_gronly} hebrew-without-greek={n_nothing}")
low = sorted({(s, hv) for hv, gv, _, s in pairs if gv and s < 0.25})
print("low-sim links (<0.25):", len(low))
for s, hv in low[:15]:
    print("  ", fref(hv), s)

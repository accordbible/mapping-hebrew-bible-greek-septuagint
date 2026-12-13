#!/usr/bin/env python3
"""Stage 2: word-level alignment Hebrew <-> Greek, per alignment group.

Model: DP over each group (usually one verse pair) with moves
  M   he[i-1] <-> gr[j-1]
  JG  he[i-1] <-> gr[j-k..j-1] (k=2,3)   1 Hebrew -> k Greek
  JH  he[i-k..i-1] <-> gr[j-1] (k=2,3)   k Hebrew -> 1 Greek
  DH  he[i-1] unmapped
  DG  gr[j-1] unmapped

Scoring: EM passes (default 3; final pass writes outputs).
  pass 1: no lexicon -> morph-compat + gloss overlap only
  after each pass: co-occurrence counts of matched (H-Strong, G-Strong) pairs
  become lexicon weights used by the next pass.

Outputs (word_mapping/):
  stage2_alignments.sqlite   pairs / gaps / meta tables (final pass)
  stage2_strong_pairs.tsv    H-Strong <-> G-Strong correspondence model
  stage2_pass_stats.json
"""
import sqlite3, os, re, json, time, sys, difflib, unicodedata
from collections import defaultdict, Counter, deque

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)
HE_DB = f"file:{os.path.join(BASE, 'morphology.sqlite')}?mode=ro"
GR_DB = f"file:{os.path.join(BASE, 'morphologyLXX.sqlite')}?mode=ro"
PASSES = int(os.environ.get("ALIGN_PASSES", "3"))
LIMIT = int(os.environ.get("ALIGN_LIMIT", "0"))  # smoke-test group cap
# ALT=1: run the ALTERNATE LXX stream (books 6=Joshua A, 7=Judges A, 27=Daniel
# Th) against Hebrew books 6/7/27, producing *_alternate files (fresh EM).
# Default (unset) = main stream, behaviour and filenames unchanged.
ALT = bool(os.environ.get("ALT"))
SUF = "_alternate" if ALT else ""
HEB_CONDS = "Book IN (6,7,27)" if ALT else "Book<=39"
GR_CONDS = ("Book IN (6,7,27) AND Source='alternate'" if ALT
            else "Book<=39 AND Source='main'")
GROUPS_DB = ("stage1b_verse_pairs_alternate.sqlite" if ALT
             else "stage1b_verse_pairs.sqlite")
NEG = -1e9
MATCH_PENALTY_FLOOR = -1.8   # scores below this become a soft deletion
GAP = 0.6
JOIN_PENALTY = 0.35

# ---------------- morphology compatibility ----------------
def he_cat(code):
    if code.startswith("art"): return "DET"
    if code.startswith("prep"): return "PREP_PRON" if ".prs" in code else "PREP"
    if code.startswith("conj"): return "CONJ"
    if code.startswith("nmpr"): return "NAME"
    if code.startswith("subs"): return "NOUN_PRON" if ".prs" in code else "NOUN"
    if code.startswith("verb"): return "VERB"
    if code.startswith("adjv"): return "ADJ"
    if code.startswith("advb"): return "ADV"
    if code.startswith("nega"): return "NEG"
    if code.startswith(("prps", "prde", "prin")): return "PRON"
    return "PART"

def gr_cat(code):
    return {"C": "CONJ", "P": "PREP", "N": "NOUN", "A": "ADJ", "V": "VERB",
            "D": "ADV", "M": "NUM", "RA": "DET", "RD": "PRON", "RP": "PRON",
            "RR": "PRON", "X": "PART", "I": "PART"}.get(code.split(".")[0], "PART")

_GRAM = {
    "NAME": {"NAME": 1.0, "NOUN": 0.5, "ADJ": 0.3, "PRON": 0.2, "DET": 0.2},
    "NOUN": {"NOUN": 1.0, "NAME": 0.5, "ADJ": 0.35, "PRON": 0.3, "DET": 0.15,
             "NUM": 0.3, "ADV": 0.2, "PREP": 0.1},
    "DET":  {"DET": 1.0, "PRON": 0.4, "NOUN": 0.1, "ADJ": 0.2},
    "NUM":  {"NUM": 1.0, "ADJ": 0.3, "NOUN": 0.3},
    "PRON": {"PRON": 1.0, "DET": 0.5, "NOUN": 0.2, "ADJ": 0.2},
    "VERB": {"VERB": 1.0, "NOUN": 0.1},
    "ADJ":  {"ADJ": 1.0, "NOUN": 0.3, "PRON": 0.2, "ADV": 0.3, "VERB": 0.2, "NUM": 0.3},
    "ADV":  {"ADV": 1.0, "ADJ": 0.3, "CONJ": 0.3, "PREP": 0.3, "PART": 0.2},
    "PREP": {"PREP": 1.0, "ADV": 0.2, "CONJ": 0.1},
    "CONJ": {"CONJ": 1.0, "PART": 0.6, "ADV": 0.4, "NEG": 0.4, "PREP": 0.2},
    "NEG":  {"NEG": 1.0, "CONJ": 0.3, "ADV": 0.2},
    "PART": {"PART": 1.0, "CONJ": 0.6, "ADV": 0.3, "PREP": 0.2, "NEG": 0.2},
}

def compat(hc, gc):
    if hc.endswith("_PRON"):
        hc, extra = hc[:-5], ("PRON", 0.1)
    else:
        extra = None
    base = 1.0 if hc == gc else _GRAM.get(hc, {}).get(gc, 0.15)
    if extra and (gc == extra[0] or hc == gc):
        base = min(1.0, base + extra[1])
    return base

# ---------------- gloss tokens ----------------
TOK = re.compile(r"[A-Za-z][A-Za-z'-]*")
STOP = {"the", "a", "an", "and", "to", "of", "in", "he", "she", "it", "they",
        "his", "her", "their", "my", "your", "our", "them", "him", "me", "you",
        "us", "we", "this", "that", "these", "those", "which", "who", "is",
        "are", "was", "were", "be", "been", "being", "am", "as", "for", "on",
        "at", "by", "with", "from", "into", "up", "not", "no", "yes", "so",
        "also", "or", "but", "if", "then", "than", "when", "while", "very",
        "object", "marker"}

def tokens(s):
    return frozenset(t.lower() for t in TOK.findall(s or "")
                     if len(t) > 2 and t.lower() not in STOP)

def jac(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / min(len(a), len(b))

# ---------------- data ----------------
print("loading data ...", file=sys.stderr)
he = sqlite3.connect(HE_DB, uri=True)
gr = sqlite3.connect(GR_DB, uri=True)

class W: __slots__ = ("wid", "word", "hs", "gs", "cat", "toks", "cl", "tr")

H, G, hverse, gverse = {}, {}, defaultdict(list), defaultdict(list)
for wid, cl, b, c, v, w, ent, mc, gl, tr in he.execute(
        f"SELECT WordID, ClauseID, Book, Chapter, Verse, Word, LexicalEntry, MorphologyCode, "
        f"Interlinear, Transliteration FROM morphology WHERE {HEB_CONDS} ORDER BY WordID"):
    x = W(); x.wid, x.cl, x.word, x.cat, x.toks, x.tr = wid, cl, w, he_cat(mc), tokens(gl), (tr or "").strip()
    m = re.search(r"H\d+", ent or "")
    x.hs = m.group(0) if m else ""
    H[wid] = x; hverse[(b, c, v)].append(wid)
for wid, cl, b, c, v, w, ent, mc, g1, g2, tr in gr.execute(
        f"SELECT WordID, ClauseID, Book, Chapter, Verse, Word, LexicalEntry, MorphologyCode, "
        f"Interlinear, LiteralTranslation, Transliteration FROM morphology WHERE {GR_CONDS} ORDER BY WordID"):
    x = W(); x.wid, x.cl, x.word, x.cat, x.toks, x.tr = wid, cl, w, gr_cat(mc), tokens(g1) | tokens(g2), (tr or "").strip()
    m = re.search(r"G\d+", ent or "")
    x.gs = m.group(0) if m else ""
    G[wid] = x; gverse[(b, c, v)].append(wid)

# Greek proper-name surface cue: Greek morphology has no NAME category (names are
# coded N.*), but names keep their initial capital mid-verse (27,338/27,381
# mid-verse capitals in books 1-39 are N; the rest are ethnic adjectives such as
# Εβραῖος).  Verse-initial words are capitalized regardless, so they are excluded.
gname_like = set()
first_of_verse = {}
for r, wids in gverse.items():
    if wids:
        first_of_verse[wids[0]] = r
for wid, w in G.items():
    if wid not in first_of_verse and w.word.strip()[:1].isupper():
        gname_like.add(wid)

# ---------------- transliteration similarity ----------------
def tr_skel(s):
    """ascii a-z skeleton of a transliteration (NFD folds macrons/breathings)"""
    return re.sub(r"[^a-z]", "", unicodedata.normalize("NFD", s or "").lower())

_TRC = {}
def tr_ratio(a, b):
    r = _TRC.get((a, b))
    if r is None:
        x, y = tr_skel(a), tr_skel(b)
        r = difflib.SequenceMatcher(None, x, y).ratio() if x and y else 0.0
        _TRC[(a, b)] = r
    return r

def name_bonus(hw, gw):
    """similarity cue for a Hebrew proper name vs a Greek noun that may render it
    (e.g. 'yirmeyahu'/'ieremias' 0.47, 'mikael'/'michael' 0.77, 'iyyob'/'iob' 0.75,
    while non-name pairs stay <= 0.31: 'debar'/'ieremias').  Measured gap: bonus
    only above 0.45."""
    if not hw.tr or not gw.tr:
        return 0.0
    r = tr_ratio(hw.tr, gw.tr)
    return 1.2 * r if r >= 0.45 else 0.0

groups = sqlite3.connect(os.path.join(HERE, GROUPS_DB))
grp_rows = list(groups.execute("SELECT GroupId, HRefs, GRefs FROM groups groups"))
H2G = {}
from collections import defaultdict as _dd
H2G = _dd(set)
for hr, gr in groups.execute("SELECT HeRef, GrRef FROM verse_links WHERE GrRef != '' AND HeRef != ''"):
    H2G[tuple(map(int, hr.split(":")))].add(tuple(map(int, gr.split(":"))))
groups.close()
if LIMIT:
    grp_rows = grp_rows[:LIMIT]

def parse_refs(s):
    return [tuple(map(int, r.split(":"))) for r in s.split(";") if r] if s else []

# ---------------- clause-level alignment (plan v2 §9.3) ----------------
def clause_spans(ws):
    """Split a word list into clause runs via the ClauseID column."""
    spans, cur = [], []
    for w in ws:
        if cur and w.cl != cur[0].cl:
            spans.append(cur)
            cur = []
        cur.append(w)
    if cur:
        spans.append(cur)
    return spans

def cl_toks(span):
    t = set()
    for w in span:
        t |= w.toks
    return t

def align_verse(Hv, Gv, lexicon):
    """Clause-informed verse alignment (plan v2 §9.3): the FULL-VERSE monotone
    DP still runs (coverage never regresses), but words of a Hebrew clause get
    a scoring bonus/bias when paired inside the Greek clause whose gloss tokens
    best match the Hebrew clause — steering chain shifts without partitioning
    (the partitioning variant lost 42k matches, so it was rejected).
    """
    hspans = clause_spans(Hv)
    gspans = clause_spans(Gv)
    if len(hspans) < 2 or len(gspans) < 2:
        return align(Hv, Gv, lexicon)
    hts = [cl_toks(s) for s in hspans]
    gts = [cl_toks(s) for s in gspans]
    n, m = len(hspans), len(gspans)
    # best Greek clause for each Hebrew clause
    assign = [-1] * n
    for hi in range(n):
        best_gj, best_s = -1, 0.0
        for gj in range(m):
            s = jac(hts[hi], gts[gj])
            if s > 0:
                lexn = 0
                for a in hspans[hi]:
                    for b in gspans[gj]:
                        if a.hs and b.gs and lexicon.get((a.hs, b.gs), 0) > 0:
                            lexn += 1
                s += 0.3 * min(lexn, 6)
            if s > best_s:
                best_s, best_gj = s, gj
        if best_s >= 0.25:
            assign[hi] = best_gj
    hcl_of = [None] * len(Hv)   # word index -> hebrew clause no
    gcl_of = [None] * len(Gv)
    pos_h = {w.wid: k for k, w in enumerate(Hv)}
    for hi, span in enumerate(hspans):
        for w in span:
            hcl_of[pos_h[w.wid]] = hi
    pos_g = {w.wid: k for k, w in enumerate(Gv)}
    for gj, span in enumerate(gspans):
        for w in span:
            gcl_of[pos_g[w.wid]] = gj
    cbonus = [[0.0] * len(Gv) for _ in range(len(Hv))]
    for i, hi in enumerate(hcl_of):
        if hi is None or assign[hi] < 0:
            continue
        for j, gj in enumerate(gcl_of):
            if gj is None:
                continue
            cbonus[i][j] = 0.45 if gj == assign[hi] else -0.18
    return align(Hv, Gv, lexicon, cbonus)

# ---------------- alignment core ----------------
def align(Hseq, Gseq, lexicon, cbonus=None):
    n, m = len(Hseq), len(Gseq)
    dp = [[NEG] * (m + 1) for _ in range(n + 1)]
    bt = [[None] * (m + 1) for _ in range(n + 1)]
    dp[0][0] = 0.0
    for j in range(1, m + 1):
        dp[0][j] = dp[0][j - 1] - GAP
        bt[0][j] = ("DG", 0, j - 1, 0)
    for i in range(1, n + 1):
        dp[i][0] = dp[i - 1][0] - GAP
        bt[i][0] = ("DH", i - 1, 0, 0)
    hc = [h.cat for h in Hseq]; ht = [h.toks for h in Hseq]; hs = [h.hs for h in Hseq]
    gc = [g.cat for g in Gseq]; gt = [g.toks for g in Gseq]; gs = [g.gs for g in Gseq]
    # name_guard: this verse contains a Hebrew proper name whose transliteration
    # resembles a mid-verse Greek capital — Greek capitals here are name slots and
    # must not be swallowed by common Hebrew nouns with equal morphology
    # (Jer 49:34 דְּבַר/הַנָּבִיא would otherwise outscore יִרְמְיָהוּ for Ιερεμιας).
    name_guard = any(h.cat == "NAME" and h.tr and
                     any(g.tr and g.cat in ("NOUN", "ADJ") and tr_ratio(h.tr, g.tr) >= 0.45
                         for g in Gseq if g.wid in gname_like)
                     for h in Hseq if h.cat == "NAME")

    CONTENT = ("NOUN", "VERB", "NAME", "ADJ", "NUM")
    FUNC = ("DET", "CONJ", "PART", "NEG", "PREP")
    gcap = [g.wid in gname_like and g.cat == "NOUN" for g in Gseq]
    def slot_pen(i, j, lxv):
        """hard impossibility penalties — shared by the M move and the join
        moves (the joins must apply them too, or garbage merges survive the DP:
        Jer 29:11 נְאֻם יְהוָ֑ה→ὑμᾶς survived as a JH2).  Deleting both mismatched
        words costs 2 * GAP = 1.2, so an impossible pair must score below that,
        including inside joins."""
        if lxv is not None:
            return 0.0
        h, g = hc[i], gc[j]
        if h == "NAME":
            if g in ("NOUN", "ADJ", "NUM"):
                if g == "NOUN" and gcap[j] and name_bonus(Hseq[i], Gseq[j]) == 0.0:
                    # a mid-verse Greek capital that transliteration cannot
                    # justify for this Hebrew name (Jer 49:34 יהוה↛Ιερεμιας):
                    # both sides go to orphans, where the tr repair re-pairs
                    return -2.4
                if name_bonus(Hseq[i], Gseq[j]) == 0.0 and jac(ht[i], gt[j]) == 0.0:
                    # a proper name over a common noun with ZERO evidence —
                    # no transliteration, no gloss overlap — is noise that
                    # steals the neighbour's slot (Job 1:1 עוּץ↛ὄνομα; the
                    # 'name' slot belongs to שְׁמוֹ across the locked pair).
                    # Gloss-backed renderings like יהוה↔κυρίου stay untouched.
                    # NOUN↔NOUN compat is 2.0, and a match must lose to deleting
                    # both words (2 * GAP = 1.2), hence the size of this penalty.
                    return -3.4
                return 0.0
            return -1.8   # a name is not an article/pronoun/verb (Job 1:1 אִיּוֹב↛ᾧ; Neh 2:1 אַרְתַּחְשַׁסְתְּא↛ἦν)
        if g == "PRON" and h not in ("PRON", "DET") and not h.endswith("_PRON"):
            return -1.9   # bare word over a pronoun (Jer 29:11 נְאֻם↛ὑμᾶς)
        if g == "NOUN" and gcap[j] and h not in ("NAME", "DET") and \
                (compat(h, "NOUN") < 0.4 or name_guard):
            return -4.0   # impossible pair -> both sides drop (Jer 49:34 דְּבַר↛Ιερεμιας)
        if g in FUNC and h in CONTENT:
            return -1.6   # a content word does not vanish into an article of the LXX
        if g in ("CONJ", "PART", "NEG") and h in ("PRON", "PREP", "PREP_PRON"):
            return -1.8   # pronoun/preposition over connective (Dan 3:28 לֶהֶן↛ἀλλά)
        return 0.0

    # pre-DP transliteration lock: a Hebrew proper name and a mid-verse Greek
    # capital with close transliterations are a certain pair (יִרְמְיָהוּ/Ιερεμιας,
    # אִיּוֹב/Ιωב, מִיכָאֵל/Μιχαηλ).  Forcing them inside the DP keeps the monotone
    # walk from derailing the words around them (Job 1:1 שְׁמוֹ/ὄνομα across the
    # LXX 'whose name was Job' reorder).
    lock_of_h, lock_of_g = {}, {}
    for i, hw in enumerate(Hseq):
        if hw.cat != "NAME" or not hw.tr:
            continue
        best_j, bs = None, 0.0
        for j, gw in enumerate(Gseq):
            if gw.wid not in gname_like or gw.cat != "NOUN" or not gw.tr:
                continue
            r = tr_ratio(hw.tr, gw.tr)
            if r >= 0.45 and r > bs:
                bs, best_j = r, j
        if best_j is not None:
            lock_of_h[i] = best_j
    for i, j in sorted(lock_of_h.items(),
                       key=lambda kv: -tr_ratio(Hseq[kv[0]].tr, Gseq[kv[1]].tr)):
        if j in lock_of_g:
            del lock_of_h[i]
        else:
            lock_of_g[j] = i

    def one_score(i, j):  # hebrew i, greek j (0-based)
        if i in lock_of_h:
            return 6.0 if lock_of_h[i] == j else -6.0
        if j in lock_of_g:
            return -6.0
        lx = lexicon.get((hs[i], gs[j]))
        s = 3.0 * (lx if lx is not None else 0.0) + 2.0 * compat(hc[i], gc[j]) + 2.0 * jac(ht[i], gt[j])
        if hs[i] and gs[j] and lx is not None:
            s += 0.8
        s += slot_pen(i, j, lx)
        if lx is None and hc[i] == "NAME" and gc[j] in ("NOUN", "ADJ", "NUM"):
            s += name_bonus(Hseq[i], Gseq[j])   # transliteration cue (Yirmeya-hu/ieremias)
        if not Hseq[i].word.strip() and gc[j] != "DET":
            s -= 1.5    # empty Hebrew token (split-article artefact) maps only to DET
        if cbonus is not None and s > 0:
            s += cbonus[i][j]   # clause-consistency steering (plan v2 §9.3);
                                # never rescues a negative (garbage) pairing
        return s

    for i in range(1, n + 1):
        dpi, bti = dp[i], bt[i]
        dpim1, btim1 = dp[i - 1], bt[i - 1]
        for j in range(1, m + 1):
            best, move = NEG, None
            sc = one_score(i - 1, j - 1)
            v = dpim1[j - 1]
            if v > NEG:
                # a hopeless match (sc <= floor) disposes of both words; charge
                # at least as much as deleting them separately (2 * GAP = 1.2),
                # or the DP prefers garbage matches as a cheap disposal route
                val = v + sc if sc > MATCH_PENALTY_FLOOR else v - 1.3
                best, move = val, ("M", i - 1, j - 1, 1)
            # JH: k Hebrew -> 1 Greek  (only when the Greek word plausibly carries content)
            if gs[j - 1] or gc[j - 1] in ("NUM", "ADV"):
                for k in (2, 3):
                    if i >= k and j - 1 not in lock_of_g and not any(
                            i - k + a in lock_of_h for a in range(k)):
                        v2 = dp[i - k][j - 1]
                        if v2 <= NEG:
                            continue
                        tot = 0.0
                        lx_hit = False
                        for a in range(k):
                            tot += compat(hc[i - k + a], gc[j - 1]) + jac(ht[i - k + a], gt[j - 1])
                            lx2 = lexicon.get((hs[i - k + a], gs[j - 1]))
                            if lx2 is not None:
                                tot += 3.0 * lx2
                                lx_hit = True
                            tot += slot_pen(i - k + a, j - 1, lx2)
                        if lx_hit and len(Hseq[i - k:i]) <= k:
                            tot += 0.9     # lex-supported merged phrase bonus
                        tot = tot / k - JOIN_PENALTY
                        if v2 + tot > best:
                            best, move = v2 + tot, ("JH", i - k, j - 1, k)
            # JG: 1 Hebrew -> k Greek (avoid article-only heads)
            if (hs[i - 1] or hc[i - 1] != "DET") and i - 1 not in lock_of_h:
                for k in (2, 3):
                    if j >= k and not any(j - k + a in lock_of_g for a in range(k)):
                        v3 = dp[i - 1][j - k]
                        if v3 <= NEG:
                            continue
                        tot = 0.0
                        lx_hit = False
                        for a in range(k):
                            tot += compat(hc[i - 1], gc[j - k + a]) + jac(ht[i - 1], gt[j - k + a])
                            lx2 = lexicon.get((hs[i - 1], gs[j - k + a]))
                            if lx2 is not None:
                                tot += 3.0 * lx2
                                lx_hit = True
                            tot += slot_pen(i - 1, j - k + a, lx2)
                        if lx_hit:
                            tot += 0.9     # lex-supported merged phrase bonus
                        tot = tot / k - JOIN_PENALTY
                        if v3 + tot > best:
                            best, move = v3 + tot, ("JG", i - 1, j - k, k)
            if dpim1[j] > NEG:
                cand = dpim1[j] - GAP
                if cand > best:
                    best, move = cand, ("DH", i - 1, j, 0)
            if dp[i][j - 1] > NEG:
                cand = dp[i][j - 1] - GAP
                if cand > best:
                    best, move = cand, ("DG", i, j - 1, 0)
            dpi[j] = best
            bti[j] = move

    i, j = n, m
    matches = deque(); unmH = deque(); unmG = deque()
    while i > 0 or j > 0:
        typ, pi, pj, k = bt[i][j]
        if typ == "M":
            matches.append((Hseq[pi], Gseq[pj], "M", one_score(pi, pj)))
        elif typ == "JH":
            sc_join = one_score(pi + k - 1, pj)
            for a in range(k):
                matches.append((Hseq[pi + a], Gseq[pj], f"JH{k}", sc_join))
        elif typ == "JG":
            sc_join = one_score(pi, pj + k - 1)
            for a in range(k):
                matches.append((Hseq[pi], Gseq[pj + a], f"JG{k}", sc_join))
        elif typ == "DH":
            unmH.append(Hseq[pi])
        else:
            unmG.append(Gseq[pj])
        i, j = pi, pj
    # local reorder repair (plan v2 §9.4 seed): a transliteration-locked Hebrew
    # name forces its Hebrew neighbours to delete (monotone DP), even when the
    # neighbour plausibly pairs a Greek word on the far side of the locked anchor
    # (Job 1:1 אִיּוֹב↔Ἰωβ forces שְׁמוֹ to delete while ὄνομα stays free because
    # Greek says 'whose name Job' — the two pairs cross).  Pair such a neighbour
    # with the best-scoring free Greek word just beyond the locked anchor.
    if lock_of_h:
        pos_g = {g.wid: k2 for k2, g in enumerate(Gseq)}
        ph = {w.wid: k2 for k2, w in enumerate(Hseq)}
        hidx = {ph[w.wid]: w for w in unmH}
        for i_locked, g_locked in lock_of_h.items():
            for i in (i_locked + 1, i_locked - 1):
                hw = hidx.get(i)
                if hw is None:
                    continue
                if i > i_locked:   # word right after the locked name: look back
                    cands = sorted((g for g in unmG if pos_g[g.wid] < g_locked),
                                   key=lambda g: -pos_g[g.wid])[:3]
                else:
                    cands = sorted((g for g in unmG if pos_g[g.wid] > g_locked),
                                   key=lambda g: pos_g[g.wid])[:3]
                best_g, bs = None, 0.0
                for g in cands:
                    sc = one_score(i, pos_g[g.wid])
                    if sc > bs:
                        best_g, bs = g, sc
                if best_g is not None and bs >= 2.0:
                    matches.append((hw, best_g, "ATT", bs))
                    unmH.remove(hw); unmG.remove(best_g)
                    hidx.pop(i, None)
    return list(matches), list(unmH), list(unmG)

def confidence(mv, sc, lexicon, hw, gw):
    """transparent confidence 30-97 based on lexicon support & score"""
    lx = lexicon.get((hw.hs, gw.gs), None) if (hw.hs and gw.gs) else None
    if lx is not None and lx >= 0.5:
        base = 82
    elif lx is not None:
        base = 66
    elif hw.hs and gw.gs:
        base = 48
    elif not hw.hs and not gw.gs:  # both function-word-ish
        base = 45
    else:
        base = 38
    if mv != "M":
        base -= 8
    if sc >= 3.5:
        base += 6
    elif sc >= 2.0:
        base += 3
    return max(30, min(97, base))

# ---------------- passes ----------------
lexicon, stats = {}, []
pair_counter = Counter()
db_path = os.path.join(HERE, f"stage2_alignments{SUF}.sqlite")
if os.path.exists(db_path):
    os.remove(db_path)
db = None
# verses not covered by any group (Greek-only / Hebrew-only verse sets)
grouped_H, grouped_G = set(), set()
for gid, hrefs, grefs in grp_rows:
    grouped_H.update(parse_refs(hrefs))
    grouped_G.update(parse_refs(grefs))
nothing_H = [(r, hverse[r]) for r in sorted(hverse) if r not in grouped_H]
only_G = [(r, gverse[r]) for r in sorted(gverse) if r not in grouped_G]
print(f"groups: {len(grp_rows)}; uncovered hebrew verses (gap): {len(nothing_H)}; "
      f"greek-only verses (gap): {len(only_G)}", file=sys.stderr)

for p in range(1, PASSES + 1):
    final = (p == PASSES)
    cnt = Counter()
    t1 = time.time()
    if final:
        db = sqlite3.connect(db_path)
        db.execute("""CREATE TABLE pairs (HeWordID INT, GrWordID INT, MoveType TEXT,
                      Score REAL, Conf INT, GroupId TEXT, PRIMARY KEY (HeWordID, GrWordID))""")
        db.execute("CREATE INDEX idx_pairs_g ON pairs (GrWordID)")
        db.execute("CREATE TABLE gaps (Side TEXT, WordID INT, GroupId TEXT, Word TEXT)")
        db.execute("CREATE INDEX idx_gaps_w ON gaps (WordID)")
        db.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    out_rows, gap_rows = [], []
    for gi, (gid, hrefs, grefs) in enumerate(grp_rows):
        Hrefs, Grefs = parse_refs(hrefs), parse_refs(grefs)
        if not Hrefs or not Grefs:
            for r in Hrefs:
                for wid in hverse.get(r, []):
                    gap_rows.append(("H", wid, gid, H[wid].word))
            for r in Grefs:
                for wid in gverse.get(r, []):
                    gap_rows.append(("G", wid, gid, G[wid].word))
            continue
        gset = set(Grefs)
        matches, unmH, unmG = [], [], []
        covered_g = set()
        # per Hebrew verse: align against only the Greek verses its stage1b link
        # names (not the whole concatenated component) — keeps fused verses like
        # Rahlfs 3Kgdms 10:22 from cross-matching across divergent verse order
        for r in sorted(Hrefs, key=lambda x: (x[1], x[2])):
            Hv = [H[w] for w in hverse.get(r, [])]
            Gt = sorted({t for t in H2G.get(r, ()) if t in gset}, key=lambda t: (t[1], t[2]))
            covered_g.update(Gt)
            Gv = [G[w] for t in Gt for w in gverse.get(t, [])]
            if not Hv:
                continue
            if not Gv:
                unmH.extend(Hv)
                continue
            mH, uH, uG = align_verse(Hv, Gv, lexicon)
            # repair: attach unmapped Greek pronouns to a neighbouring Hebrew
            if uG:
                gmap_h = {}
                for hw_, gw_, mv, sc_ in mH:
                    gmap_h[gw_.wid] = hw_
                pos_g = {g.wid: k for k, g in enumerate(Gv)}
                pos_h = {H[w].wid: k for k, w in enumerate(hverse.get(r, []))}
                hlist = Hv; glist = Gv
                for gw in list(uG):
                    if gw.cat not in ("PRON",):
                        continue
                    j = pos_g.get(gw.wid, -1)
                    cand = None
                    for nb in range(max(0, j - 2), j + 2):
                        if nb == j or nb >= len(Gv):
                            continue
                        hp = gmap_h.get(Gv[nb].wid)
                        if hp is None:
                            continue
                        # prefer a suffix-bearing partner, else its Hebrew neighbours
                        if hp.cat.endswith("_PRON"):
                            cand = hp; break
                        k = pos_h.get(hp.wid, -1)
                        for dk in (-1, 1):
                            kk = k + dk
                            if 0 <= kk < len(Hv) and Hv[kk].cat.endswith("_PRON") and Hv[kk] not in [m[0] for m in mH if m[1].wid == gw.wid]:
                                cand = Hv[kk]
                        if cand:
                            break
                    if cand is not None:
                        mH.append((cand, gw, "ATT", 1.0))
                        if cand.hs and gw.gs:
                            pair_counter[(cand.hs, gw.gs)] += 1
                        cnt["ATT"] += 1
                        uG.remove(gw)
            matches.extend(mH)
            unmH.extend(uH)
            unmG.extend(uG)
        # greek verses in the group linked by no hebrew verse
        for t in sorted(set(Grefs) - covered_g, key=lambda t: (t[1], t[2])):
            unmG.extend(G[w] for w in gverse.get(t, []))
        # repairs BEFORE emission (pairs must reach the outputs)
        if unmH and unmG:
            #  a) orphan proper nouns: Hebrew NAME words vs mid-verse Greek
            #     capitals (Greek names are N.*), paired by gloss overlap or
            #     transliteration similarity
            gnames = [g for g in unmG if g.wid in gname_like
                      and g.cat in ("NOUN", "ADJ", "NUM") and g.word.strip()]
            for gw in gnames:
                best, bs = None, 0.0
                for hw_ in unmH:
                    if hw_.cat != "NAME" or not hw_.word.strip():
                        continue
                    ov = len(hw_.toks & gw.toks)
                    # raw tr ratio (not name_bonus): Hebrew and Greek render
                    # some names differently enough to fall under the DP's
                    # strict 0.45, yet still identify the referent
                    # (אֲחַשְׁוֵרוֹשׁ/'ahasweros' vs Ἀρταξέρξῃ/'artaxerxe' = 0.44)
                    sc = ov + 1.2 * tr_ratio(hw_.tr, gw.tr) if hw_.tr and gw.tr else ov
                    if sc > bs:
                        best, bs = hw_, sc
                if best is not None and bs >= 0.5:   # gloss token hit or tr signal
                    matches.append((best, gw, "ATT", 1.0))
                    if best.hs and gw.gs:
                        pair_counter[(best.hs, gw.gs)] += 1
                    unmH.remove(best); unmG.remove(gw)
                    cnt["ATT"] += 1
            #  a2) unique-name fallback: glosses/transliterations often differ
            #      (אֲחַשְׁוֵרוֹשׁ vs Ἀρταξέρξῃ), but a single unmatched name on each
            #      side of a verse against a single mid-verse capital is a pair
            hn = [h for h in unmH if h.cat == "NAME" and h.word.strip()]
            gn = [g for g in unmG if g.wid in gname_like
                  and g.cat in ("NOUN", "ADJ", "NUM") and g.word.strip()]
            if len(hn) == 1 and len(gn) == 1:
                matches.append((hn[0], gn[0], "ATT", 1.0))
                if hn[0].hs and gn[0].gs:
                    pair_counter[(hn[0].hs, gn[0].gs)] += 1
                unmH.remove(hn[0]); unmG.remove(gn[0])
                cnt["ATT"] += 1
            #  b) orphan content words: both unmapped, lexicon-backed or gloss overlap
            gcont = [g for g in unmG if g.cat in ("NOUN", "ADJ", "VERB", "NUM") and g.word.strip()]
            for gw in gcont:
                if gw not in unmG or gw.cat == "DET":
                    continue
                best, bs = None, 0
                for hw_ in unmH:
                    if hw_.cat not in ("NOUN", "ADJ", "VERB", "NUM", "NAME") or not hw_.word.strip():
                        continue
                    lx = lexicon.get((hw_.hs, gw.gs), 0)
                    ov = len(hw_.toks & gw.toks)
                    sc = 3 * lx + ov
                    if sc > bs:
                        best, bs = hw_, sc
                if best is not None and bs >= 2:
                    matches.append((best, gw, "ATT", 1.0))
                    if best.hs and gw.gs:
                        pair_counter[(best.hs, gw.gs)] += 1
                    unmH.remove(best); unmG.remove(gw)
                    cnt["ATT"] += 1
        for hw, gw, mv, sc in matches:
            cnt["matches"] += 1
            if mv != "M":
                cnt["joins"] += 1
            if hw.hs and gw.gs:
                pair_counter[(hw.hs, gw.gs)] += 1
            if final:
                out_rows.append((hw.wid, gw.wid, mv, round(sc, 3),
                                 confidence(mv, sc, lexicon, hw, gw), gid))
        for hw in unmH: cnt["DH"] += 1; gap_rows.append(("H", hw.wid, gid, hw.word))
        for gw in unmG: cnt["DG"] += 1; gap_rows.append(("G", gw.wid, gid, gw.word))
        if gi and gi % 2500 == 0:
            print(f"  pass {p}: {gi}/{len(grp_rows)} groups ({time.time()-t1:.0f}s)", file=sys.stderr)
    for r, wids in nothing_H:
        for wid in wids:
            cnt["DH"] += 1
            gap_rows.append(("H", wid, f"nothing:{r[0]}:{r[1]}:{r[2]}", H[wid].word))
    for r, wids in only_G:
        for wid in wids:
            cnt["DG"] += 1
            gap_rows.append(("G", wid, f"only:{r[0]}:{r[1]}:{r[2]}", G[wid].word))
    rec = {"pass": p, "matches": cnt["matches"], "joins": cnt["joins"] + cnt["ATT"],
           "unmapped_hebrew": cnt["DH"], "unmapped_greek": cnt["DG"],
           "strong_pairs": len(pair_counter), "seconds": round(time.time() - t1)}
    stats.append(rec)
    print(f"pass {p}: {rec}", file=sys.stderr)
    # EM: rebuild lexicon from this pass's matched pairs
    hs_cat = {}
    for w in H.values():
        if w.hs:
            hs_cat[w.hs] = w.cat
    gs_cat = {}
    gs_tot = Counter(); gs_nm = Counter()
    for w in G.values():
        if w.gs:
            gs_cat[w.gs] = w.cat
            gs_tot[w.gs] += 1
            if w.wid in gname_like:
                gs_nm[w.gs] += 1
    # Strong numbers that only ever surface as mid-verse Greek capitals
    # (proper names such as Ιερεμιας): Hebrew content words must never learn
    # correspondence with them, or the EM pass locks the error in
    gs_name = {gs for gs, n in gs_tot.items() if 2 * gs_nm[gs] >= n}
    CONTENT_C = ("NOUN", "VERB", "NAME", "ADJ", "NUM")
    FUNCTIONAL = ("DET", "CONJ", "PART", "NEG", "PREP")
    def lex_ok(hs_, gs_):
        hc_, gc_ = hs_cat.get(hs_, ""), gs_cat.get(gs_, "")
        if hc_.startswith("NAME") or hc_ == "NAME":
            return gc_ in ("NAME", "NOUN", "ADJ", "NUM", "")
        if gc_ == "NAME":
            return False
        if gs_ in gs_name and hc_ != "NAME":
            return False
        if hc_ in CONTENT_C and gc_ in ("DET", "CONJ", "PART", "NEG", "PRON"):
            return False
        if hc_ in ("DET", "CONJ", "PART", "NEG") and gc_ in CONTENT_C:
            return False
        if hc_ in ("PRON", "PREP", "PREP_PRON") and gc_ in ("CONJ", "PART", "NEG"):
            return False
        return True
    hcount = Counter()
    for (hs, gs), n in pair_counter.items():
        if lex_ok(hs, gs):
            hcount[hs] += n
    lexicon = {k: min(1.0, (n / (hcount[k[0]] + 3.0)) ** 0.5)
               for k, n in pair_counter.items() if lex_ok(*k)}
    if final:
        db.executemany("INSERT OR REPLACE INTO pairs VALUES (?,?,?,?,?,?)", out_rows)
        db.executemany("INSERT INTO gaps VALUES (?,?,?,?)", gap_rows)
        db.executemany("INSERT INTO meta VALUES (?,?)",
                       [("groups", len(grp_rows))] +
                       [(f"pass{k}", json.dumps(s)) for k, s in enumerate(stats, 1)])
        db.commit()
        with open(os.path.join(HERE, f"stage2_strong_pairs{SUF}.tsv"), "w", encoding="utf-8") as f:
            f.write("HStrong\tGStrong\tcount\tlexWeight\n")
            for (hs, gs), n in pair_counter.most_common():
                f.write(f"{hs}\t{gs}\t{n}\t{lexicon.get((hs, gs), 0.0):.3f}\n")
        with open(os.path.join(HERE, f"stage2_pass_stats{SUF}.json"), "w", encoding="utf-8") as f:
            json.dump(stats, f, indent=1)
        db.close()

print("done")
for s in stats:
    print(s)

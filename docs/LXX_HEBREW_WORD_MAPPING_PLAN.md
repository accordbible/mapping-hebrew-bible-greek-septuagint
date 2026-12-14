# LXX ↔ Hebrew Word-Level Mapping — Plan

Goal (user's brief): for every OT Hebrew word, find its corresponding Greek
word(s); for every Greek word, its corresponding Hebrew word(s). Four
deliverables:

1. `hebrew_to_greek_main.tsv` — one row per Hebrew word (base = Hebrew word order),
   columns: `HebrewWordID HebrewBook HebrewChapter HebrewVerse HebrewWord
   GreekWordID GreekBook GreekChapter GreekVerse GreekWord` (+confidence).
   Hebrew words with no Greek counterpart (e.g. אֵת) get empty Greek columns;
   n/m matches produce multiple rows repeating the base word.
2. `greek_main_to_hebrew.tsv` — mirrored, base = LXX Greek word order
   (`Source='main'` stream). Greek insertions get empty Hebrew columns.
3. `hebrew_to_greek_main.sqlite` + `greek_main_to_hebrew.sqlite` — same content as
   tables `mapping` (+ index on both IDs, Book/Chapter/Verse) with a metadata
   table (row counts, per-book coverage, build parameters, version).

All files generated in `21_new_lxx_updates/`; everything re-runnable
from scripts with fixed seeds/params.

---

## 0. What the data already gives us (updated after Stage-1 audit, 2026-12-13)

- `morphology.sqlite` (Hebrew): 564,594 word rows, Books 1–66; **only
  Books 1–39 in scope** (40–66 = NT in the same DB, excluded).
  Columns include `WordID, ClauseID, Word, LexicalEntry` (E…,H#### Strong
  pairs), `MorphologyCode`, `Interlinear` (English gloss), `ABT`.
- `morphologyLXX.sqlite` (Greek): 623,693 rows, Books 1–91; **Books 1–39 in
  scope**; apocrypha 70–91 excluded (no Hebrew base). Two streams:
  `Source='main'` (586,991) and `Source='alternate'` (36,702). **Mapping uses
  `main` only for v1.** Nehemiah lives in the Greek DB as Book 16 (Esdras B
  ch.11–23 renumbered 1–13; VerseRahlfs shows the renumbering).
- **Grid reality (corrected by the audit):** the two `Book/Chapter/Verse`
  grids are NOT one harmonized grid. The Hebrew grid is MT-style; the Greek
  grid follows the Rahlfs/LXX arrangement (grid Jer 25:14 = the Elam oracle =
  MT 49:34!). Verse pairing therefore needs the exception table
  `08_versification/resources_on_mapping/unbound_lxx_mapping_to_NRSV.csv`
  (nrsva_* = Hebrew side ← orig_* = Rahlfs side; `orig_is_null` = MT verse
  with no LXX counterpart; row absent = identity). One code fix needed:
  Rahlfs `15O` chapters 11–23 map to Greek DB Book 16 with chapter−10.
- Stage-1 outputs (in `word_mapping/`): `stage1_verse_pairs.tsv/.sqlite`,
  `versification_report.md` (label-equality audit), and Stage-1b
  `stage1b_verse_pairs.tsv/.sqlite` + `stage1b_alignment_groups.tsv` —
  23,466 verse links (identity + exceptions), connected components used as
  word-alignment groups (multi-verse splits such as Esther 1:17/18 and the
  Jeremiah oracle relocations come out as multi-node groups).
- Low signature-similarity links were spot-checked (Gen 43:10, Num 26:16,
  Josh 23:31…): they are genuine correspondences where only the gloss style
  differs — not pairing errors.

## 1. Stage 1 — Versification verification (verse-pair audit)

For each Book 1–39, compute:
- set of distinct (Ch,V) with Hebrew words vs with Greek words; gaps both ways;
- verses where `VerseRahlfs` ≠ grid position (order-shifted zones);
- verse *order* sanity (e.g. `Verse` column vs Rahlfs in Jeremiah 25–31+32,
  Esther, Job, Daniel Th areas, 1Kgdms 16–18 doublets vs MT 17–18, 3Kgdms
  minuses, Psalms 9-10/114-115 splits, Proverbs minuses).

Output `verse_pairs` table: (HeBook, HeCh, HeV, GrBook, GrCh, GrV, Source
grid, Note) = the authoritative join for Stage 2. Verses with no counterpart
are marked `none` and simply produce empty cross-columns in the TSVs.

Deliverable: `versification_report.md` — per-book table of differences,
so every gap is *explicitly decided*, never silent.

## 2. Stage 2 — Word alignment (per verse pair)

Within each verse pair, align Hebrew word sequence ↔ Greek word sequence
(monotone with small local reorder window), many-to-many.

1. **Lexical resource (bootstrap):** from both DBs, build
   `hebrew_lexicon` (H-Strong → typical English gloss set) and
   `greek_lexicon` (G-Strong/lemma → gloss set from Interlinear/LiteralTranslation).
   Co-occurrence statistics within verse pairs + morphology-code compatibility
   (verb↔verb, noun↔noun, prep↔prep, art↔art…) yield a weighted
   H-Strong ⇄ G-Strong correspondence model before any alignment runs
   (EM-style 2–3 iterations).
2. **Anchors first:** proper nouns (same name shape/Strong lists), numerals,
   unique rare lemta-pairs per verse → fixed anchor points.
3. **DP alignment between anchors:** monotonic optimal alignment (Needleman–
   Wunsch over the remaining sequences) scored by: lexicon weight, gloss
   similarity, morphology compatibility, position prior, anchor distance;
   gap costs tuned to produce the known realities — art/אֵת deletions,
   Greek insertions, 1→n and n→1 groups.
4. **Emit mapping pairs** with per-pair `confidence` (0–100) derived from
   gap type, anchor status, scoring margin.

Scripts: `build_mapping.py` (all stages, `--stage` flags for re-runs),
data in `word_mapping/` folder.

## 3. Stage 3 — Emit the four deliverables

- `hebrew_to_greek_main.sqlite`: `mapping(HeWordID, …, GrWordID, …, confidence)`,
  `verse_pairs`, `unmapped_hebrew(reason)`, `inserted_greek(reason)`, `meta`.
- `greek_main_to_hebrew.sqlite`: mirrored.
- Both TSVs exactly in the user's column format (tab-separated, one row per
  pair; base word repeated for n/m matches; empty fields for gaps).
- Encoding: UTF-8; TSV quoting without embedded tabs in Word columns.

## 4. Stage 4 — Verification (the point of the whole exercise)

1. **Automatic gates** per book: word-coverage % (content words vs all),
   order-inversion rate, unmapped-Hebrew distribution (should concentrate on
   אֵת/art/אַךְ-type function words), unmapped-Greek distribution (articles,
   doublets, LXX expansions), gloss-agreement rate for mapped pairs.
2. **Reference cross-checks** on well-known landmark verses (Gen 1:1,
   Ex 20:1ff Deut 5, Ps 23, Isa 53, Jer 29:11 LXX zone, etc.).
3. **Agent-based verse audit (fan-out):** for each book, sample verses
   (every Nth + all low-confidence) audited against the Interlinear glosses;
   agents get verse pairs with both word runs and correct/flag the mapping.
   Human review only for disputed patterns.
4. **Iterate:** parameters → rebuild → re-score until gates pass; keep
   per-book scores in `meta` with the parameter hash.

## 5. Stage 5 — Downstream integration (feeds NOTES_FEATURE_PLAN.md)

- `D` notes (LXX–MT difference): diff detection reads the alignment directly.
- `G` notes (Greek study): H-Strong ⇄ G-Strong correspondence model becomes
  the "what Hebrew word does this Greek represent" backbone.
- `V` notes: verse_pairs + shift zones give the cross-edition/arrangement
  framing.
- Later (separate request): reuse for interlinear .bible features.

## 6. Out of scope for v1 (flagged, cheap to add later)

- `Source='alternate'` rows (Joshua A, Judges A, Tobit S, Daniel Th,
  Susanna, Bel): same machinery re-runs on the alternate stream to produce
  `-alternate` tables if wanted.
- Apocrypha 70–91: no Hebrew base; skip.
- Hebrew DB Books 40–66 (NT): skip.

## 7. Open decisions for the user

1. Single combined DB (both directions + verse_pairs in one file) **in
   addition to** the 4 deliverables — yes/no? (Recommended: yes,
   `word_mapping.sqlite`.)
2. TSV n/m representation: repeated base rows (as planned) vs a
   comma-joined ID column in a single row? (Recommended: repeated rows, as in
   the sample; joins stay 1:1.)
3. Alternate stream mapping now or after v1 sign-off?
4. Confidence threshold for "unverified" flagging (default 60?).
5. Audit depth: every verse auto-checked + sampled manual review, or
   100% verse-level agent audit (slower, much more thorough)?

## 8. Completion status (updated 2026-12-13 after the v2 round)

PIPELINE COMPLETE — all four deliverables re-written from the final v2 run
(see §9 for the v2 work and `word_mapping/audit_rounds.md` round C):

- `hebrew_to_greek_main.tsv/.sqlite`: 450,418 rows over 426,581 Hebrew words;
  381,222 paired (89.4%), 45,359 unmapped (articles / waw / אֵת / preps).
- `greek_main_to_hebrew.tsv/.sqlite`: 482,791 rows over 479,842 Greek words
  (main stream, books 1-39); 402,110 paired (83.8%), 77,732 unmapped
  (articles, particles, LXX addenda in fused verses).
- Move types: M 376,483; ATT 26,430; JG3 1,047; JH2 400; JH3 501; JG2 198.
- Confidence: ≥80: 266,287 pairs (65.7%); 66-79: 100,227; 50-65: 13,973.
- Gold regression harness (`word_mapping/v2_gold.py`, 73 rules): **69/73
  pass**; 4 residuals are semantic-gloss-gap cases (שָׂרוֹת→τυραννίδες,
  דָּבָר→λεχθέντα, נָכְזֶבֶת→ψευδὴς) + one no-evidence positional pair
  (הַנָּבִיא→τὰ ἔθνη). Baseline before v2: 20 failures.
- stage4_verify: gloss-agreement 47%, within-verse inversions 1.3%.
- §7 open decisions 1-5 still awaiting user; §5 open decision likewise.

## 9. v2 plan — fixing within-verse reordering (the monotone-DP limitation)

Problem recap: when the LXX restructures a clause (Est 1:17-18, Dan 12:1,
Neh 2:1 date formula, Jer 29:11), the monotone DP absorbs one word at each
step, so a whole run of words shifts one or two slots ("chain shift"): nouns
take pronoun slots, pronouns take addition slots, and orphaned Greek words
sit unconsumed beside their true Hebrew partner. The 1 Kgs 10:22 fix
(per-verse DP) solved the verse-*crossing* version of this; this is the
within-verse version.

### 9.0 Evaluation harness FIRST (gate for all changes)

A small labeled set is needed before any of the below is trusted — the
reverted pronoun re-own experiment showed global metrics can hide local
regressions.

- **Gold rows**: the ~40 auditor-flagged pair decisions from
  `word_mapping/audit_rounds.md` (batches A+B) with correct/deleted verdicts,
  plus ~10 more hand-labeled reorder-heavy verses (Ps 23:1-2, Isa 53:2,
  Job 1:1, Neh 2:1, Est 1:17/18, Dan 12:1, Jer 29:11, Prov 30:6).
- **Metric**: row-level precision/recall on the gold verses, reported per
  `Move` type, plus the global stats (matched words, unmapped Greek,
  gloss-agreement) as regression guards.
- Stored in `word_mapping/v2_gold.tsv`; rechecked after every change.

### 9.1 Agreement-based repairs (cheap, high certainty)

Morphology codes already carry what ATT/join decisions need — the earlier
failed re-own patch was positional only, which is why it regressed:

- **Hebrew clitic suffix codes** (`subs.m.sg.a.prs.p3.m.sg`) give the
  suffix word's person/number/gender.
- **Greek codes** (`RD.GSM`, `V.FAI3S`, `RP.GPM`) give the pronoun's and
  verb's person/number/gender.

Repairs, each gated on agreement, not position:
1. **Pronoun re-own (fixed version)**: detach a Greek PRON from its Hebrew
   partner only if (a) the partner is a pure function word (DET/CONJ/PART/
   NEG/PREP with no suffix), AND (b) some nearby suffix-bearing Hebrew word
   (within ±3) agrees in person+number (±gender), AND (c) the Greek pronoun
   has no current match. Expected to fix Dan 12:1 (σου → עַמֶּךָ, both
   2sg) and Jer 29:11 (ὑμᾶς → עֲלֵיכֶם, both 2pl) without the −6.6k
   regression of the positional-only attempt.
2. **Orphan content repair (beyond NAME)**: extend the current orphan
   proper-noun repair to NOUN/ADJ/VERB: same verse group, both unmapped,
   lexicon weight > 0 or two gloss-token overlap. Fixes Prov 30:6
   (ψευδὴς → נִכְזָבְתָּ) and most "LXX addition word absorbed in a
   chain shift" cases (Est 1:17 λεχθέντα/τυραννίδες class).
3. **Verb anchors**: verb↔verb pairs are position-stable anchors; require
   agreement when both sides carry person/number ( Hebrew impf.p3.m.sg vs
   Greek FAI3S) — mismatches at ≥2 agreement slots downgrade Conf
   instead of deleting (data-driven threshold).

### 9.2 Window re-alignment (the chain-shift fixer, moderate complexity)

After the monotone DP + §9.1 repairs, detect damaged regions and re-align
them with bounded freedom:

1. **Damage detection**: maximal runs where Conf<66 or Move=none, plus ±2
   words context; skip runs that are pure function-word gaps (those are the
   legitimate omissions).
2. **Local re-alignment per run**: re-run the DP on the run's sub-sequences
   *with swapped-pair moves added* — `SW(i,i+1 ; j,j+1)` allows the classic
   2-word order swap (`αὐτοῦ τὸ ὄνομα` ↔ `שְׁמוֹ הַ זֶה` class), optionally
   `SW3` for 3-cycles; cost penalty 0.25 per swap. Complexity grows by a
   small constant factor over (n+2)×(m+2) states — verse-scoped, so cheap.
3. **Greedy orphan placement** after DP: any still-uncovered Greek word and
   still-uncovered Hebrew word in the same window pair if lexicon-backed
   (mutual-best affinity), regardless of order — catches the tail cases
   (Isa 53:1 "to whom has the arm…" class, Jer 49:34 Ιερεμιας).

### 9.3 Clause-level alignment (the principled fix, larger change)

The Hebrew DB has `ClauseID`; Greek has no clause column but clauses are
segmentable from punctuation/conjunction starts. Greek rarely scrambles
*inside* a clause — it reorders or reshapes *between* clauses.

1. Segment Hebrew verses into clause word-spans via `ClauseID`; Greek
   verses into clause-spans via boundary heuristics (punctuation + capital
   + discourse particles), checked on ~20 verses.
2. Build a clause affinity matrix (gloss-token + lexicon + type-profile
   match) and find the best **order-free, non-crossing-ish** clause
   matching via DP-with-gaps over clauses (order-free *pairing*, kept small
   by verse scope; crossing allowed where gloss evidence is strong — Greek
   does reorder clauses relative to MT).
3. Run the existing monotone word DP **inside** each matched clause pair;
   unmatched clauses fall back to the current per-verse DP.
4. Gate on §9.0: accept only if gold-set precision improves ≥5 points and
   global stats don't regress.

### 9.4 Order of work

1. §9.0 harness (no alignment change) → 2. §9.1 repairs → 3. §9.2 window
   re-alignment → 4. §9.3 clause alignment, each stage gated by the harness;
   stage 3 is skippable if §9.2 already clears most flagged rows.
5. Re-run stages 2–4 of the pipeline, re-emit deliverables, refresh
   `audit_rounds.md` with a third audit batch (same ~20 verse-group sample,
   incl. all previously flagged verses).

Deliverables/schema unchanged — v2 only changes pair decisions and Conf.

### 9.5 v2 execution status (2026-12-13)

Done in the first v2 round (gated by the §9.0 harness, 73 rules → 69 pass):

- **§9.0 harness**: built as `word_mapping/v2_gold.py` (declarative
  MUST/FORBIDDEN rules, exit 1 on failure). It drove every change below and
  caught two regressions during development (clause partitioning, and an
  EM self-reinforcement of name↔article pairs that is now blocked by a
  category gate on the lexicon).
- **§9.1**: orphan content repair (both unmapped, lexicon-backed or gloss
  overlap) and ATT pronoun attachment exist; the agreement-based *pronoun
  re-own* (§9.1.1) remains unimplemented — the positional-only variant had
  regressed, and the gold set that motivated it (Dan 12:1, Jer 29:11) now
  passes via the category gate + impossibility penalties instead, so the
  repair is no longer needed for those verses.
- **§9.2 partial**: the *transliteration name lock* (pre-DP) plus the local
  reorder repair (a locked name's neighbour may cross back to its true
  partner — Job 1:1 שְׁמוֹ↔ὄνομα) implemented most of what the SW(swap)
  move was designed to fix. Full SW-move window re-alignment remains future
  work for general (name-less) reorderings.
- **§9.3**: clause alignment implemented as *steering* rather than
  partitioning — per Hebrew clause, the best-matching Greek clause (gloss
  tokens + lexicon hits, ClauseID columns both DBs) gives the word DP a
  +0.45/−0.18 bias; partitioning was tried and rejected (−42k matches).
  The Greek `ClauseID` column was added to `morphologyLXX.sqlite` (rules and
  analysis: `../clause_segmentation/CLAUSE_SEGMENTATION.md`).
- **New within v2 (beyond the original plan)**: cross-DB transliteration
  matching for proper names (both DBs carry `Transliteration`; threshold
  0.45 measured from verified positives/noise), Greek mid-verse capitals as
  the name-category cue (Greek morphology has none), Hebrew prps/prde/prin
  reclassified as PRON (were silently PART), and the EM lexicon category
  gate (content↔function, common-word↔name, PRON↔connective pairs never
  learn).
- **Not yet done**: full §9.2 window re-alignment; §9.3 clause-parity DP;
  semantic-lexicon work for the 4 residual gold failures.

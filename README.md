# Mapping Data: Hebrew Bible ↔ Greek Septuagint

Word-level and verse-level correspondence data between the **Hebrew Bible
(MT)** and the **Greek Septuagint (Rahlfs 1935)**, built and verified by a
many-stage alignment pipeline with heavy manual auditing.

**The single most common question when someone reads the Hebrew Bible alongside
the Septuagint is: *which Greek word corresponds to this Hebrew word?* These
files answer that question, word by word, for the whole Old Testament.**

---

## What's in the box

### 1. The deliverables — ready to use, no setup needed

`deliverables/` — four self-contained mapping tables (TSV + SQLite copies with
indexes, so you can open the `.sqlite` in any SQLite viewer or load the TSV in
any tool):

| File | Base side | Rows | Words paired |
|---|---|---|---|
| `hebrew_to_greek_main.tsv` / `.sqlite` | Hebrew word order (books 1–39) | 450,418 | 381,222 / 426,581 (89.4%) |
| `greek_main_to_hebrew.tsv` / `.sqlite` | LXX Greek word order | 482,791 | 402,110 / 479,842 (83.8%) |
| `hebrew_to_greek_alternate.tsv` / `.sqlite` | Hebrew, books 6/7/27 | 37,994 | 21,181 / 36,683 |
| `greek_alternate_to_hebrew.tsv` / `.sqlite` | LXX *alternate* recensions | 27,478 | 22,478 / 27,464 (81.9%) |

Each row carries: base WordID, book/chapter/verse, base word text, the
counterpart word's WordID, book/chapter/verse and text, a **`Move`** type, and
a **`Conf`** confidence heuristic.

The **alternate stream** covers the three `Source='alternate'` recensions of
Rahlfs that have an MT counterpart — **Joshua A** (Antiochian text, ch. 15/18/19
fragments), **Judges A** (21 chapters, MT verse labels), **Daniel Th**
(Theodotion, including the inserted Prayer of Azariah / Song of the Three with
the Th-continuation Dan 3:26-30 ↔ 3:93-97 correctly linked). Bel, Susanna and
Tobit S are documented as no-counterpart gaps (no Hebrew book to align to).

Row/column semantics, the `Move` and `Conf` taxonomies, and worked examples are
documented in full in [`docs/word_mapping_README.md`](docs/word_mapping_README.md).

### 2. The intermediates — reusable by-products

`intermediates/` — if you only want the deliverables, skip these; if you are
doing research, they are gold:

- **`stage1_verse_pairs.*`** — verse-level mapping between MT and Rahlfs
  versification for all 39 books (grid-audited, label-equality + curated
  exceptions).
- **`stage1b_verse_pairs.*` (+ alternate)** — the authoritative *verse-link
  table*: which Hebrew verse(s) each Greek verse actually renders, including
  fused verses (e.g. Rahlfs 3 Kgdms 10:22 = MT 10:22 + 9:15-22) and reorders
  (Dan 6:28 ↔ 6:29 in the Theodotion text).
- **`stage2_alignments.*`** — the raw alignment (405,059 pairs in the main
  stream) with per-pair move type and score.
- **`stage2_strong_pairs.tsv`** — the largest by-product: **48,849 learned
  Hebrew-Strong ⇄ Greek-Strong correspondence pairs** (H#### ⇄ G####), a
  data-driven Hebrew-lexicon-to-Greek-lexicon bridge mined from the alignment,
  filtered by a morphological-category gate. Usable on its own as a lexicon
  crosswalk.
- **`stage2_pass_stats*.json`, `v2_gold_result.txt`** — the EM run statistics
  and the regression-harness result.

### 3. The pipeline — fully rerunnable and deterministic

`pipeline/` — every number on this page can be regenerated from scripts:

```
stage1_versification.py      verse-number audit grid + report
stage1b_pair_verses.py       authoritative verse links (identity + exceptions + gloss DP)
stage1b_alt_pair_verses.py   verse links for Joshua A / Judges A / Daniel Th   (run with ALT=1 …)
stage2_align.py              word-level DP + 3-pass EM                           (ALT=1 for the alternate stream)
stage3_emit.py               deliverable emission                                (ALT=1 …)
stage4_verify.py             automatic verification gates
v2_gold.py                   73-rule declarative regression harness              (main stream)
```

Stage 1b and stage 2 read the two morphology databases
(`morphology.sqlite` = Hebrew, `morphologyLXX.sqlite` = Greek, both with
`Transliteration` and (Greek) `ClauseID` columns); stage 1b/2/3 switch to the
alternate recensions with the `ALT=1` environment flag.

### 4. The documentation — how the data was build and checked

`docs/` — the design document (`LXX_HEBREW_WORD_MAPPING_PLAN.md`), the
audit diary (`audit_rounds.md`), the automatic verification report
(`stage4_verification_report.md`), the versification audit
(`versification_report.md`), the integration notes (`stage5_integration.md`),
and the detailed per-file data dictionary (`word_mapping_README.md`).

---

## The work behind the data (why the numbers mean something)

Word-level mapping between two unrelated languages differing in word order,
morphology, idiom and even verse layout is genuinely hard. This is *not* a
generated dump — it went through six stages, four of them alignment science,
plus several rounds of human auditing.

### Stage 1 / 1b — versification first
You cannot map words before you know which verse is which. A label-equality
grid audit of all 39 books (`versification_report.md`) established every verse
link, including the hard cases: fused verses, split verses, reordered chapters
(Rahlfs Esther, Job), and the curated exception list cross-checked against the
project's own verse-mapping resources. Verse links were then fixed per chapter
with a dynamic-programming pass over gloss-signature similarity — so Daniel
Th's inserted Greek prayers land exactly where their Hebrew continuations end
(3:26-30 ↔ 3:93-97), not on adjacent verse numbers.

### Stage 2 — dynamic programming + expectation-maximisation
Each linked verse pair is aligned word-by-word with a monotone DP that allows
1-to-1 matches, n-to-m joins (up to 3 words each side) and deletions, with the
deletion cost calibrated so that a garbage match is *always* more expensive
than deleting both words (2·GAP = 1.2). Three EM passes rebuild a Strong-pair
lexicon from the previous pass's matches (48,849 pairs) and re-run — the
alignment bootstraps itself from data.

Several subtle alignment behaviours are explicitly modelled (this is where the
real effort went — see `audit_rounds.md` for eight documented fix rounds):

- **Clause steering** — Greek clause-segmentation IDs feed the DP, biasing it
  toward pairings inside the LXX clause that best matches each Hebrew clause.
- **Proper-name intelligence** — Greek morphology has no name category, so the
  pipeline detects name-like words itself (mid-verse capitals: 27,338 of
  27,381 confirmed proper nouns), measures cross-script transliteration
  similarity with measured thresholds (positives ≥ 0.47, noise ≤ 0.31 —
  'iyyob'/'iob' 0.75), and *locks* certain name matches before the DP so a
  name pair cannot derail its neighbours.
- **Local reorder repair** — words beside a locked name may cross back across
  the LXX word order to find their match (Job 1:1 שְׁמוֹ ↔ ὄνομα across the
  LXX 'whose name was Job' arrangement).
- **Category gates on the learned lexicon** — content↔function and
  common-word↔proper-name pairings can never enter the EM lexicon, plus a
  Hebrew pronoun-category fix that stopped לֹהֶן↛ἀλλά-style garbage at
  confidence 88.

### Stage 4 / v2-gold — verification with teeth
- **Manual auditing:** two batches of ~70 verse groups reviewed row by row
  (~170 rows each); batch A scored 95% correct before the final fix rounds,
  and every bug found (1 Kgdms 10:22, Deut 5:11, Isa 53:2, Jer 29:11, Job 1:1,
  Jer 49:34, Est 1:17-18, …) was fixed *by mechanism* in the pipeline, not by
  hand-patching rows.
- **A declarative gold harness** (`v2_gold.py`): 73 hand-derived MUST /
  FORBIDDEN pairing rules from the manual audit, run on every alignment —
  final score **69/73 rules pass**; the 4 residuals are genuine
  semantic-gap cases impossible to bridge without a semantic lexicon
  (e.g. שָׂרוֹת 'court ladies' → τυραννίδες 'sovereignties').
- **Automatic gates:** coverage, move and confidence distributions, gloss
  agreement (47% of matched pairs share a gloss token), within-verse
  inversions (**1.3%**) — the alignment is monotone almost everywhere, as it
  should be.

### The numbers that took the effort
| Metric | Main stream | Alternate stream |
|---|---|---|
| Hebrew words | 426,581 | 36,683 |
| Greek words | 479,842 | 27,464 |
| Word rows emitted | 933,209 (both directions) | 65,472 |
| Alignment pairs | 405,059 | 22,492 |
| Verse links | 23,679 | 1,069 |
| Learned Strong pairs | 48,849 | 4,546 |
| Conf ≥ 80 | 65.7% of pairs | 73.5% of pairs |
| Order inversions | 1.3% | 1.3% |
| EM passes | 3 | 3 |
| Gold rules | 69/73 | spot-audited |

Unmapped words are dominated by what *should* be unmapped: Greek articles,
particles, Hebrew articles/waw/אֵת, and LXX addenda with no MT text — see
`stage4_verification_report.md` for the exact composition.

---

## How you can use this

1. **Parallel reading / study tools.** Feed `hebrew_to_greek_main` into a reader and
   highlight, for every Hebrew word you tap, the exact Greek word(s) that
   render it — and vice versa with `greek_main_to_hebrew`. This is the data layer
   you *wish* a Hebrew–LXX interlinear app had.

2. **Reverse interlinears & Bible software.** The `sqlite` copies are indexed
   by both `(Book, Chapter, Verse)` and word ID on each side; drop-in ready
   for tooling such as MyBible/other module builders or custom readers.

3. **LXX–MT textual criticism, made query-able.** Words tagged `Move='none'`
   are exactly the non-correspondences — LXX addenda, MT words not rendered,
   rearranged material. Divergence between MT and LXX becomes a SQL query
   instead of a lifetime of proofreading:
   ```sql
   -- LXX-only words in Daniel 1
   SELECT GreekChapter, GreekVerse, GreekWord
   FROM greek_main_to_hebrew WHERE GreekBook = 27 AND GreekChapter = 1 AND Move = 'none';
   ```

4. **Recension studies.** The alternate stream lets you diff **Joshua A vs
   Joshua B**, **Judges A/B**, **Daniel Th vs LXX Daniel** at word level —
   including which verses of the Theodotion insertions map where.

5. **A learned Hebrew⇄Greek lexicon bridge.** `stage2_strong_pairs.tsv` gives
   48,849 Strong-number correspondences learned from actual aligned text
   (voted on by morphological category), i.e. a data-driven Swiss Army knife
   for cross-referencing the two lexical traditions.

6. **Translation & NLP research.** A word-aligned OT parallel corpus is a rare
   resource; use it for Bible machine-translation evaluation, transliteration
   mining, word-order statistics (the `Move` column *is* the word-order
   difference), or training/evaluating aligners.

7. **Versification bridging.** `stage1_verse_pairs` maps every verse of MT
   versification to Rahlfs versification for all 39 books — the connective
   tissue every Hebrew–LXX tool needs before any word can be compared.

### A 30-second taste
```sql
-- Every counterpart of every word of Genesis 1:1, in Hebrew order
SELECT p.HebrewWord, p.GreekWord, p.Move, p.Conf
FROM hebrew_to_greek_main p WHERE p.HebrewBook=1 AND p.HebrewChapter=1 AND p.HebrewVerse=1;
--      בָּרָא -> ἐποίησεν | אֱלֹהִים -> θεὸς | הַ -> τὸν | שָׁמַיִם -> οὐρανὸν | ... | אָרֶץ -> γῆν
```

---

*Built as part of the [AccordBible](https://accordbible.org) project
([GitHub](https://github.com/accordbible)).

- Greek text: Rahlfs 1935 Septuagint —
  [accordbible/greek-septuagint](https://github.com/accordbible/greek-septuagint)
- Hebrew text: **Biblia Hebraica Stuttgartensia (Amstelodamensis) [BHSA]** —
  [accordbible/hebrew-bible](https://github.com/accordbible/hebrew-bible)

Confidence values are heuristic alignment scores, not probabilities — see the
docs for the full taxonomy.*

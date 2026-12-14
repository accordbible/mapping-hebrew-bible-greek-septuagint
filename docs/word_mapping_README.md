# LXX ↔ Hebrew Word Mapping (word_mapping/)

Word-level correspondence between the Hebrew OT (`../morphology.sqlite`,
Books 1–39, MT-style grid) and the Greek LXX (`../morphologyLXX.sqlite`,
Books 1–39, `Source='main'`, Rahlfs-style grid). Plan:
`../LXX_HEBREW_WORD_MAPPING_PLAN.md`.

## Final deliverables

Four deliverable files (same schema, two directions), plus supporting datasets.

### `hebrew_to_greek_main.tsv` / `hebrew_to_greek_main.sqlite`

**One row per Hebrew word × Greek counterpart.** The Hebrew word order is the
base: every Hebrew word of Books 1–39 (426,581 words) appears at least once, in
WordID order. Columns (TSV, tab-separated; sqlite table `mapping`):

| column | meaning |
|---|---|
| `HebrewWordID` | the Hebrew word's `WordID` **in `../morphology.sqlite`** (join key back to that DB for morphology/gloss) |
| `HebrewBook/Chapter/Verse` | the word's position on the **MT-style Hebrew grid** |
| `HebrewWord` | the Hebrew word text (with cantillation) |
| `GreekWordID` | the Greek counterpart's `WordID` **in `../morphologyLXX.sqlite`**; empty (= `none` rows) if no counterpart |
| `GreekBook/Chapter/Verse` | the counterpart's position on the **Rahlfs-style Greek grid** (differs from the Hebrew grid in relocated verses — e.g. MT Jer 25:14 ↔ LXX 32:14 — that is why the Greek verse columns exist) |
| `GreekWord` | the Greek word text |
| `Move` | how the pairing was made — see table below |
| `Conf` | heuristic confidence 30–97 (see below) |

Row semantics: when one Hebrew word corresponds to *k* Greek words, the Hebrew
word is **repeated on k rows** (one per Greek word); when k Hebrew words share
one Greek word, the Greek word is **repeated on k rows**. Unmapped words get a
single row with empty Greek columns and `Move`=`none`. So row count ≥ base-word
count, and the file can be used as a straightforward Hebrew-word-ordered reading
of the LXX.

### `greek_main_to_hebrew.tsv` / `greek_main_to_hebrew.sqlite`

The exact mirror: LXX Greek word order as base (every Greek word of the main
stream, Books 1–39, appears), Hebrew columns as counterpart, same `Move`/`Conf`.

### The `Move` column

| Move | count | meaning |
|---|---|---|
| `M` | 376,483 | 1 Hebrew ↔ 1 Greek word pair (`אֳנִי→ναῦς`) |
| `JH3` | 501 | 3 consecutive Hebrew words → 1 Greek word (e.g. Dan 2:12 `מַשְׁרֹוקִיתָא קַתְרוֹס` + article → `τῆς`); the Greek word repeats on those Hebrew rows |
| `JH2` | 400 | 2 Hebrew → 1 Greek |
| `JG3` | 1,047 | 1 Hebrew word → 3 Greek words (e.g. `בֹּהֶן` → `τὰ ἄκρα τῶν`); the Hebrew word repeats on 3 rows |
| `JG2` | 198 | 1 Hebrew word → 2 Greek words |
| `ATT` | 26,430 | post-alignment attach repair: a standalone Greek pronoun attached to a Hebrew pronominal **suffix** word (Hebrew fuses "her/his/their/…", LXX writes it separately: Gen 2:24 `אָבִיו`→`father` (`M`) + `αὐτοῦ` (`ATT`)), or an orphan proper noun / reordered neighbour re-paired by the transliteration / gloss / swap repairs. Treat both rows as jointly owning the Hebrew word |
| `none` | — | no counterpart found (אֵת, Hebrew articles where LXX omits them, Greek article `ὁ`, LXX addenda…); Greek columns are empty |

### The `Conf` column (heuristic, not a probability)

| band | meaning |
|---|---|
| 80–97 | lexicon-backed `M` match — the Strong-pair is well-attested in the EM lexicon or glosses agree (266,287 pairs; bulk at 85/88) |
| 66–79 | `M` match with partial lexicon/gloss support (100,227 pairs) |
| 50–65 | intermediate joins/attachments (`JG3`/`JH3`, `ATT` repairs) |
| 38–54 | weak matches: no lexicon support, slot-similarity only, or empty split-article tokens |

For high-trust correspondences filter with `Conf >= 66` (`Conf >= 85` for the
most strictly lexicon-backed subset); treat 38–54 rows as suggestions.

### `stage2_strong_pairs.tsv`

The learned Strong-number correspondence model from the final EM pass —
`HStrong` (e.g. `H9002`), `GStrong`, `count` (co-occurrences in aligned pairs),
`lexWeight` (0–1, the lexicon weight used in scoring). `stage2_strong_pairs.tsv`
is a useful standalone Hebrew↔Greek lexicon for LXX studies.

### `stage1b_verse_pairs.tsv` / `.sqlite` (and `stage1b_alignment_groups.tsv`)

The authoritative verse-level link grid: `HebrewRef`↔`GreekRef` (`B:C:V`), the
`Link` source (`identity` = same label, `exception` from
`08_versification/resources_on_mapping/unbound_lxx_mapping_to_NRSV.csv`,
`nothing` = Hebrew verse with no LXX content, `only_G` = LXX-only verse) and
`Sim` (gloss-signature similarity 0–1 as a sanity indicator). This is the file
to use for any MT-verse ⇄ LXX-verse lookup — it resolves *all* relocation cases
(1 Samuel/1 Kings LXX insertions, Jeremiah renumbering, Psalms/Joel/Daniel
divergences, Esdras B ch.11–23 → Greek book 16).

### Intermediate `stage2_alignments.sqlite`

Raw aligner output if you need it: `pairs (HeWordID, GrWordID, MoveType, Score,
Conf, GroupId)`, `gaps (Side='H'|'G', WordID, GroupId, Word)` and `meta`
(pass statistics). The deliverables are derived from it by `stage3_emit.py`.

### Example SQL

```sql
-- all Greek words of one Hebrew verse (Hebrew grid coordinates)
SELECT HebrewWord, GreekWord, Move, Conf
FROM mapping
WHERE HebrewBook=1 AND HebrewChapter=1 AND HebrewVerse=1
ORDER BY HebrewWordID;

-- vocabulary correspondence, high-trust only
-- (after: ATTACH 'hebrew_to_greek_main.sqlite' AS m;
--         ATTACH '../morphology.sqlite' AS h;
--         ATTACH '../morphologyLXX.sqlite' AS g;)
SELECT h.Lexeme, g.Lexeme, COUNT(*) c
FROM m.mapping x
JOIN h.morphology h ON h.WordID = x.HebrewWordID
JOIN g.morphology g ON g.WordID = x.GreekWordID
WHERE x.Move='M' AND x.Conf>=82
GROUP BY h.Lexeme, g.Lexeme ORDER BY c DESC;

-- resolve where an MT verse's content sits in the LXX grid
SELECT GreekRef FROM stage1b_verse_pairs WHERE HebrewRef='24:32:14';
```

## Pipeline (rerunnable, deterministic)
1. `stage1_versification.py` — label-equality grid audit + report
   (`versification_report.md`);
2. `stage1b_pair_verses.py` — authoritative verse links: identity rule +
   `08_versification/resources_on_mapping/unbound_lxx_mapping_to_NRSV.csv`
   exceptions (nrsva=Hebrew side ← orig=Rahlfs side; `orig_is_null` = MT verse
   without LXX content; Rahlfs 15O ch.11–23 → Greek DB Book 16 with ch−10);
   gloss-signature similarity per link; connected components = alignment
   groups;
3. `stage2_align.py` — DP alignment (moves: match, joins up to 3 words each
   side, gaps) with 3-pass EM: a Strong-pair lexicon (H#### ⇄ G####) is
   rebuilt from matched pairs each pass, filtered by a category gate (no
   content↔function, no common-word↔proper-name correspondences). Each Hebrew
   verse aligns against just the Greek verse(s) its stage1b link names (not
   the whole verse group), so fused verses such as Rahlfs 3Kgdms 10:22
   (MT 10:22 + MT 9:15-22) align correctly regardless of divergent verse
   order. Clause-informed steering (v2 §9.3): the DP is biased (+0.45/−0.18)
   toward pairing words inside the Greek clause whose gloss tokens best match
   each Hebrew clause (ClauseID columns — see `../clause_segmentation/`).
   Proper-name handling (v2): cross-DB transliteration similarity (both DBs
   carry `Transliteration`) drives (a) pre-DP *locks* on certain name pairs
   (יִרְמְיָהוּ/Ιερεμιας, אִיּוֹב/Ιωβ), (b) mid-verse Greek capitals vs Hebrew
   common words/other names (Greek morphology has no name category), (c) a
   local reorder repair that lets the words around a locked name cross back
   (Job 1:1 שְׁמוֹ↔ὄνομα across the LXX 'whose name was Job' order). Post-DP
   repairs: ATT pronoun attachment (±2-word window), orphan proper-noun
   matching (gloss overlap or transliteration similarity), orphan content
   re-pairing. Outputs `stage2_alignments.sqlite` + strong-pair model.
4. `stage3_emit.py` — writes the four deliverables.
5. `stage4_verify.py` — automatic gates + top-gap composition + landmark
   checks (report: `stage4_verification_report.md`).
6. `v2_gold.py` — declarative regression harness: 73 hand-derived MUST /
   FORBIDDEN pairing rules from the audit batches (baseline 20 failures).
   Latest run: **69/73 rules pass**; the 4 residuals are semantic-gap cases
   (שָׂרוֹת→τυραννίδες, דָּבָר→λεχθέντα, נָכְזֶבֶת→ψευδὴς; plus one no-evidence
   positional pair הַנָּבִיא→τὰ ἔθνη) — see `v2_gold_result.txt`.

Env knobs: `ALIGN_PASSES` (default 3), `ALIGN_LIMIT` (smoke-test group cap —
do not use for final runs; uncovered verses are counted as gaps under limits).

Spot-audited by two-batch manual review of ~70 verse groups (see
`audit_rounds.md`): batch A 169/178 rows correct (95%); batch B 171/211 rows
before the fixes below — 1 Kgs 10:22, Deut 5:11, Isa 53:2, Jer 29:11, Job 1:1,
Jer 49:34 and Est 1:17/1:18 verified correct or much improved after.

## Accuracy snapshot (v2, 3-pass EM + clause steering + name locks)
- Hebrew words 1–39: 426,581 → 381,222 paired (89.4%); unmapped dominated by
  articles / waw / אֵת / prepositions — expected.
- Greek words (main, 1–39): 479,842 → 402,110 paired (83.8%); unmapped
  dominated by Greek articles (`ὁ`), particles, isolated pronouns, and LXX
  addenda in fused verses — expected for an LXX↔MT map.
- Move types: M 376,483; ATT 26,430; JG3 1,047; JH2 400; JH3 501; JG2 198.
- `Conf` ≥ 80: 266,287 pairs (65.7%); 66–79: 100,227; 50–65: 13,973; <50: 24,572.
- Gloss agreement 47%; order inversions within verse 1.3%.

## Known limitations (v2)
- Pure semantic correspondences with no lexical bridge (שָׂרוֹת 'court ladies'
  → τυραννίδες 'sovereignties'; נָכְזֶבֶת 'be found a liar' → ψευδὴς 'false')
  stay unmapped — they need a semantic lexicon (plan §9.1).
- Verse reorderings beyond the local-repair scope are still modelled as gaps;
  clause-level realignment (plan §9.4) is future work.
- The alternate LXX stream for the no-counterpart books (Bel Th, Susanna Th,
  Tobit S) is not mapped — there is no Hebrew Bel/Susanna/Tobit in
  `morphology.sqlite` to align against. See the alternate-stream section below.

## Alternate-stream mapping (books 6, 7, 27)

The three `Source='alternate'` recensions that have an MT counterpart are
mapped on their own (user request, 2026-12-13):

- **Book 6 — Joshua A** (Antiochian/A' text): survives only as fragments of
  ch. 15, 18, 19 (1,064 Greek words).
- **Book 7 — Judges A** (`κατὰ τοὺς ἑβδομήκοντα` B→A recension): 21 chapters,
  verse labels identical to MT (15,947 Greek words).
- **Book 27 — Daniel Th** (Theodotion): 12 chapters; ch. 3 contains the
  inserted Prayer of Azariah + Song of the Three (Greek vv. 91-97 region = MT
  3:24-30), and single-verse offsets in ch. 5/6 (10,453 Greek words).

Not mapped: **Bel Th (book 73), Susanna Th (book 75), Tobit S (book 88)** —
`morphology.sqlite` has no Hebrew counterpart for those books. They are
documented here as known no-counterpart gaps, deliberately not aligned.

Run the same pipeline with `ALT=1` (fresh EM, no reuse of the main-stream
lexicon), which never touches the main-stream files:

```
ALT=1 python3 stage1b_alt_pair_verses.py   # verse links  (written once)
ALT=1 python3 stage2_align.py              # EM alignment
ALT=1 python3 stage3_emit.py               # deliverables
```

Alternate deliverables / intermediates (all `-alternate` suffixed):

| File | Content |
|---|---|
| `stage1b_verse_pairs_alternate.sqlite/.tsv` + `stage1b_alignment_groups_alternate.tsv` | verse links: Judges 618 identity; Daniel 268 identity + 88 DP-aligned (Dan 3:26-30 ↔ 3:93-97, Dan 5, Dan 6:28↔6:29); Joshua A 95 aligned (the verses preserved in the A fragments of ch15/18/19); 564 Hebrew verses with no A-text (rest of Joshua) |
| `stage2_alignments_alternate.sqlite` | pairs/gaps (3-pass EM, fresh Strong-pair lexicon) |
| `stage2_strong_pairs_alternate.tsv`, `stage2_pass_stats_alternate.json` | lexicon model + pass stats |
| `hebrew_to_greek_alternate.tsv/.sqlite` | Hebrew (books 6/7/27 MT) word order base |
| `greek_alternate_to_hebrew.tsv/.sqlite` | alternate Greek word order base |

Coverage snapshot: Hebrew 36,683 words → 21,181 paired (57.7% — the Hebrew
Joshua MT chapters without any A-text are unmapped by design); Greek 27,464
words → 22,478 paired (81.9%); moves: M 20,969, ATT 1,472, joins 51; Conf ≥80
16,632 (73.5%). Word-level Greek gaps concentrate in Dan ch. 3 (1,281 — the
inserted prayers, which have no MT text by definition) and Dan ch. 2/4/6 plus
Judges (Judges A is more compact than MT in places). Order inversions 1.3% —
same as the main stream. Spot-checks (Judges 1:1, 21:25; Dan 1:1, 3:12; name
locks שַׁדְרָךְ→Σεδραχ, עֲבֵד־נְגוֹ→Αβδεναγω) align correctly.

- Confidence is heuristic (lexicon support + move type), not a probability.

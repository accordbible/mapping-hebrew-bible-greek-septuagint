# Stage 5 — Downstream integration (notes features)

How the verified LXX ↔ Hebrew mapping feeds the note types in
`25_ABT-LXX_enhancements/NOTES_FEATURE_PLAN.md`.

## Data produced by this pipeline
- `word_mapping/hebrew_to_greek_main.sqlite` + `greek_main_to_hebrew.sqlite`
  (`mapping` table + `meta`) — word-level links, both directions, with
  Move / Conf columns.
- `word_mapping/stage1b_verse_pairs.sqlite` (`verse_links`, `groups`,
  `greek_only`) — verse-level links incl. the Rahlfs⇄MT relocations.
- `word_mapping/stage2_strong_pairs.tsv` — H-Strong ⇄ G-Strong
  correspondence model (`count`, `lexWeight` per pair).
- `word_mapping/stage1b_verse_pairs.tsv` — human-browsable verse map.

## `D` notes (LXX–MT difference)
- Extraction: for each verse link, compare the word sequences via the
  mapping: Hebrew words with no Greek counterpart (Move='none' rows on the
  Hebrew base) = LXX omissions; Greek rows with empty Hebrew (Greek-only /
  DG gaps) = LXX additions; matched-but-unusual pairs surface renderings.
- Restrict to substantive cases: Hebrew groups of ≥2 unmapped content words
  adjacent, or Greek insertions of ≥2 content words, plus verse-link
  category (`nothing` / `exception`) zones.
- The `Move`+`Conf` fields let the note-writer agent know which alignments
  are certain so it never invents difference claims from wrong pairs.

## `G` notes (Greek study / lexical)
- Anchor candidates: any Greek word whose lexicon weight (see
  `stage2_strong_pairs.tsv` `lexWeight`) for its Hebrew partner is high and
  whose partner is a distinctive Hebrew term (rare Strong number).
- The H⇄G model answers "which Hebrew word does this Greek represent" for
  the whole OT — the backbone for lexical commentary.
- Word-anchored `G` notes (via `<en id="wl…">`) can be generated directly
  from `greek_main_to_hebrew.sqlite` lookups.

## `V` notes (textual variants)
- `verse_links` rows with `Link='exception'` (relocated/split verses) and
  `greek_only` / Hebrew-without-Greek verses are the verse set where
  edition-level commentary applies (Jeremiah oracles, Joel 4, Esther
  additions, Daniel Th, Psalms 9-10/114-115…).
- Cross-edition notes for the -a files (Joshua A / Judges A / Tobit S /
  Daniel Th) can reuse the identical machinery once the alternate stream is
  mapped (v1 deliberately excludes it).

## `F` notes (versification / order)
- `stage1b_verse_pairs.tsv` + `versification_report.md` are effectively the
  finished versification note dataset: every nontrivial MT↔LXX verse
  relationship is already explicit and auditable.

## Reruns
The whole chain is deterministic and re-runnable:
`stage1b_pair_verses.py` → `stage2_align.py` → `stage3_emit.py` →
`stage4_verify.py`. Editing an alignment decision = editing
`stage2_alignments.sqlite` (or the scoring constants) and re-running 3-4.

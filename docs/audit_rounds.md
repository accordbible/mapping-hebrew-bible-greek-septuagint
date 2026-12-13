# Word-mapping audit rounds (agent spot-audit of final mapping)

Each round: ~10 verse groups, every pair-row judged against glosses/morphology.

## Batch A — 178 rows, 169 OK (95%)

Flagged, all systemic, all fixed by aligner patches in stage2_align.py:

1. Split-token shifts — empty Hebrew "article" tokens (grid artefacts) stealing
   mappings and shifting neighbours (Gen 1:2, Deut 5:11)
   → one_score: content↔function penalty (-1.0), empty-token guard (-1.5 unless DET)
2. Missed ATTs — Hebrew-suffix pronouns (צַלְמֵנוּ, שְׁמוֹ) vs Greek possessives
   → ATT repair widened: ±2 Greek neighbour window, Hebrew ±1 fallback
3. Proper-name reorders within verse (Job 1:1 אִיּוֹב / Ιωβ)
   → orphan NAME repair: same group, both unmapped, overlapping gloss tokens

Confirmed-good structures: ATT pairs (Isa 7:14 שְׁמוֹ→ὄνομα+αὐτοῦ), 1-1 pairs,
article/particle handling, unbound-CSV exception verses (Jer 25:14, Joel).

## Batch B — 211 rows, 171 OK (81%)

Issues concentrate in word-order-restructured verses:

1. 1 Kings 10:22 whole-verse blackout (28 Hebrew words + their Greek
   counterparts all unmapped) → **stage1b bug**: `gr_links` (Greek-keyed) was
   probed with a Hebrew ref, returning Hebrew refs as fake targets; verses whose
   coordinates matched an exception-linked *Greek* verse were marked `nothing`.
   Fixed: removed the bogus branch. Heb 11:10:22/10:26 now identity-link and
   join the 3Kgdms relocation group (Rahlfs 10:22 = MT 10:22 + MT 9:15-22).
2. Esther 1:17-18 chain shift (~26/45 rows off-by-one/off-by-two): pronouns
   absorbing nouns, nouns absorbing LXX-addition slots. Known v1 limitation of
   the monotone DP when Greek restructures the clause; low confidence flags it.
3. Nehemiah 2:1 date-formula collapse (עֶשְׂרִים→βασιλεῖ, אַרְתַּחְשַׁסְתְּא→ἦν) —
   same class of chain shift; εἰκοστοῦ/Αρθασασθα left orphaned.
4. Scattered wrong ATTs where a Greek pronoun attaches to a neighbour's partner
   in reordered clauses (Jer 29:11 ὑμᾶς; Dan 12:1 σου instead of עַמֶּךָ).

Confirmed-good: Jer 25:15 (24/24, both ATT structures perfect), Dan 3:28
(39/40, all six ATT chains correct), Dan 12:1 (40/44), Neh 2:1 (24/27),
Prov 30:6 (9/10), and the Source='main' vs 'alternate' Dan 3:95 distinction.

Fixes applied after both batches:

1. stage1b: removed the bogus `gr_links[hv]` probe (Greek-keyed map probed
   with Hebrew refs) that unlinked Hebrew verses whose coordinates matched an
   exception-linked Greek verse — restored 1 Kgs 10:22 / 10:26 identity links
   into the 3Kgdms relocation group.
2. stage2: per-verse DP — each Hebrew verse aligns only against the Greek
   verses its stage1b link names. Result: 1 Kgs 10:22 (ships sentence) now
   pairs word-for-word (כִּי→ὅτι, אֳנִי→ναῦς, תַרְשִׁישׁ→Θαρσις, חִירָם→Χιραμ,
   שָׁלֹש שָׁנִים→τριῶν ἐτῶν, זָהָב→χρυσίου, כֶּסֶף→ἀργυρίου); Deut 5:11,
   Isa 53:2, Jer 29:11 (לָכֶם→ὑμῖν) and Est 1:17 (דְבַר→ῥήματα,
   מַלְכָּה→βασιλίσσης) verified fixed; final 410,793 pairs, 39,589 unmapped
   Hebrew (9.3%), 94,898 unmapped Greek (junk cross-matches removed).
   Dead end (tried, reverted): re-owning Greek pronouns absorbed by function
   words — global regression (−6.6k matches), so the Dan 12:1 σου / Jer 29:11
   ὑμᾶς mis-attachments remain flagged by low `Conf` only.

Round C (v2, 2026-12-13): gold-harness-driven iteration. `v2_gold.py` encodes
73 MUST/FORBIDDEN pairing rules from audits A+B; the pipeline was iterated
until the gold plateaued (baseline 20 failures → 69/73 passing):

1. Fix 1 — per-verse-link DP (stage2): each Hebrew verse aligns only against
   the Greek verses its stage1b link names; fused 3Kgdms 10:22 no longer
   chain-shifts across divergent verse order.
2. Fix 2 — orphan repairs moved BEFORE emission (an earlier regression had
   silently dropped repaired pairs).
3. Fix 3 — clause-informed steering (plan §9.3): DP bias +0.45/−0.18 toward
   the clause-matched Greek clause; bonus only applied to scores > 0 so it can
   no longer rescue garbage pairings. (Clause *partitioning* was tried first
   and rejected: −42k matches.)
4. Fix 4 — category gate on the EM lexicon (content↔function and
   common-word↔proper-name Strong pairs never enter the lexicon).
5. Fix 5 — Greek-aware proper-name logic: Greek morphology has no NAME
   category (names are N.*; mid-verse capitals ≈ names, 27,338/27,381), so
   previous Hebrew-NAME↔Greek-NOUN penalties were dead or harmful. Replaced
   by transliteration-similarity matching (both DBs carry `Transliteration`;
   measured gap: positives ≥0.47, noise ≤0.31, threshold 0.45).
6. Fix 6 — pre-DP transliteration locks for certain name pairs
   (יִרְמְיָהוּ↔Ιερεμιας, אִיּוֹב↔Ιωβ, מִיכָאֵל↔Μιχαηλ) + local reorder repair
   for neighbours crossing a locked anchor (Job 1:1 שְׁמוֹ↔ὄνομα).
7. Fix 7 — Hebrew pronoun categories (prps/prde/prin were falling into PART,
   which let the EM learn garbage like לֶהֶן↛ἀλλά), plus impossibility
   penalties shared by the M move and the joins (content↔pronoun −1.9,
   content↔function −1.6, pronoun/prep↔connective −1.8; a match must lose to
   deleting both words = 2·GAP = 1.2).
8. Fix 8 — M-move soft-delete cost raised to 2·GAP + ε so a hopeless match is
   never a cheaper "disposal" than honest deletion (root cause of the Job 1:1
   עוּץ↛ὄνοמα noise stealing the שְׁמוֹ slot).

Final v2 stats: 405,059 pairs; Hebrew coverage 89.4%, Greek 83.8%;
Conf≥80 65.7%; gold 69/73; stage4 gloss-agreement 47%, inversions 1.3%.
Residuals (4): pure semantic-gloss-gap MUSTs (שָׂרוֹת→τυραννίδες,
דָּבָר→λεχθέντα, נָכְזֶבֶת→ψευδὴς) and one no-evidence positional pair
(הַנָּבִיא→τὰ ἔθνη, Jer 49:34). Next lever: semantic lexicon (plan §9.1).

Round D (alternate stream, 2026-12-13)
------
Mapped the three alternate recensions with an MT counterpart (books 6 = Joshua
A, 7 = Judges A, 27 = Daniel Th) under `ALT=1` (fresh 3-pass EM, no reuse of
the main-text lexicon; Bel Th / Susanna Th / Tobit S have no Hebrew book in
morphology.sqlite and are deliberately left unmapped).  stage1b_alt_pair_verses
links verses per chapter (Dan 3:26-30 ↔ 3:93-97 Th-continuation, Dan 6:28 ↔
6:29 off-by-one, all preserved Joshua A verses).  All alternate outputs carry
an `-alternate` suffix; the main-stream deliverables were never rewritten.
Quality: Greek coverage 81.9%, Hebrew 57.7% (unmapped = Joshua MT chapters with
no A text), inversions 1.3%, Conf ≥ 80 73.5%; spot verses align correctly.

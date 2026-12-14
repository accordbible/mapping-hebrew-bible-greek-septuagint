#!/usr/bin/env python3
"""Gold set harness for the LXX<->Hebrew word mapping (plan §9.0).

Encodes the verdicts from the two manual audit batches (audit_rounds.md) as
declarative MUST-PAIR / FORBIDDEN-PAIR rules, and checks the emitted
hebrew_to_greek_main.sqlite against them. Text matching strips cantillation (all
combining marks) from Hebrew words and compares Greek words by exact text.

Usage: python3 -I v2_gold.py    (exit code 0 = all pass)
"""
import sqlite3, os, re, unicodedata, sys

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(HERE)

def bare(s):
    return "".join(c for c in unicodedata.normalize("NFD", s or "")
                   if unicodedata.category(c) != "Mn").replace("ְ", "")

# (book, chapter, verse) on the HEBREW grid; note Greek book for Jer/LXX uses
# the Rahlfs grid but this table is keyed by Hebrew refs only.
MUST = [
    # Gen 1:1 baseline
    (1, 1, 1, "ב", "ἐν"), (1, 1, 1, "ראשית", "ἀρχῇ"), (1, 1, 1, "ברא", "ἐποίησεν"),
    (1, 1, 1, "אלהים", "θε"), (1, 1, 1, "שמים", "οὐραν"), (1, 1, 1, "ארץ", "γῆν"),
    # 1 Kings 10:22 ships (the former whole-verse blackout)
    (11, 10, 22, "אני", "ναῦς"), (11, 10, 22, "תרשיש", "Θαρσις"),
    (11, 10, 22, "חירם", "Χιραμ"), (11, 10, 22, "שנים", "ἐτῶν"),
    (11, 10, 22, "זהב", "χρυσίου"), (11, 10, 22, "כסף", "ἀργυρίου"),
    # Jer 29:11 -> Gr 24:36:11
    (24, 29, 11, "חשב", "λογιοῦμαι"), (24, 29, 11, "מחשבות", "λογισμὸν"),
    (24, 29, 11, "שלום", "εἰρήνης"), (24, 29, 11, "לכם", "ὑμῖν"),
    (24, 29, 11, "תת", "δοῦναι"), (24, 29, 11, "עליכם", "ἐφ"),
    # Jer 49:34 -> Gr 24:25:14
    (24, 49, 34, "עילם", "Αιλαμ"), (24, 49, 34, "ירמיהו", "Ιερεμιας"),
    # Dan 12:1
    (27, 12, 1, "מיכאל", "Μιχαηλ"), (27, 12, 1, "עמך", "λαοῦ"),
    (27, 12, 1, "כתוב", "ἐγγεγραμμένος"), (27, 12, 1, "ספר", "βιβλίῳ"),
    (27, 12, 1, "צרה", "θλίψεως"), (27, 12, 1, "עת", "ἡμέρα"),
    # Neh 2:1 (2 Esdras 16:2:1) date formula — the v1 collapse
    (16, 2, 1, "ניסן", "Νισαν"), (16, 2, 1, "שנת", "ἔτους"),
    (16, 2, 1, "עשרים", "εἰκοστοῦ"), (16, 2, 1, "ארתחשסתא", "Αρθασασθα"),
    (16, 2, 1, "מלך", "βασιλεῖ"), (16, 2, 1, "יין", "οἶνος"), (16, 2, 1, "חדש", "μηνὶ"),
    # Est 1:17
    (17, 1, 17, "דבר", "ῥήματα"), (17, 1, 17, "מלכה", "βασιλίσσης"),
    (17, 1, 17, "אחשורוש", "Ἀρταξέρξῃ"), (17, 1, 17, "אמרם", "ἀκούσασαι"),
    # Est 1:18
    (17, 1, 18, "שרות", "τυραννίδες"), (17, 1, 18, "דבר", "λεχθέντα"),
    (17, 1, 18, "פרס", "Περσῶν"), (17, 1, 18, "מדי", "Μήδων"),
    (17, 1, 18, "שמעו", "ἀκούσασαι"),
    # Job 1:1 — the proper-name order swap
    (18, 1, 1, "איש", "ἄνθρωπ"), (18, 1, 1, "איוב", "Ιωβ"),
    (18, 1, 1, "שמו", "ὄνομα"),
    # Prov 30:6 orphan adjective
    (20, 30, 6, "נכזבת", "ψευδὴς"),
    # Ps 23:1-2ATT
    (19, 23, 1, "רעי", "ποιμαίνει"), (19, 23, 1, "אחסר", "ὑστερήσει"),
    # Isa 53:2
    (23, 53, 2, "שרש", "ῥίζα"), (23, 53, 2, "ציה", "διψώσῃ"),
    (23, 53, 2, "הדר", "δόξα"),
]

FORBID = [
    (1, 1, 2, "פני", "τῆς"),                     # Gen 1:2 face != the-of
    (5, 5, 11, "שוא", "οὐ"),                       # Deut 5:11 vanity != not
    (18, 1, 1, "איוב", "ᾧ"),                       # Job 1:1 name != relative pronoun
    (24, 29, 11, "נאם", "ὑμᾶς"),                   # oracles-of != you-pl
    (24, 29, 11, "אחרית", "ὑμῖν"),                 # future != to-you
    (24, 29, 11, "תקוה", "ταῦτα"),                 # hope != these
    (24, 49, 34, "דבר", "Ιερεμιας"),               # word != Jeremiah
    (24, 49, 34, "נביא", "ἔθνη"),                  # prophet != nations
    (17, 1, 17, "נשים", "βασιλίσσης"),             # women != queen
    (17, 1, 17, "פניו", "Ἀρταξέρξῃ"),              # his face != Artaxerxes
    (17, 1, 18, "היום", "τυραννίδες"),             # day != ladies
    (17, 1, 18, "זה", "λοιπαὶ"),                   # this != remaining
    (17, 1, 18, "תאמרנה", "τῶν"),                  # will-say != article
    (17, 1, 18, "שרי", "αὐτῆς"),                   # officials != her
    (17, 1, 18, "בזיון", "ἄνδρας"),                # contempt != husbands
    (17, 1, 18, "קצף", "αὐτῶν"),                   # anger != their
    (27, 3, 28, "להן", "ἀλλ"),                     # to-them != but
    (27, 12, 1, "וה", "σου"),                      # and != your
    (27, 12, 1, "היא", "πᾶς"),                     # that != all
    (27, 12, 1, "ימלט", "ὁ"),                      # escape != article
    (16, 2, 1, "עשרים", "βασιλεῖ"),                # twenty != king
    (16, 2, 1, "ארתחשסתא", "ἦν"),                  # Artaxerxes != was
]

def main():
    m = sqlite3.connect(os.path.join(BASE, "deliverables", "hebrew_to_greek_main.sqlite"))
    m.text_factory = lambda b: b.decode("utf-8", "replace")
    rows = m.execute("SELECT HebrewBook, HebrewChapter, HebrewVerse, HebrewWordID, HebrewWord, "
                     "GreekWordID, GreekWord, Move, Conf FROM mapping").fetchall()
    fails = []
    for (b, c, v, hw, gw) in MUST:
        cands = [r for r in rows if r[0] == b and r[1] == c and r[2] == v
                 and bare(r[4]) == hw and r[5] is not None and (r[6] or "").startswith(gw)]
        if not cands:
            fails.append(("MUST", b, c, v, hw, gw))
    for (b, c, v, hw, gw) in FORBID:
        cands = [r for r in rows if r[0] == b and r[1] == c and r[2] == v
                 and bare(r[4]) == hw and r[5] is not None and (r[6] or "").startswith(gw)]
        if cands:
            fails.append(("FORBID", b, c, v, hw, gw, cands[0][8]))
    if fails:
        print(f"gold set: {len(fails)} FAILURES of {len(MUST)+len(FORBID)} rules")
        for f in fails:
            print("  ", f)
        sys.exit(1)
    print(f"gold set: all {len(MUST)+len(FORBID)} rules pass")

if __name__ == "__main__":
    main()

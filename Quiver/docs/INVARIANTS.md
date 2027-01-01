# Invariants

What must stay true about this product, one row per claim, each bound to the holder that refuses a violation and graded by what its green is worth. The rulebook's section on the invariants ledger defines the columns and the five rungs; the docs audit holds that every holder is in the tree and prints every claim held by review alone on every run, and whether a claim is true stays with review.

| Claim | Held by | Rung |
| --- | --- | --- |
| A word spelled in the other variety in living prose is named on every run where codespell is installed. | `scripts/audit_inquiry.py` "en-GB_to_en-US" | advised |
| No tracked text file carries an invisible character, a generated file apart. | `scripts/audit_inquiry.py` "check_invisible" | impossible |
| No tracked text file holds a byte outside UTF-8, a generated file apart. | `scripts/audit_inquiry.py` "check_encoding" | impossible |
| No two tracked names differ in capitals alone, so the tree is the same on every system. | `scripts/audit_inquiry.py` "check_capitals" | impossible |
| A marker that defers work, or a model's leftover, in living prose is named on every run. | `scripts/audit_inquiry.py` "VOCABULARY" | advised |
| Every evidence pin in a claim names a commit in this history. | `scripts/audit_inquiry.py` "check_pins" | impossible |
| Evidence that moved past its pin or its last verification is named on every run. | `scripts/audit_inquiry.py` "evidence paths moved past" | advised |
| Every manifest names a style the stale-pin scan has paths for. | `scripts/audit_inquiry.py` "check_manifest_style" | impossible |
| Two claims quoting one figure at one pin quote one value. | `scripts/audit_inquiry.py` "check_figures" | impossible |
| Every claim still standing is linked from a question, and every question links a claim or says it has none. | `scripts/audit_inquiry.py` "check_questions" | impossible |
| A pass names its type, one the rulebook lists, and its chain ran that type's core, or the audit names the types whose core it did run. | `scripts/audit_inquiry.py` "check_review_core" | impossible |
| Every line of a pass's chain names a block the rulebook has and a state, and Scope, Checks and Fold ran in every chain. | `scripts/audit_inquiry.py` "check_review_chain" | impossible |
| A pass whose chain named seeds counts them against their keys in its Boundary, each a key Found names unless the line marks it mis-chosen, which Found never names, and where a string search ran, fixed, indexed and found never rise. | `scripts/audit_inquiry.py` "check_review_seeds" | impossible |
| A pass that extends another names the date it extends from, before the day the extended pass ran. | `scripts/audit_inquiry.py` "check_review_extension" | impossible |
| A pass whose chain looked for reviews names in its Boundary the review that already covers its slice, by key, or says none found. | `scripts/audit_inquiry.py` "check_review_nearest" | impossible |
| A pass whose chain followed citations counts each round, numbered from one, none entering more than it found and none following a round that entered nothing. | `scripts/audit_inquiry.py` "check_review_rounds" | impossible |
| A pass whose chain ran a quick search writes its queries, and every query a Boundary writes is as typed, with where it ran, the day and how many results were read. | `scripts/audit_inquiry.py` "check_review_queries" | impossible |
| A pass whose chain ran the screen links a screening log that exists, and the rows the log passed at the abstract stage are the funnel's screened count. | `scripts/audit_inquiry.py` "check_review_screening" | impossible |
| A funnel stands only in a pass whose chain ran a string search and a screen. | `scripts/audit_inquiry.py` "check_review_counts" | impossible |
| A boundary is called exhausted only by a chain that ran the systematic review's core whole and whose last round of citations entered nothing. | `scripts/audit_inquiry.py` "check_review_completeness" | impossible |
| A difference line of a novelty hunt names a work Found names, read in full or marked pending. | `scripts/audit_inquiry.py` "check_review_differences" | impossible |
| A fetch still pending names keys Found holds below full depth, and a second reader that ran links a log the screening folder holds. | `scripts/audit_inquiry.py` "check_review_handoffs" | impossible |
| A line a block owes stands alone at the margin of the Boundary, never as an item of a list. | `scripts/audit_inquiry.py` "check_review_margin" | impossible |
| The table of types in the guide of a pass and the audit's own table name the same types and the same cores. | `scripts/audit_inquiry.py` "check_path_menu" | impossible |
| A screening log added from the rule's arrival opens with the header, names a reason for every exclusion, and leaves a record unsure at the abstract stage alone. | `scripts/audit_inquiry.py` "check_screening_logs" | impossible |
| An arrow's suite never checks a claim, and the audit never reaches into an arrow. | review | review |
| Read evidence no pass took from the whole work is named on every run while a Supported claim rests on it. | `scripts/audit_inquiry.py` "advise_shallow_reads" | advised |
| A custom pass that runs the blocks another custom pass ran is named before it lands. | `scripts/audit_inquiry.py` "advise_custom_chains" | advised |
| A Supported claim resting on a work below the declared evidence floor is named on every run. | `scripts/audit_inquiry.py` "advise_standing" | advised |
| A key outside the form is named where it stands, a bullet of the bibliography that is no entry and bracketed text shaped like a key, in a living document always and in a record from the rule's arrival. | `scripts/audit_inquiry.py` "check_key_form" | impossible |
| A Supported claim resting on a work whose entry says retracted is named on every run, floor or none. | `scripts/audit_inquiry.py` "retracted since it was entered" | advised |
| A pass answers for retraction on its Checks line. | `scripts/audit_inquiry.py` "check_review_retraction" | impossible |
| A preprint unchecked for a published version for a season is named on every run. | `scripts/audit_inquiry.py` "advise_unchecked_preprints" | advised |
| An upstream entry carries no address, URL, email or absolute path, and no paragraph of one opens by saying what wrote it. | `scripts/audit_inquiry.py` "check_upstream_entry" | impossible |
| An aligned project keeps a record that names its commit, the files its style carries verbatim as the alignment left them, and its alignment within the horizon or postponed in writing by an entry that names the aligned commit. | `scripts/audit_inquiry.py` "check_alignment" | impossible |
| A project whose last commit carries its style's records carries its upstream file. | `scripts/audit_inquiry.py` "check_upstream_kept" | impossible |
| An edition below the snapshot holds no path the workshop withholds, and its silent version names nothing of the style. | `scripts/cut_edition.py` "prove_silent" | listed cases |
| A file stripped for an edition differs from its source in comments and docstrings alone. | `scripts/cut_edition.py` "prove_strips" | listed cases |
| A file that may be run and a symbolic link are still that in an edition committed as its cut says. | `scripts/cut_edition.py` "prove_kinds" | listed cases |
| A save moves no branch and changes neither the index nor a file of the tree it saves. | `scripts/save_work.py` "prove_untouched" | listed cases |
| A save's branch that another hand has moved is never moved again by the session that made it. | `scripts/save_work.py` "prove_other_hands" | listed cases |
| Work brought back on another machine is the work that was saved. | `scripts/save_work.py` "prove_brought_back" | listed cases |

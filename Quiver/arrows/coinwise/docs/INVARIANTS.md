# Invariants

What must stay true about this product, one row per claim, each bound to the holder that refuses a violation and graded by what its green is worth. The rulebook's section on the invariants ledger defines the columns and the five rungs; the docs audit holds that every holder is in the tree and prints every claim held by review alone on every run, and whether a claim is true stays with review.

| Claim | Held by | Rung |
| --- | --- | --- |
| A word spelled in the other variety in living prose is named on every run where codespell is installed. | `scripts/audit_docs.py` "en-GB_to_en-US" | advised |
| No tracked text file carries an invisible character, a generated file apart. | `scripts/audit_docs.py` "check_invisible" | impossible |
| No tracked text file holds a byte outside UTF-8, a generated file apart. | `scripts/audit_docs.py` "check_encoding" | impossible |
| No two tracked names differ in capitals alone, so the tree is the same on every system. | `scripts/audit_docs.py` "check_capitals" | impossible |
| No comment in the tree defers work with a marker. | `pyproject.toml` "FIX" | impossible |
| Dependencies point one way, from the facade through the services to the domain, never back. | `pyproject.toml` "The Dependency Rule points one way" | impossible |
| The two strategies agree on every amount that is not a tie. | `tests/src/coinwise/domain/rounding/test_strategies.py` "test_property_the_strategies_agree_on_every_amount_that_is_not_a_tie" | generated cases |
| Half even lands every tie on an even cent. | `tests/src/coinwise/domain/rounding/test_strategies.py` "test_property_half_even_lands_every_tie_on_an_even_cent" | generated cases |
| On the experiment's grid, half up drifts half a cent per tie while half even cancels. | `tests/src/coinwise/facade/experiment/test_drift.py` "test_half_up_drifts_half_a_cent_per_tie_while_half_even_cancels" | listed cases |
| No suite replaces a collaborator by patching a module's internals. | `scripts/audit_docs.py` "module mocking is banned" | impossible |
| An upstream entry carries no address, URL, email or absolute path, and no paragraph of one opens by saying what wrote it. | `scripts/audit_docs.py` "check_upstream_entry" | impossible |
| An aligned project keeps a record that names its commit, the files its style carries verbatim as the alignment left them, and its alignment within the horizon or postponed in writing by an entry that names the aligned commit. | `scripts/audit_docs.py` "check_alignment" | impossible |
| A project whose last commit carries its style's records carries its upstream file. | `scripts/audit_docs.py` "check_upstream_kept" | impossible |
| An edition below the snapshot holds no path the workshop withholds, and its silent version names nothing of the style. | `scripts/cut_edition.py` "prove_silent" | listed cases |
| A file stripped for an edition differs from its source in comments and docstrings alone. | `scripts/cut_edition.py` "prove_strips" | listed cases |
| A file that may be run and a symbolic link are still that in an edition committed as its cut says. | `scripts/cut_edition.py` "prove_kinds" | listed cases |
| A save moves no branch and changes neither the index nor a file of the tree it saves. | `scripts/save_work.py` "prove_untouched" | listed cases |
| A save's branch that another hand has moved is never moved again by the session that made it. | `scripts/save_work.py` "prove_other_hands" | listed cases |
| Work brought back on another machine is the work that was saved. | `scripts/save_work.py` "prove_brought_back" | listed cases |

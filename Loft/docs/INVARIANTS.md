# Invariants

What must stay true about this product, one row per claim, each bound to the holder that refuses a violation and graded by what its green is worth. The rulebook's section on the invariants ledger defines the columns and the five rungs; the docs audit holds that every holder is in the tree and prints every claim held by review alone on every run, and whether a claim is true stays with review. The rows below are about the bench and the tools around it. What must stay true about the design itself stands in `brief.toml`, where every requirement is a claim written with its numbers, the test it names is its holder, and the harness refuses a violation on every run.

| Claim | Held by | Rung |
| --- | --- | --- |
| A word spelled in the other variety in living prose is named on every run where codespell is installed. | `scripts/audit_docs.py` "en-GB_to_en-US" | advised |
| No tracked text file carries an invisible character, a generated file apart. | `scripts/audit_docs.py` "check_invisible" | impossible |
| No tracked text file holds a byte outside UTF-8, a generated file apart. | `scripts/audit_docs.py` "check_encoding" | impossible |
| No two tracked names differ in capitals alone, so the tree is the same on every system. | `scripts/audit_docs.py` "check_capitals" | impossible |
| No comment in the tree defers work with a marker. | `pyproject.toml` "FIX" | impossible |
| The domain and the services never import the facade, an adapter, or a design library. | `pyproject.toml` "The core stays inside the ports" | impossible |
| Importing the package loads no design tool. | `tests/src/loft/test_package.py` "test_importing_the_package_loads_no_design_tool" | listed cases |
| A measure crosses the facade boundary unchanged. | `tests/src/loft/facade/translators/test_domain_to_facade.py` "test_property_a_filter_report_carries_its_measures_without_loss" | generated cases |
| The cutoff read from a response is the frequency of its 3 dB fall, whatever the passband gain. | `tests/src/loft/domain/schemas/circuit/test_response.py` "test_property_the_cutoff_follows_the_corner_whatever_the_passband_gain" | generated cases |
| The drawn circuit and its tolerance corners reach the simulator in one request. | `tests/src/loft/services/measurement/test_filter_surveyor.py` "test_the_drawn_circuit_and_its_corners_go_to_the_simulator_in_one_request" | listed cases |
| Every number measured on the case is the one its dimensions give by hand. | `tests/src/loft/adapters/modelers/build123d/test_modeler.py` "test_the_volume_is_the_shell_and_four_pierced_posts" | listed cases |
| A missing simulator stops the filter's measures and not the case's. | `tests/src/loft/facade/bench/test_bench.py` "test_a_missing_simulator_stops_the_filter_s_measures_and_not_the_case_s" | listed cases |
| The files written for the maker are the same bytes on every cut of one design. | `tests/src/loft/adapters/modelers/build123d/test_modeler.py` "test_the_exported_files_are_the_same_bytes_on_every_cut" | listed cases |
| A number the bench reports is measured on what a tool built or simulated, never echoed from the parameters the tool was given. | review | review |
| Every requirement names one test under the design's checks, and every test there is named once. | `scripts/audit_design.py` "check_brief" | impossible |
| The design is tracked text alone, and nothing built from it is tracked. | `scripts/audit_design.py` "check_design" | impossible |
| A design check passes on its broken design only when a limit refuses the number. | `scripts/design_harness.py` "a test that cannot fail proves nothing" | impossible |
| A measured number with no accepted value, or one that moved from it, stops the suite. | `scripts/design_harness.py` "a change is stopped until it is accepted with a reason" | impossible |
| The ledger of accepted measures extends the one main holds, and every requirement's value lies inside its limits. | `scripts/audit_design.py` "check_measures" | impossible |
| A design check whose tool is missing or is another version reports not run, and fails where every tool is demanded. | `scripts/design_harness.py` "every tool was demanded" | impossible |
| Every tool a requirement's test runs is written down with its version, and no tool is written that no test runs. | `scripts/audit_design.py` "check_tools" | impossible |
| A package is cut only from a commit whose every requirement held as drawn and was refused on its break. | `scripts/cut_release.py` "prove_cut" | listed cases |
| A package that is no longer the one its manifest describes is not signed. | `scripts/cut_release.py` "prove_sign" | listed cases |
| A release record names its day, its commit, its package and the person who approved it. | `scripts/audit_design.py` "check_releases" | impossible |
| The name on a release record is a person's, given by that person. | review | review |
| In an aligned project the style's design tools stand as the alignment left them. | `scripts/audit_design.py` "check_freeze" | impossible |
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

# The Blocks That Find Works

This file writes the seven blocks by which a pass finds the works it reads, each with the line it leaves in the Boundary of the record. A reading runs none of them; a novelty check, a feasibility scan and a paper review are chained from them, and the systematic family adds the counted search of [METHOD.md](METHOD.md) to them. It follows [BLOCKS.md](BLOCKS.md) and is frozen with it: owned by the style, changed only inside the template, never edited in a project built from it. Read whole before a pass that finds works begins.

## Seeds

The seeds are the works known to be relevant before anything is searched, five to fifteen where the slice has them, from the question's decomposition, the earlier passes over the slice, the reference lists of the reviews found and the owner, each with the source it came from. They are where the citations block starts and what a string search is tested against, which is why a seed never comes from the search it will test. A seed is a relevant work, so the pass enters it and Found names it, at the depth this pass read it, which for a seed taken from the ledger and not opened again is abstract where the pass read an abstract of it and secondary where it read nothing, and the deeper read of an earlier pass stands in that pass's record, which this one does not lower; a seed that fails the pass's purpose once read in full was mis-chosen, its key is followed by `(mis-chosen)` in the seeds line, and Found does not name it. Fewer than five seeds is a finding about the slice and is written in the Boundary.

Seeds leaves `Seeds: N named` followed by the seeds' keys. The audit holds the line's presence, the count against the keys, every seed among the keys Found names and every mis-chosen seed outside them.

## Reviews

Existing reviews come first. The pass searches for the reviews, surveys and mapping studies that stand near the slice, with a review term added to the query or the index's own filter for review articles, enters each with the window it covered and the questions it answered, and writes what this pass adds to the nearest of them, a newer window, a different question, a different index or a different method, or that no review stands near the slice. A review that already answers the slice over a recent window is the finding, and the pass narrows its slice or extends that review rather than repeating it, because a pass that repeats a standing review is a pass nobody needed. The reviews found are read for the map they draw and kept aside, because their reference lists seed the citations block and the completeness check.

Reviews leaves `Nearest review: [key]` with the window that review covered and what this pass adds, or `Nearest review: none found`, and each search it ran is written in the Boundary as the quick search writes its queries. The audit holds the line's presence and shape, and whether the review named is the nearest stays with review.

## Citations

From a start set, the seeds in the first round and the works each round entered after it, the pass reads the reference lists backward and the citing works forward through an index that lists citations, and counts each round. A citation tracker that offers no export serves here as a tracker and never as a counted index, because it returns nothing a funnel can hold. The candidates of a round are judged the way the type judges, by Triage in a type that samples, and in the systematic family by the screen, against the criteria the strings' records met. The systematic review runs rounds until one adds nothing. A type that samples runs the rounds its purpose needs, one or two as a rule, and where the works citing a seed are more than it can read by title, it reads those a query written from the scope finds among them, writes that query in the Boundary as it writes any other, and counts as that seed's candidates the works the query found. The round lines show where it stopped.

Citations leaves `Round N: from N, candidates N, new N`, one line for each round, counting the works the round started from, the candidates their reference lists and citing works gave, and the works the round entered. The prose of the Boundary names the index that listed the citations. The rounds are numbered from one, no round enters more than it found, and a round that enters nothing is the last. The audit holds the lines' presence, their numbering and their counts.

## Quick search

A quick search is a few queries written for what the citations miss, the work of the last year or two, which nothing cites yet, the same idea in the words a neighboring field would use, and, where a claim says something is new, the exact combination the claim names. Each query runs where the slice's literature lives, an index or the open web, and the pass reads its top results by title and abstract, as many as it wrote down before reading, twenty as the default. A quick search counts nothing and tests no string, so no claim about how many works exist, and no claim that a boundary was exhausted, rests on one; it finds candidates and nothing more.

Quick search leaves `Query: <as typed> in <where> on YYYY-MM-DD, top N read`, one line for each query, giving the query exactly as it was typed, its quotation marks and operators included, then the index or engine it ran in with any filter set there, the day, and how many of its results the pass read. The audit holds the lines' presence where a quick search ran, and the shape of every query a Boundary writes, whichever block ran it.

## Triage

Triage sorts what the finding blocks turned up by the scope, into the core, the works nearest the claims or the question, the context, the works that belong on the map without bearing on a claim, and the rest, which is left out and not entered. A core work is read in full and a context work at abstract depth, so the depth beside a key in Found is its pile, and a core work no copy of which could be opened stands below full depth, at abstract where an abstract could be read and at secondary where none could, with its fetch handed to the owner. Triage keeps no log of the works it left out, which is what makes a sampled pass cheap and is why its findings are judgment; a pass that must show every decision runs the screen instead. Triage leaves no line of its own.

## Grey scan

Where the slice's evidence lives in documentation, code, standards or practitioner writing, the pass scans the grey literature beside the academic, with its sources and terms named before it runs, a stopping rule written in the Boundary, twenty consecutive results with nothing new or the first hundred, whichever comes first, as the default, and every source entered with its tier of standing and an archived copy named where the source can move.

Grey scan leaves `Grey stop:` followed by the stopping rule it ran under. The audit holds the line's presence.

## Novelty hunt

A novelty hunt serves one claim that something is new or better, and is designed to find the work that would falsify it. From the works nearest the claim, the pass follows the citations and runs the quick searches the claim's own words give, among them the exact combination the claim names, until it holds the claim's nearest neighbors, and it reads each neighbor in full. For each it writes one difference line, what the neighbor does and how the claim differs from it, or that the claim does not differ, which is the finding the hunt exists to make. A neighbor whose full text is still out carries the word pending on its line, and the claim waits on it. Every claim that something is new or better rests on a novelty hunt, and says no more than that nothing found within the hunt's boundary does it. Novelty hunt leaves the Differences section, which the rules for review records write.

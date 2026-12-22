# The tie rule's drift among prior work

Date: 2026-12-22
Path: paper review

## Slice

Extends [the pass of
2026-09-05](2026-09-05-tie-breaking-in-monetary-rounding.md) over the
tie-breaking line of question 1 from 2026-09-04, and reaches every year
before it as well, because that pass read three works in hand and
searched no index. It serves one claim, [claim 0009, Half even cancels
the drift that half up
accumulates](../claims/0009-half-even-cancels-the-drift-that-half-up-accumulates.md),
and places it among prior work. Under round half up a ledger's rounded
total drifts from its exact sum by half a cent for every tie, linearly
in the number of ties, while round half even leaves no drift where ties
fall evenly on odd and even cents.

## Chain

- Scope: ran by the agent, the slice and the claim above, approved by the owner before any block ran.
- Seeds: ran by the agent, six works the ledger held, approved by the owner with the claim.
- Reviews: ran by the agent, two searches for reviews and one for the cash-rounding strand.
- Citations: ran by the agent, two rounds through one index, backward and forward.
- Quick search: ran by the agent, five queries in the same index.
- Triage: ran by the agent, seven works to the core, eleven to the context, the rest left out.
- Fetch: ran by the agent, three core works opened, [goldberg1991] in a reprint, [arar2022] in its preprint and [schneeweiss2006] in a repository's copy.
- Fetch: handed to the owner, pending, [reiser1975], [schneeweiss2010], [olofsson2012] and [manchuri2026].
- Read: ran by the agent, three works whole and thirteen by their abstracts, and two more stand unread, known through other works.
- Novelty hunt: ran by the agent, seven neighbors of the one claim, three read in full and four pending.
- Checks: ran by the agent, every key resolves, each of the sixteen works that carries a DOI resolved at Crossref or DataCite on 2026-12-22 and compared by title, first author, year and venue, which set two years by the registry where the index gave another, the two works read in an earlier text entered with the edition read, none retracted in the registries or the index that day, and the publishers' pages not reached.
- Fold: ran by the agent, one read-evidence claim and one conjecture opened under question 1.

## Boundary

One index, OpenAlex, read without a key on 2026-12-22 through its
unstemmed search of titles and abstracts, over every year it holds
except where a query names one. The six seeds came from the ledger,
three that the question's own text cites and three that the passes over
question 3 entered. The same index listed the citations. Four seeds are
cited by more works than a pass reads by title, [goldberg1991] by 2,761,
[fowler2002] by 2,489, [ieee754-2019] by 773 and [higham1993] by 379, so
for those four the first round read the works the fourth query below
found among the ones citing each, 34 in all, and it read every work
citing [diaconis1979] and [chande2003] and every reference the index
lists for the six, which for [fowler2002] and [ieee754-2019] is none.
The second round read every reference and every citing work of five
works, the four the first round entered and a 2007 article on the
one-cent coin that the first round turned up and Triage then left out.
Of the queries below the first three are the search for reviews, the
third without a review term because the cash-rounding strand has words
of its own, the fourth is the scope query of the citations, and the
last five are the quick search. Each was written before its results
were read, with twenty results to be read of a quick query and fifteen
of a review search, and four returned fewer.
Nearest review: [goldberg1991], a survey of floating-point arithmetic to 1991 that states the drift of round up and its absence under round to even for a repeated addition; this pass adds the question it does not ask, the size of the drift in a total of amounts each rounded once, and the years since.
Seeds: 6 named, [goldberg1991], [ieee754-2019], [fowler2002], [chande2003], [higham1993], [diaconis1979]
Round 1: from 6, candidates 173, new 4
Round 2: from 5, candidates 91, new 4
Query: "rounding" AND (bias OR drift OR "round to even" OR "half even" OR ties) in OpenAlex titles and abstracts, unstemmed, review articles only on 2026-12-22, top 10 read
Query: (survey OR review) AND ("rounding error" OR "rounding errors" OR "rounding mode" OR "rounding modes") in OpenAlex titles and abstracts, unstemmed on 2026-12-22, top 15 read
Query: "cash rounding" OR "rounding tax" OR "price rounding" in OpenAlex titles and abstracts, unstemmed on 2026-12-22, top 15 read
Query: rounding AND (tie OR ties OR "half even" OR "half up" OR "round to even" OR "nearest even" OR bias OR biased OR unbiased OR drift) in OpenAlex titles and abstracts, unstemmed, among the works citing each of four seeds on 2026-12-22, top 34 read
Query: ("round half up" OR "round-half-up" OR "rounding half up") AND ("half even" OR "half-even" OR "round to even" OR "bankers rounding" OR "banker's rounding") in OpenAlex titles and abstracts, unstemmed on 2026-12-22, top 2 read
Query: ("convergent rounding" OR "unbiased rounding" OR "round half to even" OR "bankers rounding" OR "banker's rounding") AND (bias OR drift) in OpenAlex titles and abstracts, unstemmed on 2026-12-22, top 6 read
Query: rounding AND (invoice OR invoices OR ledger OR billing OR payroll OR accounting) AND (bias OR drift OR cumulative OR accumulate OR accumulated OR accumulation) in OpenAlex titles and abstracts, unstemmed on 2026-12-22, top 20 read
Query: ("rounding bias" OR "rounding drift" OR "rounding error" OR "rounding errors") AND (monetary OR currency OR financial OR money OR payment OR payments) in OpenAlex titles and abstracts, unstemmed, published from 2025-01-01 on 2026-12-22, top 20 read
Query: rounding AND (ties OR "tie-breaking" OR "tie breaking" OR "half-cent" OR "half cent" OR "half a cent") AND (monetary OR currency OR price OR prices OR cents OR money OR financial) in OpenAlex titles and abstracts, unstemmed on 2026-12-22, top 19 read

## Found

| Key | Depth | Pile | Theme |
| --- | --- | --- | --- |
| [goldberg1991] | full | core | floating point |
| [reiser1975] | secondary | core | floating point |
| [arar2022] | full | core | accumulated bias |
| [schneeweiss2006] | full | core | rounded data |
| [schneeweiss2010] | secondary | core | rounded data |
| [olofsson2012] | abstract | core | rounded data |
| [manchuri2026] | abstract | core | money |
| [ieee754-2019] | abstract | context | floating point |
| [higham1993] | abstract | context | floating point |
| [villalbamoreno2018] | abstract | context | floating point |
| [croci2022] | abstract | context | accumulated bias |
| [arar2026] | abstract | context | accumulated bias |
| [spiteri2023] | abstract | context | accumulated bias |
| [diaconis1979] | abstract | context | rounded data |
| [fowler2002] | abstract | context | money |
| [cowlishaw2003] | abstract | context | money |
| [lombra2001] | abstract | context | money |
| [chande2003] | abstract | context | money |

## Differences

- [goldberg1991]: states, after Reiser and Knuth, that a number to which a quantity is added and taken away again and again stands still under round to even, and shows one that drifts under round up by a unit of its last place at each step. The claim differs in the computation and in the measure. Its amounts are many, each rounded once and summed exactly, and its drift is counted by the tie, half a cent for each, where the survey gives no rate for a sum.
- [reiser1975]: the source of that theorem, known here through the survey alone, with an erratum the index lists; what it says of a sum is unread, and its full text is pending.
- [arar2022]: shows for a running sum in binary floating point that a rounding mode whose error keeps one sign accumulates it across the additions, gives the bias of one stochastic mode in closed form, and measures a bias under round to nearest that grows with the number of additions. The claim differs in the cause. That bias comes from the same fraction cut at every addition, with no tie at issue and one tie rule run, and the claim's comes from ties alone, on decimal amounts each rounded once, under two tie rules compared.
- [schneeweiss2006]: reviews what rounding does to the moments of continuous data, finds the mean of the rounded values approximately the mean of the unrounded, sets the tie aside in one parenthesis, and means by asymmetric rounding unequal intervals around neighboring grid points, with no implications for the expected value. The claim differs in the data. Its amounts sit on a grid ten times finer than the cent, so a tie has a frequency, and the mean error under half up is half a cent times that frequency, which a continuous model puts at zero.
- [schneeweiss2010]: the published form of that review, four years later and under a title that promises new results, known here through the report alone; pending.
- [olofsson2012]: by its abstract, rounds 18,831 measured values under both tie rules and counts the diagnoses that change; whether it measures a drift of a mean or of a sum is not in the abstract, and its full text is pending.
- [manchuri2026]: by its abstract, names rounding drift between the scales at which a banking system holds money and reports a framework that cuts cumulative monetary drift on a synthetic workload; whether it sizes the drift by tie rule is not in the abstract, and its full text is pending.

## Changed

[Claim 0022, Three works show the drift, not its size in a rounded
total](../claims/0022-three-works-show-the-drift-not-its-size-in-a-rounded-total.md)
opened as Supported on the three works read in full.

[Claim 0023, No work found sizes the tie rule's drift in a rounded
total](../claims/0023-no-work-found-sizes-the-tie-rule-s-drift-in-a-rounded-total.md)
opened as a conjecture, offered as judgment within this pass's boundary,
and it waits on the four works handed to the owner.

Question 1 gained both in its decomposition. The literature is thin
where the claim stands. Two rounds over 264 candidates and eight queries
over 107 results gave seven neighbors, of which one names money, and
that one appeared in 2026.

## Left out

Every index but one, and every licensed index, so a work OpenAlex does
not hold, or holds without an abstract, is outside the boundary. No
string search ran and nothing was screened, so the pass counts no works
and its findings are judgment.

The grey literature. No grey scan ran, and the claim's direction is
stated in documentation the ledger already holds, [oracle2023] as [claim
0010, Two runtimes default to opposite tie
rules](../claims/0010-two-runtimes-default-to-opposite-tie-rules.md)
quotes it, and in a textbook chapter the first quick query returned. A
manual, a standard's rationale or a textbook that states the half unit
for every tie would answer the conjecture, and a pass with a grey scan
extends here.

Four full texts, handed to the owner and queued in the state file.
[reiser1975] and the erratum the index lists for it, in the same journal
and year, which the publisher's site refused to a scripted reader.
[schneeweiss2010], whose publisher's page asked for a sign-in.
[olofsson2012], whose publisher offers an open copy and refused it to a
scripted reader. [manchuri2026], of which the index lists no open copy.
A reading pass that extends this one reads them and settles the
conjecture.

Works Triage left out that a later pass over this line could open. A
2007 article by Whaples on the one-cent coin in the Eastern Economic
Journal, followed in the second round, of which the index holds no
abstract. A 1975 note by Keir in Information Processing Letters that
cites Reiser and Knuth, on whether the stable rounding rule should
depend on the radix, of which the index holds no abstract. Kahan's
survey of error analysis, which the second review search returned under
1971 and the survey cites under 1972. Knuth's second volume, which the
survey cites and the index lists among the references of [higham1993].
A 2026 working paper by Nagabathula on payroll arithmetic, of which the
index holds no abstract.

Three searches run first through the same index's stemmed search were
withdrawn, fifteen results each, because stemming matched rounds,
roundness and round tables beside rounding; the first three queries
above, rewritten for the unstemmed field, took their place.

Two verifications need a person. The publishers' pages were not reached,
so the check for a retraction or a correction notice stands on the
registries and the index alone. The published text of [arar2022] was not
compared with the preprint read.

Cost: one session of the agent, with no separate token accounting; 392 titles by eye, three works whole, 90 pages in their paged editions, and 17 lookups at the registries. Of the owner, two approvals before the pass and four papers to bring after it.

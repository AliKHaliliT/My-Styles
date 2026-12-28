# 0165. Stop a selftest at the first proof that fails, where asked

Status: Accepted
Date: 2026-12-27

## Context

An audit's selftest runs every proof and names every rule that did not
fire, which is what a person wants of it. The family's tool that breaks
an audit one point at a time wants less. It asks of each break whether
the proofs notice it, and one proof that fails has answered. The
selftest went on all the same through every proof that was left, and it
is asked once for each break, thousands of times in one run of the tool.

## Evidence

Measured on 2026-12-27, on Linux. In each audit one number was moved by
one, the words a living document may hold, and its selftest was run as
it stands and stopped at the first proof that fails. The docs audit's
took 6.8 seconds and takes 0.8, the host's 8.8 and 1.7, the client's 5.7
and 1.2.

The tool was run over two twentieths of the docs audit's breaks, 199 of
them in sixteen copies side by side, as it stood and then with the word.
It took 244 seconds and takes 128. Its whole run with the word, 1,985
breaks, took 780 seconds, caught the same 1,832 and passed the same 153,
each still on its line of the ledger.

Most breaks are noticed by a proof that costs little. In the host's
selftest, which takes nine seconds, the proofs that together cost the
first six tenths of a second notice two breaks in three.

## Options considered

- The tool ending the selftest itself, once it prints a rule that did
  not fire. Refused, because a proof that is cut off leaves its plants
  in the tree and its repositories in the temporary folder, and the tool
  would take one line of an audit's words for its verdict.
- Asking a break only of the proofs its rule belongs to. Refused,
  because which proof notices a break is what the tool is there to find,
  and a proof of one rule often notices another's.
- Stopping at the first failure always. Refused, because a person who
  broke two rules wants both named.

## Decision

The selftest takes the word --first beside --selftest. Asked with it, no
proof runs after one that failed or that git kept from planting. A proof
always ends whole, so its plants leave the tree as they always did, and
the last lines and the exit status are the ones the counts call for.
Where no proof fails every proof runs, so a clean end says what it says
without the word.

The list of proofs stands in the order of what each costs, the cheapest
first, so the first that fails is found soon. A proof of the selftest's
own holds the word, over proofs it makes for that. The guide names the
word beside the selftest's command.

## Consequences

A person can ask for the word to see the first failure at once. A gate
does not, since it wants every failure named. A new proof joins the list
where its cost puts it.

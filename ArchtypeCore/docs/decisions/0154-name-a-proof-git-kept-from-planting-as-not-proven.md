# 0154. Name a proof git kept from planting as not proven

Status: Accepted
Date: 2026-12-01

## Context

The selftest proves each rule of the docs audit against a planted
defect. A plant the tracked-tree checks must see enters git's index by
intent-to-add, and the stale-branch proof plants a branch at main's tip.
Each of those writes went through the helper that reads git, which
answers a failed call with an empty string and keeps neither the exit
status nor what git said, and no proof looked at the answer. So where
git refused the write, the proof ran the audit over a plant git never
held and reported that the rule did not fire. A project built from the
host style reported it, having run its selftest where writes to git
were withheld and been told that ten rules do not work. A check may
never imply more than it decides, and a line that names a rule as
broken is a claim about that rule.

## Evidence

Run on 2026-12-01 at 6695269 on the package seat, whose audit this style
carries byte for byte, with a lock file standing on git's index and on
the planted branch's name, which makes git refuse both writes. The
selftest named 23 rules as not working, each a rule whose plant never
reached the index or the refs, and the two proofs that expect silence
from a tracked plant passed with nothing planted. With the change, the
same run named nine proofs as not proven, each with git's exit status
and its words, called no rule broken, exited with a failure and left
the tree as it found it.

## Options considered

- Counting a refused plant as a skip and letting the command pass.
  Refused, because a selftest that planted nothing in git has proven
  none of the tracked-tree rules, and a clean exit would say it had.
- Asking git after every plant whether the path entered the index.
  Refused, because git's exit status is its own answer to that, and a
  second question per plant costs a process each at a desk where a
  process is the cost. One round trip proves the helper against the
  audit's own reading of the tracked tree. A plant git accepts and the
  audit cannot see reopens it.
- Locking git's index inside the selftest to prove a refusal. Refused,
  because a selftest killed while the lock stands leaves the project
  unable to write its index. The proof points this process's index at a
  folder that does not exist, which git refuses the same way and which
  ends with the process.
- Reading every error a proof raises as not proven. Refused, because a
  failed file write already stops the command with its own trace, and a
  wider net would hide a defect in a proof.

## Decision

Every git write a proof stands on goes through one helper that keeps
the call, git's exit status and git's own words. A refused plant stops
its proof, and the selftest names the proof as not proven with that
refusal, counts it apart from the rules that did not fire, and never
calls its rule broken. A plant is made inside its own cleanup, so a
refused one leaves no file behind, and a cleanup takes back only what
the run made, so a proof never removes a branch or an index entry it
did not plant. A take-back git refuses is kept and named as still
planted when the proofs end. The selftest says that every rule fires,
and exits clean, only when no rule is broken, no proof is unproven and
nothing is still planted. A call a proof makes in a repository of its
own making stops it the same way. The helper that reads git lost its
list of write commands, since no write goes through it now. The form is
a typed stop a proof cannot read past, the strongest one here, since
the mistake was a returned value nobody had to look at. Six proofs hold
it, one of which runs every index-planting proof with the index out of
reach and one of which takes the planted branch's name first. Forty-one
breaks, each one point, each failed a proof in the package seat's copy
of the audit, which this one matches byte for byte.

## Consequences

A selftest run where git writes are withheld says so in git's words and
fails without accusing a rule, and a run that cannot restore what it
planted says what is left. Two selftests run side by side in one
repository collide on the planted branch, and are now told so in git's
words where one of them used to report a broken rule. A new proof that
plants in the index joins the list the index proof runs, by name, since
nothing finds it otherwise.

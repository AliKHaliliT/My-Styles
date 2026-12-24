# 0157. Name a proof that nothing runs

Status: Accepted
Date: 2026-12-24

## Context

A selftest proves each rule of its audit by a planted defect and runs
the proofs it keeps on a list. A proof taken off that list, or whose
line of the list is commented away, is still defined and is never run,
and the selftest still closes by saying every rule fires. Nothing in the
gate reads a function that nobody calls, in the Python tools or in the
client's scripts, so a rule could lose its proof in silence. Three
selftests keep such a list, the docs audit's, the host audit's and the
client audit's, each with fifty proofs or more on it.

## Evidence

Run on 2026-12-24 at 9fd3254. The client seat's lint was run over its
selftest with one proof taken off the list, and it passed, since the
linter holds the scripts to the three shape limits alone. No proof was
found left out in any of the three files. Some functions named as proofs
stand on no list, four in the docs audit, eight in the host's and four
in the client's, and each of them is called by a proof that is on the
list or is a helper that takes arguments.

With this change each of the three selftests, run with one proof taken
off its list, names that proof and fails. Twenty-three breaks, each one
point, eight in the docs audit, eight in the host's and seven in the
client's, were each caught, by the proof of the check or by the check
itself run over the file.

## Options considered

- Turning on the linter's rule for a name never used, over the client's
  scripts. Refused here, because the Python tools have no such rule to
  turn on, and one check written the same way in the three selftests
  says the same thing in each.
- Building the list from the names, so that every function named as a
  proof runs. Refused, because the list is the order the proofs run in,
  some proofs are called by others, and some names are helpers that take
  arguments, which a list built from names would run bare.
- Stopping the selftest before any proof runs when one is left out.
  Refused, because the other proofs' verdicts are worth having from the
  same run, and the count at the close already fails the command.
- The same check in the tools whose selftests keep no list, the edition
  tool, the release tool, the design audit and the family's and the
  treasury's audits. Left out, because each calls between two and seven
  proofs by name in one function, where a call taken out is seen at a
  glance.

## Decision

Each of the three selftests reads its own file once its proofs have run,
and names every function at the top of the file whose name marks it as a
proof and that no list holds and no function calls. Each one so named is
counted with the rules that did not fire, so the selftest fails. A
comment is not a use, so a proof whose line of the list is commented
away is named as well. One proof in each selftest holds the check on a
source of its own making, with one proof on the list, one called by that
proof, one defined inside that proof and one left out. The Python
selftests read the file's syntax tree, and the client's reads its text
with the lines that are comments taken out.

## Consequences

A proof cannot leave a list in silence, in the template or in a project
that carries these files. The proof of the check is itself named if it
is taken off the list. The check is one statement at the close of each
selftest, and if that statement is taken out nothing says so, which is
where this ends.

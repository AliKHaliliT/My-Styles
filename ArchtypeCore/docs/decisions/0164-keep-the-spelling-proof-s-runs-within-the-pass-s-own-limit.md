# 0164. Keep the spelling proof's runs within the pass's own limit

Status: Accepted
Date: 2026-12-23

## Context

The spelling pass hands its tool the files git tracks by name, a run of
paths at a time, and a run holds at most 7,000 characters, a limit set
to stay under the shortest command line a system the family runs on
allows. The selftest proved the pass's reach twice, once at that limit
and once with the paths cut at half their length, so that a short tree
is still cut in two and its last run is read like its first. Half of a
long tree's paths is longer than the pass's own limit, so on such a tree
the proof handed the tool a run the pass itself never makes.

## Evidence

Run on 2026-12-23 at 02a0df8 at a Windows desk, on a copy of the server
seat's tree grown to 2,728 source files, whose spelling pass reads 2,756
paths of 114,157 characters. The proof's second cut was at 57,104
characters, half the paths' length with its own plants among them, and
the system refused to start a run that long, with its error for a name
too long. The selftest ended there after 164 seconds with a trace and no
verdict. Windows starts no program whose command line passes 32,767
characters, and the hosted runner's Linux takes one many times that
long, so the same selftest passes there.

In the family's own trees the spelling pass reads between 876 and 6,731
characters of paths, one run at the pass's limit, so the half was always
the shorter and the defect never showed. With this change the selftest
passes on the grown tree, in 151 seconds, and on the five trees that
carry these audits.

Seven breaks, each one point, were run against the proof on the server
seat's tree, the package seat's and the host's. Six failed it on each
tree. The seventh, the proof cutting at the old half again, changes
nothing on a tree that short, and on the grown tree the pass itself
refuses the run.

## Options considered

- Cutting the half at the pass's limit and running both cuts anyway.
  Refused, because on a long tree the two are then the same cut, and the
  tool reads the whole tree twice for one answer.
- Raising the pass's limit to what this desk allows. Refused, because
  the limit is the shortest command line a system the family runs on
  allows, and it was the proof that broke it and not the pass.
- Catching the system's refusal in the proof and naming the proof as
  skipped. Refused, because a run the pass never makes proves nothing of
  the pass on any system.

## Decision

The proof of the pass's reach cuts the paths at the pass's own limit,
and at half their length as well only where that half is shorter than
the limit. The pass refuses a limit past its own, so no proof can hand
the tool a longer run again. One proof joins the selftest, of both cuts
on a short tree, of the one cut on a tree whose half reaches the limit,
and of the refusal. The change stands in the docs audit that the
package, server and design seats and the arrow carry, and in the host's
audit, which held the same lines. The client seat's selftest proves its
runs through a stand-in for the tool, at the pass's own limit, and was
left as it is.

## Consequences

The selftest ends with a verdict at a Windows desk whatever the tree's
size, and on a long tree the tool reads the tree once for this proof
where it read it twice.

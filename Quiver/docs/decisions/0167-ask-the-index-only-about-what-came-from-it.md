# 0167. Ask the index only about what came from it

Status: Accepted
Date: 2027-01-01

## Context

The dependency audit looks packages up on the public index by their
names, and it read them from the lists the install step reads. Such a
list can name a package that came from somewhere else, a folder of the
same repository or a repository of its own. Its name then left on every
run, and an unrelated package published under that name would have
answered with its own advisories. A project built from the server style
installs an engine from a folder beside it and found this.

## Evidence

Run on 2027-01-01 with pip-audit 2.10.1, over a made-up package in a
sibling folder that the requirements install by an editable line. The
tool reported it as not found on PyPI, with its option `--skip-editable`
and without it, so it had asked.

pip writes a file named `direct_url.json` beside the metadata of a
package it did not take from an index. With one package installed in
place from a folder, one installed as a copy from another and one from
the index, the list of packages without that file held the third and pip
itself. Python also reads metadata from the folder it starts in, where a
build can leave some, and a name left there joined the list until Python
was started with `-P`.

Read this way, the server style's environment gives 61 packages and the
tool needs under three seconds, since every version is known and nothing
is resolved. The design style's gives 73, and the one advisory known
there is still found.

## Options considered

- Leaving out the lines of the requirements that open with `-e` or `-r`,
  as the reporting project did. Refused, because the development
  requirements read the runtime ones by such a line, which would leave
  every runtime package out, and because what the folder's package
  itself installs would be audited nowhere.
- The tool's own option for editable packages. Refused, because it asks
  the index all the same when it reads a list.
- The client style's audit. Left as it is, because npm leaves a package
  linked from a folder out of what it asks, read in its source on the
  same day.

## Decision

The audit step lists the packages the install step put in place and
leaves out each one that wrote down an origin of its own. Each is asked
about at the version installed, and nothing is resolved or installed for
it. The step is one text in every workflow that installs a Python
project. The host's own step, which audits the one tool its gate
installs, stays as it is.

## Consequences

No name of a package kept in a folder or a repository leaves by this
step. What such a package installs from the index is audited with the
rest. A package from a private index is not told apart, because pip
writes down no origin for it, and a project that uses one names it in
its own step.

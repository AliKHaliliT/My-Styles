# 0169. Carry the run mark and symbolic links into an edition

Status: Accepted
Date: 2026-12-28

## Context

Git keeps two things of a file beside its bytes, the mark that it may be
run and whether it is a symbolic link. The edition tool read the bytes
of every tracked file from the last commit and wrote each as a plain
file, so an edition held neither, and nothing the tool printed said so.
A project built from this family tracks a script that a person starts by
opening it from a file manager. macOS opens such a script only where it
carries the mark, so it started from a clone of the project and not from
an edition of it.

## Evidence

Run on 2026-12-28 at 3cd65a1. On Linux the Python tool and the client
seat's each cut a snapshot of a small project. A script tracked with the
mark came out without it, and starting it ended in "Permission denied".
A symbolic link came out as a text file that held the path it had led
to. A submodule was left out. Neither tool said a word of any of the
three.

Setting the mark as the file is written does not carry it everywhere. On
Windows a script given the mark that way was added to a new repository
without it, because the system keeps none. `git update-index --chmod=+x`
set it there and `--cacheinfo` did the same for a symbolic link, and
both stood after a second edition was added over the first.

With the change, a project was cut at each tier and each cut added to a
repository of its own, on Linux, where the files carry their kind, and
on Windows, by the commands the cut printed. On both the snapshot's
repository held each path with the mode and the object the commit holds
for it, two submodules apart. The hand-made and the bare tier held the
kinds as well where the inner project still carried the tool as it was
before, and where it was a client cut by the client seat's tool.

The code this change wrote or touched was broken one point at a time on
Linux. Of 211 breaks of the Python tool the proofs catch 182, and of 274
of the client seat's they catch 228. Those that pass were read one by
one. They change nothing an edition holds, or they need what no proof
has, as a tab in a path is, or they lie in lines this change did not
write, the advice on a license and the words of the report among them.

## Options considered

- Setting the mark and nothing more. Refused, because an owner who
  publishes from Windows would lose every mark again and hear of it from
  whoever could not start the script.
- Letting git write the files, by an archive or a checkout. Refused,
  because below the snapshot the tool rewrites part of what it carries,
  and because git writes the same plain files on Windows.
- Committing the edition from the tool. Refused, because publishing is
  the owner's, and the tool commits nothing.
- Refusing a project that tracks a symbolic link. Refused, because a
  snapshot carries every tracked file as it stands, and such a link is
  as much the product's as a file is.
- Making symbolic links on Windows where the machine allows it. Refused,
  because it takes a privilege, and one project would then cut two
  editions by whose desk it was.
- Carrying a submodule as the commit it stands for. Left out, because an
  edition is the files of one repository and no project of the family
  tracks a submodule. It reopens when one that does is published.

## Decision

The tool reads the kind of each path with the path itself, from git's
index. A file that may be run is written with the mark, given to whoever
may read the file, and a symbolic link is written as one. A file from
the overlay is taken as it stands there, in this project and in one kept
inside it. The outermost cut gives the kinds, so a project kept inside
hands its files over plain and its tool may be an older one.

Where a file is left plain because the system keeps no mark or makes no
link, the cut prints the git command that sets its kind, to be run at
the edition's root once its files are added. Whether a mark was kept is
read from the disk after the write and not from the name of the system,
because a folder shared from one system into another can drop the mark
or show it on every file.

The bytes of a symbolic link are a path, so nothing rewrites them. Below
the snapshot one that leads to nothing in the edition refuses the cut,
as an image the edition cannot show does. A submodule the project does
not withhold is named as left out.

## Consequences

What starts from a clone starts from an edition. An owner on Windows who
passes over the printed commands publishes plain files as before, since
the tool never sees the commit. A project with a symbolic link into a
withheld path finds its next cut refused until it withholds the link or
keeps a file in its place.

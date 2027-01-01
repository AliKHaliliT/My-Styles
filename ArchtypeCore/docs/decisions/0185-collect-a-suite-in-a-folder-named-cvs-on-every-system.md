# 0185. Collect a suite in a folder named cvs on every system

Status: Accepted
Date: 2027-01-01

## Context

pytest passes over some folders by name as it looks for suites, and its
default list names `CVS`, the folder an old version control system
keeps. It compares names as the system compares those of files, so on
Windows a folder named `cvs` is passed over with every suite in it.
Suites mirror the source tree here, and a product can have a unit by
that name. A project built from the server style has one. Its suites ran
on Windows for the first time with those cases missing, and the run was
green.

## Evidence

Run on 2027-01-01 at e7199c1 on Windows, with pytest 9.2.0 and the
configuration of the server and the package styles. Of suites in folders
named `cvs`, `build`, `dist`, `venv`, `_darcs` and one with a plain
name, the plain one alone was collected, and nothing said so. With the
list written out without `CVS` the suite in `cvs` was collected too.

## Options considered

- An empty list. Refused, because the runner would then walk into
  environments and build output.
- Taking `build`, `dist` and `venv` off the list as well. Refused,
  because the ignore file leaves folders by those names out of the
  repository on every system, so a suite in one is never tracked.
- A suite that holds every folder of suites against the list, as the
  reporting project has. Left out, because it would guard one name here.
  It reopens when another name is passed over unseen.

## Decision

The test configuration names the folders the runner passes over, which
are its own default ones without `CVS`.

## Consequences

A run on Windows collects what a run on Linux does. A name the runner
adds to its default list later does not arrive here by itself, and
whoever moves the runner to a new version compares the two. Nothing in
the gate reads the list, so keeping it is review's.

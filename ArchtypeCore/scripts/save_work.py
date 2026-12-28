"""Save this session's unfinished work where it outlives the machine, and bring it back.

The machine a session works on can vanish between two messages, as a hosted sandbox does once it has stood idle and
is reclaimed. What was never pushed goes with it, while the conversation that speaks of it comes back. A save is a
snapshot of the whole tree, pushed to a branch of its own under `save/`. The branch the work is on, the index and the
files stay as they were, so nothing of a save reaches main and a landing is what it was.

    python scripts/save_work.py                    how this tree stands against its last save
    python scripts/save_work.py "NOTE"             save the work, the note saying what is done and what comes next
    python scripts/save_work.py --resume BRANCH    bring back a save of this session's own, and go on saving to it
    python scripts/save_work.py --take BRANCH      bring back another's save, which is left where it stands
    python scripts/save_work.py --list             every save the remote holds, the oldest first
    python scripts/save_work.py --drop             take this tree's own saves off the remote, once the work has landed
    python scripts/save_work.py --selftest

A save holds what git tracks or would track. What the ignore file covers stays behind, an environment and a key file
among them, and so does whatever was only running. A save is a push, so it is as public as the repository is.
"""

import io
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

USAGE = """usage: python scripts/save_work.py ["NOTE" | --resume BRANCH | --take BRANCH | --list | --drop]
  NOTE says what is done and what comes next, for whoever brings the work back
  with no words at all, how this tree stands against its last save"""

SAVES = "save/"
# Where this working tree keeps the tip of each save it made or resumed. Refs under this name are the working tree's
# own and no other tree of the repository sees them, so a save found here is this session's to go on with.
OWN = "refs/worktree/saves/"
# The last line of a save's message, which names the branch the work was on and is what makes a commit a save.
ORIGIN = "Saved-From: "
NO_BRANCH = "no branch"
# An untracked file past this size stays behind, because a host refuses a push that holds a file of a hundred
# megabytes, and the refusal would keep everything else from being saved.
LARGE = 50_000_000
# Names a key, a password or a private note goes by. The ignore file covers them where it is kept as the baseline has
# it, and where it is not, a save must not be what publishes one.
PRIVATE = re.compile(r"(?:^|/)(?:\.env(?:\.(?!example$|sample$|template$)[^/]*)?|LOCAL\.md|credentials\.json|id_(?:rsa|dsa|ecdsa|ed25519)[^/]*|[^/]*\.(?:pem|key|p12|pfx|kdbx))$")
# What bringing work back cannot bring, told every time.
BEHIND = "what the ignore file covers did not come back, and a gate that passed before the pause judged another tree; set up and run it again"
# A workflow's triggers, from the line that opens them to the next one at the margin, and among them what stands under a
# push, which is where its filters are.
TRIGGERS = re.compile(r"^[\"']?on[\"']?:.*(?:\n(?:[ -].*)?)*", re.MULTILINE)
PUSHED = re.compile(r"(?P<depth> *)push:.*(?:\n(?:(?P=depth) .*)?)*")
NARROWED = re.compile(r"(?:branches|tags|tags-ignore):|save/")
# What says which repository a git call is about. A run started from a git hook or from a tool with an index of its
# own carries these, and a save is always about the tree this file stands in.
LOCATING = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_PREFIX")


type Say = Callable[[str], None]


class RefusedError(Exception):
    """What git or this tool will not do, in the words the run ends with."""


def surroundings(given: Mapping[str, str], index: Path | None) -> dict[str, str]:
    """What a git call of this tool is run among: what the run was given, without what names another repository, in the language the tool reads and with nobody asked for a password, so a remote that wants one refuses and never waits."""
    kept = {name: value for name, value in given.items() if name not in LOCATING}
    return kept | {"GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"} | ({} if index is None else {"GIT_INDEX_FILE": str(index)})


def git(top: Path, *args: str, data: bytes = b"", index: Path | None = None) -> bytes:
    """What git answers in one tree, in bytes; a refusal ends the run in git's own words."""
    env = surroundings(os.environ, index)
    # The arguments are this script's own words, a branch the caller named and what git itself answered.
    done = subprocess.run(["git", *args], cwd=top, env=env, input=data, capture_output=True, check=False)  # noqa: S603, S607
    if done.returncode != 0:
        said = " ".join(done.stderr.decode("utf-8", "replace").split())
        raise RefusedError(f"git {args[0]} was refused: {said or f'status {done.returncode}'}")
    return done.stdout


def ask(top: Path, *args: str, index: Path | None = None) -> str:
    """One answer of git's as text, without the line break that ends it."""
    return git(top, *args, index=index).decode("utf-8", "replace").strip()


def tried(top: Path, *args: str) -> str:
    """One answer of git's as text, empty where git has none."""
    try:
        return ask(top, *args)
    except RefusedError:
        return ""


def untracked(top: Path, limit: int) -> tuple[list[bytes], list[str]]:
    """The files git does not track and would, those a save takes and those that stay behind, each of these with the reason."""
    taken: list[bytes] = []
    left: list[str] = []
    for raw in filter(None, git(top, "ls-files", "--others", "--exclude-standard", "-z").split(b"\0")):
        name, size = raw.decode("utf-8", "replace"), (top / os.fsdecode(raw)).lstat().st_size
        if name.endswith("/"):
            left.append(f"{name}, a repository of its own")
        elif PRIVATE.search(name):
            left.append(f"{name}, named as a key or a private note is")
        elif size > limit:
            left.append(f"{name}, {size // 1_000_000} MB")
        else:
            taken.append(raw)
    return taken, left


def elsewhere(top: Path) -> list[str]:
    """The unfinished work that lies in no file of this tree and so in no save of it: a merge half done, what was put away in the stash, and commits of other branches that no remote holds."""
    found = ["the merge under way, whose files are saved as they stand"] if tried(top, "rev-parse", "--verify", "MERGE_HEAD") else []
    stashed = len(tried(top, "stash", "list").splitlines())
    if stashed:
        found.append(f"the stash, {stashed} deep")
    unpushed = int(ask(top, "rev-list", "--count", "--branches", "--not", "--remotes", "HEAD"))
    if unpushed:
        found.append(f"{unpushed} commit(s) of other branches here that no remote holds")
    return found


def snapshot(top: Path, limit: int = LARGE) -> tuple[str, list[str]]:
    """The tree git would make of the whole working tree, and what stays out of it. It is made through a copy of the index, so the session's own index is never written."""
    taken, left = untracked(top, limit)
    with tempfile.TemporaryDirectory(prefix="save-") as scratch:
        index, own = Path(scratch) / "index", top / ask(top, "rev-parse", "--git-path", "index")
        if own.exists():
            shutil.copyfile(own, index)
        git(top, "-c", "core.safecrlf=false", "add", "--update", index=index)
        if taken:
            git(top, "--literal-pathspecs", "-c", "core.safecrlf=false", "add", "--pathspec-from-file=-", "--pathspec-file-nul", data=b"\0".join(taken), index=index)
        return ask(top, "write-tree", index=index), left + elsewhere(top)


def origin_of(top: Path, commit: str) -> str:
    """The branch a save was made from, or nothing where the commit is no save."""
    last = tried(top, "log", "-1", "--format=%B", commit).split("\n")[-1]
    return last.removeprefix(ORIGIN) if last.startswith(ORIGIN) else ""


def base_of(top: Path, commit: str) -> str:
    """The commit the work stood on when it was saved, the last of a save's parents, the one before it being the save it follows."""
    return ask(top, "log", "-1", "--format=%P", commit).split()[-1]


def own_saves(top: Path) -> dict[str, str]:
    """Each save this working tree made or resumed, by its branch, with the commit last pushed or to be pushed, the newest last."""
    listed = ask(top, "for-each-ref", "--sort=committerdate", "--format=%(refname) %(objectname)", OWN)
    return {name.removeprefix(OWN): commit for name, commit in (line.split() for line in listed.split("\n") if line)}


def own_save(top: Path, branch: str) -> tuple[str, str]:
    """The save this working tree goes on with for a branch and the commit it stands at, or two empty words."""
    mine = [(name, commit) for name, commit in own_saves(top).items() if origin_of(top, commit) == branch]
    return mine[-1] if mine else ("", "")


def fresh_name(branch: str) -> str:
    """A save's name for a branch, ended by six characters drawn by lot, so two sessions on one task never meet on one branch."""
    words = re.sub(r"[^A-Za-z0-9_]+", "-", branch).strip("-")[:48].strip("-")
    return f"{SAVES}{words or 'work'}-{secrets.token_hex(3)}"


def remote_of(top: Path) -> str:
    """The remote a save goes to, origin where there is one, or nothing in a repository that names none."""
    names = ask(top, "remote").split()
    return "origin" if "origin" in names else next(iter(names), "")


def keep(top: Path, note: str, branch: str, tree: str, last: str) -> str:
    """The commit of this save, which follows the last one and the commit the work stands on; the last one itself where nothing has changed since."""
    head, message = ask(top, "rev-parse", "HEAD"), f"{note.strip()}\n\n{ORIGIN}{branch}"
    if last and (ask(top, "rev-parse", f"{last}^{{tree}}"), base_of(top, last), ask(top, "log", "-1", "--format=%B", last)) == (tree, head, message):
        return last
    # A machine just set up may not know whose work it does, and git makes no commit for nobody.
    who = [] if tried(top, "var", "GIT_COMMITTER_IDENT") else ["-c", "user.name=save", "-c", "user.email=save@invalid"]
    follows = [word for parent in (last, head) if parent for word in ("-p", parent)]
    return ask(top, *who, "commit-tree", tree, *follows, "-m", message)


def push(top: Path, remote: str, commit: str, name: str) -> bool:
    """Whether the remote took the save. It says no where the branch holds something this save does not follow, which another hand put there, and any other refusal ends the run."""
    try:
        git(top, "push", "--no-follow-tags", remote, f"{commit}:refs/heads/{name}")
    except RefusedError as refused:
        if "[rejected]" in str(refused):
            return False
        raise RefusedError(f"the save stands on this disk alone, since {refused}") from refused
    return True


def settle(say: Say, top: Path, remote: str, commit: str, name: str, branch: str) -> str:
    """Put a save on its branch, or on a new one where another hand has moved that branch, and give the name it stands under. It is kept here before it is pushed, so a push that fails loses nothing and the next save follows it."""
    git(top, "update-ref", OWN + name, commit)
    if not remote:
        raise RefusedError("the save stands on this disk alone, since this repository names no remote")
    if push(top, remote, commit, name):
        return name
    say(f"{name} was moved by another hand and is left as it stands; this save goes to a branch of its own")
    git(top, "update-ref", "-d", OWN + name)
    return settle(say, top, remote, commit, fresh_name(branch), branch)


def held_by_remote(top: Path, remote: str, tree: str) -> bool:
    """Whether nothing here would be lost with the machine, the tree standing as its last commit left it and a branch of the remote holding that commit. A save is no such branch, since it is dropped with the work it was made for, and the remote is asked where its branches stand, since what this repository remembers of them may be old."""
    if tree != ask(top, "rev-parse", "HEAD^{tree}"):
        return False
    known = ask(top, "for-each-ref", "--contains", "HEAD", "--format=%(objectname) refs/heads/%(refname:lstrip=3)", f"refs/remotes/{remote}/").split("\n")
    stands = {" ".join(line.split()) for line in tried(top, "ls-remote", "--heads", remote).split("\n") if f"refs/heads/{SAVES}" not in line}
    return any(line in stands for line in known if line)


def woken(top: Path) -> list[str]:
    """The workflows a save sets running, each one that listens to a push, names no branch or tag it is for and does not leave the saves out. They are read as they are usually written, so this advises and refuses nothing."""
    found = []
    for path in sorted((top / ".github/workflows").glob("*")):
        if path.suffix in (".yml", ".yaml") and path.is_file():
            text = re.sub(r"(?<=\s)#.*", "", path.read_text(encoding="utf-8", errors="replace"))
            triggers = said.group() if (said := TRIGGERS.search(text)) else ""
            push = under.group() if (under := PUSHED.search(triggers)) else ""
            if re.search(r"\bpush\b", triggers) and not NARROWED.search(push):
                found.append(f".github/workflows/{path.name}")
    return found


def save(say: Say, top: Path, note: str, limit: int = LARGE) -> int:
    """Save the work as it stands, on this session's save for the branch or on a new one, and say where."""
    if not tried(top, "rev-parse", "--verify", "HEAD"):
        raise RefusedError("this repository holds no commit yet, so there is nothing a save could stand on; make the first one")
    branch, remote = ask(top, "branch", "--show-current") or NO_BRANCH, remote_of(top)
    tree, left = snapshot(top, limit)
    for path in left:
        say(f"left out: {path}")
    name, last = own_save(top, branch)
    if not name and held_by_remote(top, remote, tree):
        say("nothing to save: the tree stands as its last commit left it, and the remote holds that commit")
        return 0
    commit = keep(top, note, branch, tree, last)
    name = settle(say, top, remote, commit, name or fresh_name(branch), branch)
    changed = len([line for line in ask(top, "diff", "--name-only", "HEAD", commit).split("\n") if line])
    say(f"saved: {name} at {commit[:7]}, {changed} file(s) beyond the commit {ask(top, 'rev-parse', '--short=7', 'HEAD')} on {branch}")
    for path in woken(top):
        say(f"advice: every save sets {path} running, since it listens to every push; leave {SAVES}** out of it, as the style's own workflow does")
    return 0


def free_name(top: Path, stem: str) -> str:
    """The first name beside a branch's own that no branch here has."""
    name, count = f"{stem}-restored", 1
    while tried(top, "rev-parse", "--verify", f"refs/heads/{name}"):
        count += 1
        name = f"{stem}-restored-{count}"
    return name


def place(top: Path, branch: str, base: str) -> str:
    """Put this tree on the branch the work was on, at the commit it stood on, and give the branch's name. A branch that holds anything else is left alone, and the work goes to a new one beside it."""
    # The name comes out of a commit another hand may have made, so git is asked whether a branch can carry it.
    wanted = tried(top, "check-ref-format", "--branch", branch)
    here = tried(top, "rev-parse", "--verify", f"refs/heads/{wanted}")
    fits = wanted and (not here or tried(top, "merge-base", here, base) == here)
    name = wanted if fits else free_name(top, wanted or "work")
    git(top, "switch", "--force-create", name, base)
    return name


def bring_back(say: Say, top: Path, name: str, mine: bool) -> int:
    """Bring a save's work back into this tree as changes no commit holds, on the commit it stood on, and say what did not come with it."""
    remote = remote_of(top)
    if not remote:
        raise RefusedError("this repository names no remote, so no save can be brought from one")
    if ask(top, "status", "--porcelain"):
        raise RefusedError("this tree holds changes of its own, which bringing work back would write over; save them or commit them first")
    git(top, "fetch", remote)
    git(top, "fetch", remote, f"refs/heads/{name}")
    tip = ask(top, "rev-parse", "FETCH_HEAD")
    branch = origin_of(top, tip)
    if not branch:
        raise RefusedError(f"{name} is no save; --list names the ones the remote holds")
    base = base_of(top, tip)
    placed = place(top, branch, base)
    git(top, "read-tree", "--reset", "-u", tip)
    git(top, "reset")
    if mine:
        git(top, "update-ref", OWN + name, tip)
    say(f"brought back: {name} at {tip[:7]}, on {placed} at {base[:7]}")
    say("\n".join(f"  {line}" for line in ask(top, "log", "-1", "--format=%B", tip).split("\n")[:-1] if line))
    moved = tried(top, "rev-list", "--count", f"{base}..{remote}/HEAD")
    if moved not in ("", "0"):
        say(f"the remote's main line holds {moved} commit(s) this work does not stand on")
    say(BEHIND)
    if not mine:
        say(f"{name} is left as it stands, and the next save goes to a branch of its own")
    return 0


def standing(say: Say, top: Path) -> int:
    """Say how this tree stands against its last save, the first question of a session that comes back."""
    branch = ask(top, "branch", "--show-current") or NO_BRANCH
    name, last = own_save(top, branch)
    if not name:
        say(f"no save of {branch} was made or resumed in this working tree; --list names the ones the remote holds")
        return 0
    tree, left = snapshot(top)
    changed = [line for line in ask(top, "diff", "--name-only", last, tree).split("\n") if line]
    if ask(top, "rev-parse", "HEAD") != base_of(top, last):
        changed.append("the commit the work stands on")
    say(f"last saved: {name} at {last[:7]}, {ask(top, 'log', '-1', '--format=%cr', last)}: {ask(top, 'log', '-1', '--format=%s', last)}")
    say("the work stands as it was saved" if not changed else f"changed since: {', '.join(changed[:8])}{f' and {len(changed) - 8} more' if len(changed) > 8 else ''}")
    for path in left:
        say(f"left out: {path}")
    return 0


def listed(say: Say, top: Path) -> int:
    """Name every save the remote holds, the oldest first, with who made it and what it says."""
    remote = remote_of(top)
    if not remote:
        raise RefusedError("this repository names no remote, so there is no save to list")
    git(top, "fetch", "--prune", remote, f"+refs/heads/{SAVES}*:refs/remotes/{remote}/{SAVES}*")
    lines = ask(top, "for-each-ref", "--sort=committerdate", "--format=%(refname:lstrip=3), %(committerdate:relative) by %(authorname): %(contents:subject)", f"refs/remotes/{remote}/{SAVES}")
    say(lines or "the remote holds no save")
    return 0


def drop(say: Say, top: Path) -> int:
    """Take each save this working tree made or resumed off the remote, once its work has landed, and name the ones the remote will not delete, which are then the owner's to delete."""
    remote, mine = remote_of(top), own_saves(top)
    for name in mine:
        said = "dropped"
        if remote and ask(top, "ls-remote", "--heads", remote, f"refs/heads/{name}"):
            try:
                git(top, "push", remote, "--delete", f"refs/heads/{name}")
            except RefusedError as refused:
                said = f"still on the remote, for the owner to delete, since {refused}"
        git(top, "update-ref", "-d", OWN + name)
        say(f"{name}: {said}")
    if not mine:
        say("this working tree holds no save of its own")
    return 0


def speak_utf8() -> None:
    """Make what this run prints UTF-8 whatever the machine's own encoding, so a line that quotes the tree is never one the console cannot carry."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def act(top: Path, words: list[str]) -> int:
    """Do what the words ask in one tree, or say how the tool is used."""
    match words:
        case []:
            return standing(print, top)
        case ["--list"]:
            return listed(print, top)
        case ["--drop"]:
            return drop(print, top)
        case ["--resume" | "--take" as how, name] if name.startswith(SAVES):
            return bring_back(print, top, name, how == "--resume")
        case [note] if note.strip() and not note.startswith("--"):
            return save(print, top, note)
        case _:
            print(USAGE)
            return 2


def main() -> int:
    """Save, bring back, list or drop, or prove the tool."""
    speak_utf8()
    words = sys.argv[1:]
    if words == ["--selftest"]:
        return selftest()
    try:
        return act(Path(ask(ROOT, "rev-parse", "--show-toplevel")), words)
    except RefusedError as refused:
        print(refused)
        return 1


# The selftest's own ground: a remote, the machine a session works on, and whatever machines and people a proof adds.
KEPT = {"README.md": "# Planted\n", "src/one.py": "ONE = 1\n", "src/two.py": "TWO = 2\n", ".gitignore": "built/\n.worktrees/\n"}


@dataclass
class World:
    """One proof's ground, a folder that holds a bare remote and a clone of it on a branch with one commit of its own."""

    home: Path

    @property
    def remote(self) -> Path:
        """The bare repository every machine of the proof was cloned from."""
        return self.home / "remote.git"

    def clone(self, name: str, *how: str) -> Path:
        """A machine that has just been set up from the remote, asked as a remote is, since a clone of a plain path holds the whole history whatever it is told."""
        git(self.home, "clone", "--quiet", "--config", "core.autocrlf=false", *how, self.remote.as_uri(), name)
        for key, value in (("user.name", name), ("user.email", f"{name}@example.invalid"), ("commit.gpgsign", "false")):
            git(self.home / name, "config", key, value)
        return self.home / name

    def saves(self) -> dict[str, str]:
        """Each save the remote holds, with the commit it stands at."""
        listed = ask(self.remote, "for-each-ref", "--format=%(refname:lstrip=2) %(objectname)", f"refs/heads/{SAVES}")
        return {line.split()[0]: line.split()[1] for line in listed.split("\n") if line}


def write(root: Path, files: dict[str, str]) -> None:
    """Files written into a tree with the line endings given."""
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_bytes(text.encode())


def world(home: Path, more: Mapping[str, str] | None = None) -> tuple[World, Path]:
    """A proof's ground and the machine its session works on, with a commit of its own on a branch, a file changed, one new, one gone and one the ignore file covers; the files given beside these stand in the first commit."""
    home.mkdir()
    ground = World(home)
    git(home, "init", "--quiet", "--bare", "--initial-branch=main", str(ground.remote))
    first = ground.clone("first")
    write(first, KEPT | dict(more or {}))
    git(first, "switch", "--quiet", "--create", "main")
    git(first, "add", "--all")
    git(first, "commit", "--quiet", "--message", "planted start")
    git(first, "push", "--quiet", "--set-upstream", "origin", "main")
    git(first, "remote", "set-head", "origin", "main")
    git(first, "switch", "--quiet", "--create", "change/one")
    write(first, {"src/one.py": "ONE = 11\n"})
    git(first, "commit", "--quiet", "--all", "--message", "a commit of the change")
    write(first, {"src/two.py": "TWO = 22\n", "src/three four.py": "NEW = 3\n", "built/out.txt": "ignored\n"})
    (first / "README.md").unlink()
    git(first, "add", "src/two.py")
    return ground, first


def told(act: Callable[[Say], int]) -> tuple[int, str]:
    """What one act ended with and what it said, a refusal counted as the command counts it."""
    said: list[str] = []
    try:
        code = act(said.append)
    except RefusedError as refused:
        said.append(str(refused))
        code = 1
    return code, "\n".join(said)


def work_of(root: Path) -> tuple[str, str, dict[str, bytes]]:
    """The work a tree holds, its commit, what git calls changed whether staged or not, and every file git tracks or would."""
    paths = [path for path in ask(root, "ls-files", "--cached", "--others", "--exclude-standard").split("\n") if (root / path.strip('"')).is_file()]
    changed = "\n".join(sorted(f"{line[:2].replace(' ', '').replace('?', 'A')} {line[3:]}" for line in git(root, "--no-optional-locks", "status", "--porcelain", "--untracked-files=all").decode().split("\n") if line))
    return ask(root, "rev-parse", "HEAD"), changed, {path: (root / path.strip('"')).read_bytes() for path in paths}


def expect(holds: bool, what: str, said: str = "") -> int:
    """One failure counted and named with what was said, or none."""
    if not holds:
        print(f"WRONG: {what}{f'; it said {said.strip()[-300:]!r}' if said else ''}")
    return 0 if holds else 1


def prove_untouched(home: Path) -> int:
    """A save leaves the branch, every other branch, the index and each file as they stood, and the remote then holds one branch more and no tag, and on it the whole work, a changed file, a new one, one gone and the commit under them, without the file the ignore file covers."""
    ground, first = world(home)
    # A tag on the work, in a repository told to push its tags along, stays where it is.
    git(first, "tag", "--annotate", "--message", "planted", "planted-tag")
    git(first, "config", "push.followTags", "true")

    def stood() -> tuple[str, str, bytes, tuple[str, str, dict[str, bytes]]]:
        return ask(first, "for-each-ref", "refs/heads"), ask(first, "symbolic-ref", "HEAD"), (first / ".git/index").read_bytes(), work_of(first)

    before = stood()
    code, said = told(lambda say: save(say, first, "One file is changed.\n\nNext: the rest."))
    after = stood()
    failures = expect(code == 0 and before == after, "a save moved a branch, the index or a file", said)
    held = ground.saves()
    name, tip = next(iter(held.items()), ("", "main"))
    failures += expect(name.startswith("save/change-one-") and ask(ground.remote, "for-each-ref", "--format=%(refname)").split("\n") == ["refs/heads/main", f"refs/heads/{name}"], "the save is not one branch of its own on the remote, named for the work's, and nothing beside it", said)
    failures += expect(said == f"saved: {name} at {tip[:7]}, 3 file(s) beyond the commit {before[3][0][:7]} on change/one", "the save does not say where it stands and what it holds beyond the commit under it", said)
    files = ask(ground.remote, "ls-tree", "-r", "--name-only", tip).split("\n")
    failures += expect(files == [".gitignore", "src/one.py", "src/three four.py", "src/two.py"], f"the save holds {files}")
    failures += expect(ask(ground.remote, "show", f"{tip}:src/two.py") == "TWO = 22" and ask(ground.remote, "rev-parse", f"{tip}^1") == before[3][0], "the save does not hold the changed file, or does not stand on the work's own commit")
    return failures + expect(ask(ground.remote, "log", "-1", "--format=%B", tip) == "One file is changed.\n\nNext: the rest.\n\nSaved-From: change/one", "the save's message is not the note and the branch it was made from")


def prove_followed(home: Path) -> int:
    """A second save follows the first on the same branch, one asked again with nothing changed makes no commit, a new note alone makes one, and so does the same note over other work or over the same work once it is committed, and another branch goes to a save of its own, the first being no safe place for its commits."""
    ground, first = world(home)
    # A second remote, whose name comes before the first's, is asked nothing.
    git(first, "remote", "add", "another", str(home / "nowhere.git"))
    told(lambda say: save(say, first, "first"))
    name, one = next(iter(ground.saves().items()))
    write(first, {"src/two.py": "TWO = 222\n"})
    told(lambda say: save(say, first, "second"))
    two = ground.saves().get(name, "")
    failures = expect(two != one and ask(ground.remote, "rev-parse", f"{two}^1", f"{two}^2").split() == [one, ask(first, "rev-parse", "HEAD")], "the second save does not follow the first and the work's commit")
    told(lambda say: save(say, first, "second"))
    failures += expect(ground.saves() == {name: two}, "a save of the same work under the same note made another commit")
    told(lambda say: save(say, first, "third"))
    three = ground.saves()[name]
    failures += expect(list(ground.saves()) == [name] and three != two, "a new note was not saved")
    write(first, {"src/two.py": "TWO = 3\n"})
    told(lambda say: save(say, first, "third"))
    four = ground.saves()[name]
    failures += expect(four != three and ask(ground.remote, "show", f"{four}:src/two.py") == "TWO = 3", "other work under the same note was not saved")
    git(first, "add", "--all")
    git(first, "commit", "--quiet", "--message", "the work, committed")
    told(lambda say: save(say, first, "third"))
    failures += expect(base_of(ground.remote, ground.saves()[name]) == ask(first, "rev-parse", "HEAD"), "the same work under the same note was not saved once it stood on another commit")
    git(first, "switch", "--quiet", "--create", "change-two")
    told(lambda say: save(say, first, "elsewhere"))
    return failures + expect(len(ground.saves()) == 2 and name in ground.saves(), "a branch whose work the remote holds in another's save alone got no save of its own")


def linked(door: Path, to: str) -> bool:
    """Whether this machine lets a link be made, which some systems keep from an ordinary user."""
    try:
        door.symlink_to(to)
    except OSError:
        return False
    return True


def prove_left_out(home: Path) -> int:
    """A file named as a key or a private note is, one past the size a host takes and a repository inside the tree stay behind, each named, and everything else is saved, an example of an environment, a name that only holds such a word and a link to nothing among it."""
    ground, first = world(home)
    private = (".env", ".env.local", ".env.examples", ".env.samples", ".env.templates", "deploy/.env", "LOCAL.md", "credentials.json", "deploy/server.pem", ".key", "a.p12", "a.pfx", "a.kdbx", "id_rsa", "deploy/id_dsa", "id_ecdsa", "id_ed25519_work")
    # The last of these would name a key if git read it as a pattern.
    open_names = (".env.example", ".env.sample", ".env.template", "my.env", ".environment", "NOT_LOCAL.md", "a.pem.txt", "keys.py", "wid_rsa", "small.bin", "id_[r]sa")
    write(first, dict.fromkeys(private, "planted\n") | dict.fromkeys(open_names, "x" * 64) | {"big.bin": "x" * 65})
    door = ("door",) if linked(first / "door", "nowhere") else ()
    git(first, "init", "--quiet", "inner")
    write(first / "inner", {"kept.txt": "planted\n"})
    code, said = told(lambda say: save(say, first, "with keys", limit=64))
    files = ask(ground.remote, "ls-tree", "-r", "--name-only", next(iter(ground.saves().values()), "main")).split("\n")
    lost = [path for path in (*open_names, *door) if path not in files]
    failures = expect(code == 0 and not lost, f"{lost} may be saved and was left out", said)
    failures += expect(not [path for path in files if path in (*private, "big.bin") or path.startswith("inner")], f"the save holds {files}")
    reasons = dict.fromkeys(private, "named as a key or a private note is") | {"big.bin": "0 MB", "inner/": "a repository of its own"}
    return failures + sum(expect(f"left out: {path}, {why}\n" in said, f"{path} was left out and not named for what it is", said) for path, why in reasons.items())


def prove_nothing_lost(home: Path) -> int:
    """No save is made of a tree the remote already holds whole, and one is made of a commit the remote lacks or only used to hold, and of a tree with a save, which must never stand behind the work; a remote that cannot be asked holds nothing."""
    ground, first = world(home)
    git(first, "reset", "--quiet", "--hard")
    git(first, "clean", "--quiet", "--force", "-d")
    git(first, "switch", "--quiet", "main")
    code, said = told(lambda say: save(say, first, "nothing"))
    failures = expect(code == 0 and "nothing to save" in said and not ground.saves(), "a tree the remote holds whole was saved", said)
    git(first, "switch", "--quiet", "change/one")
    git(first, "push", "--quiet", "origin", "change/one")
    failures += expect("nothing to save" in told(lambda say: save(say, first, "pushed"))[1], "a commit the remote holds on another branch was saved")
    git(ground.remote, "update-ref", "-d", "refs/heads/change/one")
    code, said = told(lambda say: save(say, first, "gone from the remote"))
    failures += expect("saved: " in said and ", 0 file(s) beyond" in said, "a commit the remote no longer holds was not saved", said)
    name, tip = next(iter(ground.saves().items()))
    git(first, "push", "--quiet", "origin", "change/one")
    told(lambda say: save(say, first, "pushed again"))
    failures += expect(ground.saves()[name] != tip, "a save was left behind the work once the remote held the work")
    lone = ground.clone("lone")
    git(lone, "commit", "--quiet", "--allow-empty", "--message", "a commit no remote holds")
    git(lone, "remote", "set-url", "origin", str(home / "nowhere.git"))
    code, said = told(lambda say: save(say, lone, "nobody to ask"))
    return failures + expect(code == 1 and "nothing to save" not in said, "a remote that could not be asked was taken for one that holds the work", said)


# One workflow to a file, those a save sets running and those it leaves alone, by the triggers each is written with.
WOKEN = {
    "bare.yml": "on: push",
    "inline.yaml": "on: [push, pull_request]\n",
    "left-others.yml": 'on:\n  push:\n    branches-ignore: ["dependabot/**"]\n',
    "listed.yml": "on:\n- schedule\n- push\n",
    "open.yml": "name: x\r\non:\r\n # why\r\n#\r\n\r\n  push:\r\n  pull_request:\r\n    branches: [main]\r\n",
    "pathed.yml": "on:\n  push:\n    paths: [src/x]\njobs:\n  tags: {}\n",
    "quoted.yml": '"on":\n  push: # all\n',
    "single.yml": "'on':\n  push:\n",
}
LEFT = {
    "folder.yml/kept.txt": "on: push\n",
    "flow.yml": "on: {push: {branches: [main]}}",
    "left-out.yml": 'on:\n  push:\n    branches-ignore: ["a#b", "save/**"]\n',
    "main.yml": "on:\n  push:\n   # why\n\n    branches: [main]\n",
    "named.yml": "run-name: what runs on: push\non:\n  schedule:\n",
    "notes.txt": "on: push\n",
    "old.yml.bak": "on: push\n",
    "remarked.yml": "on: # not push\n  # push:\n  schedule:\n",
    "sent.yml": "on:\n  repository_dispatch:\n    types: [pushed, unpush]\n",
    "tagged.yml": "on:\n  push:\n    tags: [v1]\n",
    "tags-left.yml": "on:\n  push:\n    tags-ignore: [v1]\n",
    "timed.yml": "on:\n  schedule:\njobs:\n  push:\n    run: git push\n",
    "untold.yml": "jobs: push\n",
}


def prove_woken(home: Path) -> int:
    """A save names each workflow it would set running, however its triggers are written, and none that names its branches or tags, leaves the saves out, listens to something else or is no workflow."""
    ground, first = world(home)
    write(first, {f".github/workflows/{name}": text for name, text in (WOKEN | LEFT).items()})
    code, said = told(lambda say: save(say, first, "with workflows"))
    advised = [line.split()[4] for line in said.split("\n")[1:] if line.startswith("advice: every save sets ")]
    due = [f".github/workflows/{name}" for name in WOKEN]
    return expect(code == 0 and len(ground.saves()) == 1 and advised == due, f"a save named {advised} as the workflows it sets running, where {due} was due", said)


def prove_elsewhere(home: Path) -> int:
    """Work that lies in no file of the tree is named, a merge half done, whose files are saved as they stand and which goes on, what the stash holds, and commits of another branch no remote holds."""
    ground, first = world(home)
    git(first, "stash", "--quiet", "--include-untracked")
    git(first, "switch", "--quiet", "--create", "other", "main")
    write(first, {"src/one.py": "ONE = 9\n"})
    git(first, "commit", "--quiet", "--all", "--message", "another way")
    code, said = told(lambda say: save(say, first, "beside"))
    failures = expect(code == 0 and "left out: the stash, 1 deep\nleft out: 1 commit(s) of other branches here that no remote holds\nsaved: " in said, "work outside the tree was not named", said)
    tried(first, "merge", "--quiet", "change/one")
    code, said = told(lambda say: save(say, first, "half merged"))
    failures += expect(code == 0 and "left out: the merge under way" in said, "a merge half done was not named", said)
    failures += expect("<<<<<<<" in ask(ground.remote, "show", f"{next(iter(ground.saves()))}:src/one.py"), "a merge half done was not saved as it stands")
    return failures + expect(bool(tried(first, "rev-parse", "--verify", "MERGE_HEAD")), "a save ended the merge it was made in")


def prove_other_hands(home: Path) -> int:
    """Where another hand has moved the save's branch, that branch is left as it stands, the save goes to a new one with nothing lost, and the next save follows it there."""
    ground, first = world(home)
    told(lambda say: save(say, first, "first"))
    name = next(iter(ground.saves()))
    second = ground.clone("second")
    git(second, "switch", "--quiet", name)
    write(second, {"theirs.txt": "another hand\n"})
    git(second, "add", "--all")
    git(second, "commit", "--quiet", "--message", "not a save of the first")
    git(second, "push", "--quiet", "origin", name)
    theirs = ground.saves()[name]
    write(first, {"src/two.py": "TWO = 2222\n"})
    code, said = told(lambda say: save(say, first, "second"))
    held = ground.saves()
    other = next((one for one in held if one != name), "")
    failures = expect(code == 0 and held.get(name) == theirs and f"{name} was moved by another hand" in said, "a branch another hand moved was moved again or not named", said)
    failures += expect(bool(other) and ask(ground.remote, "show", f"{other}:src/two.py") == "TWO = 2222", "the save another hand stood in the way of was lost", said)
    failures += expect(list(own_saves(first)) == [other], "a branch another hand moved is still taken for this tree's own")
    told(lambda say: save(say, first, "third"))
    return failures + expect(set(ground.saves()) == {name, other} and ground.saves()[other] != held[other], "the save after it did not follow on the new branch")


def prove_brought_back(home: Path) -> int:
    """A machine set up anew, with the last commit of the main line alone, knows no save, and brings the work back whole on its own branch and commit, as changes no commit holds, telling the note and what did not come; the next save goes on with the same branch."""
    ground, first = world(home)
    told(lambda say: save(say, first, "half done\n\nNext: the tests"))
    name, tip = next(iter(ground.saves().items()))
    rebuilt = ground.clone("rebuilt", "--depth", "1")
    code, said = told(lambda say: standing(say, rebuilt))
    failures = expect(code == 0 and said.startswith("no save of main was made or resumed"), "a new machine claimed a save of its own", said)
    code, said = told(lambda say: bring_back(say, rebuilt, name, mine=True))
    failures += expect(code == 0 and work_of(rebuilt) == work_of(first), f"the work came back as {work_of(rebuilt)[:2]} where {work_of(first)[:2]} was saved", said)
    failures += expect(ask(rebuilt, "branch", "--show-current") == "change/one" and not ask(rebuilt, "diff", "--cached", "--name-only"), "the work came back on another branch or half staged", said)
    lines = [f"brought back: {name} at {tip[:7]}, on change/one at {work_of(first)[0][:7]}", "  half done", "  Next: the tests", BEHIND]
    failures += expect(said.split("\n") == lines and not (rebuilt / "built").exists(), f"bringing work back did not say {lines}", said)
    write(rebuilt, {"src/two.py": "TWO = 20\n"})
    told(lambda say: save(say, rebuilt, "further"))
    return failures + expect(list(ground.saves()) == [name] and ask(ground.remote, "rev-parse", f"{name}^1") == tip, "a session that came back did not go on with its own save")


def prove_standing(home: Path) -> int:
    """A tree that kept its files is known to stand as it was saved, and what changed since, a commit made since and what no save holds are each named, the first eight by name, on a branch and on none."""
    ground, first = world(home)
    git(first, "switch", "--quiet", "--detach")
    told(lambda say: save(say, first, "half done"))
    code, said = told(lambda say: standing(say, first))
    name, tip = next(iter(ground.saves().items()))
    failures = expect(code == 0 and name.startswith("save/no-branch-") and said.startswith(f"last saved: {name} at {tip[:7]}, ") and said.endswith(": half done\nthe work stands as it was saved"), "a tree that stands as saved was not known for it", said)
    eight = [f"many/{n}.txt" for n in range(8)]
    write(first, dict.fromkeys(eight, "planted\n") | {".env": "KEY=1\n"})
    with (first / "big.bin").open("wb") as large:
        large.truncate(52_000_000)
    said = told(lambda say: standing(say, first))[1]
    failures += expect(said.endswith(f"\nchanged since: {', '.join(eight)}\nleft out: .env, named as a key or a private note is\nleft out: big.bin, 52 MB"), "a file written after the save, or one no save takes, was not named", said)
    git(first, "commit", "--quiet", "--allow-empty", "--message", "since then")
    said = told(lambda say: standing(say, first))[1]
    return failures + expect(f"{', '.join(eight)} and 1 more\n" in said, "a tree changed in more places than it names did not say how many", said)


def prove_taken(home: Path) -> int:
    """Another person's save is brought back like one's own and left as it stands, the next save going to a new branch, and how far the main line has moved since is told."""
    ground, first = world(home)
    told(lambda say: save(say, first, "handed over"))
    name, tip = next(iter(ground.saves().items()))
    # The third machine was set up before the main line moved, so it knows of that only once it asks.
    second, third = ground.clone("second"), ground.clone("third")
    git(second, "commit", "--quiet", "--allow-empty", "--message", "main moves")
    git(second, "push", "--quiet", "origin", "main")
    code, said = told(lambda say: bring_back(say, third, name, mine=False))
    failures = expect(code == 0 and work_of(third) == work_of(first) and f"{name} is left as it stands" in said, "a save that was taken did not come back whole", said)
    failures += expect("holds 1 commit(s) this work does not stand on" in said, "how far the main line moved was not told", said)
    told(lambda say: save(say, third, "taken up"))
    failures += expect(ground.saves().get(name) == tip and len(ground.saves()) == 2, "the save that was taken was moved")
    headless = ground.clone("headless")
    # A fetch of a newer git writes the name of the main line again, so it is told not to.
    git(headless, "config", "remote.origin.followRemoteHEAD", "never")
    git(headless, "remote", "set-head", "origin", "--delete")
    said = told(lambda say: bring_back(say, headless, name, mine=False))[1]
    return failures + expect("the remote's main line" not in said, "a remote whose main line is not known was given a count", said)


def prove_placed(home: Path) -> int:
    """Work comes back onto its branch where that branch is behind it, beside the branch where it holds something else, and onto a new branch where the work stood on none or on a name no branch can carry, and nothing a branch held is moved."""
    ground, first = world(home)
    told(lambda say: save(say, first, "placed"))
    name = next(iter(ground.saves()))
    behind = ground.clone("behind")
    git(behind, "branch", "--quiet", "change/one", "main")
    code, said = told(lambda say: bring_back(say, behind, name, mine=True))
    failures = expect(code == 0 and ", on change/one at " in said and work_of(behind) == work_of(first) and ask(behind, "branch", "--show-current") == "change/one", "a branch behind the work was not moved up to it", said)
    apart = ground.clone("apart")
    git(apart, "switch", "--quiet", "--create", "change/one")
    git(apart, "commit", "--quiet", "--allow-empty", "--message", "something else")
    kept = ask(apart, "rev-parse", "HEAD")
    for wanted in ("change/one-restored", "change/one-restored-2", "change/one-restored-3"):
        code, said = told(lambda say: bring_back(say, apart, name, mine=True))
        failures += expect(code == 0 and f", on {wanted} at " in said and ask(apart, "branch", "--show-current") == wanted and ask(apart, "rev-parse", "change/one") == kept, f"the work did not come back on {wanted} beside a branch that held something else", said)
        git(apart, "reset", "--quiet", "--hard")
        git(apart, "clean", "--quiet", "--force", "-d")
    for origin in (NO_BRANCH, "--upload-pack=planted"):
        crafted = ask(first, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", f"planted\n\n{ORIGIN}{origin}")
        git(first, "push", "--quiet", "origin", f"{crafted}:refs/heads/save/planted")
        fresh = ground.clone(f"fresh{len(origin)}")
        code, said = told(partial(bring_back, top=fresh, name="save/planted", mine=False))
        failures += expect(code == 0 and ask(fresh, "branch", "--show-current") == "work-restored", f"work saved from {origin!r} did not come back on a branch of its own", said)
        git(first, "push", "--quiet", "origin", "--delete", "save/planted")
    return failures


def prove_refusals(home: Path) -> int:
    """Nothing is brought back over changes of the tree's own or from a branch that is no save, and a save the remote cannot take stays on this disk, says so with a failing status and goes out with the next one; a tree with no commit has nothing to stand on."""
    ground, first = world(home)
    told(lambda say: save(say, first, "one"))
    name = next(iter(ground.saves()))
    code, said = told(lambda say: bring_back(say, first, name, mine=True))
    failures = expect(code == 1 and "changes of its own" in said and (first / "src/two.py").read_bytes() == b"TWO = 22\n", "work was brought back over a tree's own changes", said)
    fresh = ground.clone("fresh")
    git(fresh, "push", "--quiet", "origin", "main:refs/heads/save/no-such")
    code, said = told(lambda say: bring_back(say, fresh, "save/no-such", mine=True))
    failures += expect(code == 1 and "is no save" in said and ask(fresh, "branch", "--show-current") == "main", "a branch that is no save was brought back", said)
    git(first, "remote", "set-url", "origin", str(home / "nowhere.git"))
    write(first, {"src/two.py": "TWO = 0\n"})
    code, said = told(lambda say: save(say, first, "two"))
    failures += expect(code == 1 and "the save stands on this disk alone, since git push was refused: " in said, "a save the remote never took was called saved", said)
    failures += expect(told(lambda say: drop(say, first))[0] == 1 and len(own_saves(first)) == 1, "a remote that cannot be asked was taken for one that holds no save")
    git(first, "remote", "set-url", "origin", str(ground.remote))
    told(lambda say: save(say, first, "two"))
    failures += expect(ask(ground.remote, "show", f"{name}:src/two.py") == "TWO = 0", "the save that stood on this disk did not go out with the next one")
    git(first, "remote", "remove", "origin")
    code, said = told(lambda say: save(say, first, "three"))
    failures += expect(code == 1 and "names no remote" in said and len(own_saves(first)) == 1, "a save with no remote to go to was called saved or lost", said)
    git(fresh, "remote", "remove", "origin")
    failures += expect("names no remote" in told(lambda say: listed(say, first))[1] and "names no remote" in told(lambda say: bring_back(say, fresh, name, mine=True))[1], "a repository with no remote listed or brought back a save")
    code, said = told(lambda say: drop(say, first))
    failures += expect(code == 0 and f"{name}: dropped" in said and not own_saves(first), "a save that stood on this disk alone was not dropped", said)
    empty = home / "empty"
    git(home, "init", "--quiet", str(empty))
    code, said = told(lambda say: save(say, empty, "nothing yet"))
    return failures + expect(code == 1 and "holds no commit yet" in said, "a repository with no commit was saved", said)


def prove_dropped(home: Path) -> int:
    """The saves a tree made are taken off the remote and another's is left, the list names what stands with its note and forgets what is gone, whatever the remote is called and however little of it the machine was set up with, and a remote that refuses a deletion leaves the branch, named for the owner."""
    ground, first = world(home)
    second = ground.clone("second", "--depth", "1")
    write(second, {"theirs.txt": "another's work\n"})
    told(lambda say: save(say, second, "the second's note"))
    theirs = next(iter(ground.saves()))
    told(lambda say: save(say, first, "the first's note"))
    mine = next(name for name in ground.saves() if name != theirs)
    code, said = told(lambda say: listed(say, second))
    failures = expect(code == 0 and all(word in said for word in (theirs, mine, "by first: the first's note", "by second: the second's note")), "the list does not name each save with its maker and its note", said)
    git(ground.remote, "config", "receive.denyDeletes", "true")
    git(second, "remote", "rename", "origin", "elsewhere")
    told(lambda say: save(say, second, "again"))
    code, said = told(lambda say: drop(say, second))
    failures += expect(code == 0 and theirs in ground.saves() and "for the owner to delete" in said and not own_saves(second), "a save the remote would not delete was called dropped", said)
    git(ground.remote, "config", "receive.denyDeletes", "false")
    code, said = told(lambda say: drop(say, first))
    failures += expect(code == 0 and list(ground.saves()) == [theirs] and f"{mine}: dropped" in said, "the tree's own save was not taken off, or another's was", said)
    failures += expect("holds no save of its own" in told(lambda say: drop(say, first))[1], "a tree with nothing to drop did not say so")
    git(ground.remote, "update-ref", "-d", f"refs/heads/{theirs}")
    return failures + expect(told(lambda say: listed(say, second)) == (0, "the remote holds no save"), "a save that is gone was still listed")


def prove_words(home: Path) -> int:
    """A save's name keeps the letters, digits and underscores of the branch it is for, up to forty-eight, and one with none of them has a word of its own; a git call of this tool is told nothing of another repository, whatever the run was given; and one that git refuses without a word is told by its status."""
    failures = 0
    for branch, stem in (("change/one", "change-one"), ("Fix_2/B.c", "Fix_2-B-c"), ("\u00e4/\u00f6", "work"), ("a" * 60, "a" * 48), ("b" * 47 + "/c", "b" * 47)):
        name = fresh_name(branch)
        failures += expect(re.fullmatch(rf"save/{stem}-[0-9a-f]{{6}}", name) is not None, f"the save of {branch} would be named {name}")
    given = dict.fromkeys(("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_PREFIX"), "planted")
    kept = {"PATH": "planted", "GIT_SSH_COMMAND": "planted"}
    quiet = {"GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}
    held = (surroundings(given | kept, None), surroundings(given | kept, Path("own")))
    failures += expect(held == (kept | quiet, kept | quiet | {"GIT_INDEX_FILE": "own"}), f"a git call would run among {held}")
    home.mkdir()
    code, said = told(lambda _: len(git(home, "config", "--get", "planted.nothing")))
    return failures + expect((code, said) == (1, "git config was refused: status 1"), "a refusal of git's that said nothing was not told by its status", said)


def prove_command(home: Path) -> int:
    """Run as a command from any folder, by a session that knows no name for itself, whose console carries no letter past the plain ones and whose run was given another repository, the tool acts on the tree it stands in, ends with the status of what it did, leaves nothing in the temporary folder, and tells how it is used where the words are none it knows."""
    ground, first = world(home, {"scripts/save_work.py": Path(__file__).read_text(encoding="utf-8", errors="replace")})
    second, third = ground.clone("second"), ground.clone("third")
    for tree in (first, second, third):
        git(tree, "config", "--unset", "user.name")
        git(tree, "config", "--unset", "user.email")
        git(tree, "config", "user.useConfigOnly", "true")
    planted = {"GIT_DIR": str(ground.remote), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "PYTHONUTF8": "0", "PYTHONIOENCODING": "ascii"} | dict.fromkeys(("TMPDIR", "TEMP", "TMP"), str(home / "temporary"))
    (home / "temporary").mkdir()
    env = {name: value for name, value in os.environ.items() if name not in (*LOCATING, "GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL", "EMAIL")} | planted

    def run(tree: Path, *words: str) -> tuple[int, str]:
        # The interpreter is this one and the script is the fixture's copy of this file.
        done = subprocess.run([sys.executable, str(tree / "scripts/save_work.py"), *words], cwd=home, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)  # noqa: S603
        return done.returncode, done.stdout

    code, said = run(first, "n\u00e4chste Schritte")
    name = next(iter(ground.saves()), "save/none")
    failures = expect(code == 0 and said.startswith(f"saved: {name} at "), "the command did not save the tree it stands in", said)
    code, said = run(first, "--list")
    failures += expect(code == 0 and "by save: n\u00e4chste Schritte" in said, "the list did not carry the note, or the save of a session with no name of its own", said)
    failures += expect(run(first)[1].endswith("the work stands as it was saved\n"), "asked with no words the command did not say how the tree stands")
    resumed, took = run(second, "--resume", name), run(third, "--take", name)
    failures += expect((resumed[0], took[0], list(own_saves(second)), list(own_saves(third))) == (0, 0, [name], []), "a save resumed is not this tree's own, or one taken is", resumed[1] + took[1])
    code, said = run(first, "--resume", name)
    failures += expect(code == 1 and "changes of its own" in said, "a refusal did not end with a failing status and its reason", said)
    for words in (["--resume", "main"], ["--take"], ["--nothing"], ["two", "notes"], [" "]):
        code, said = run(first, *words)
        failures += expect(code == 2 and said.startswith("usage: "), f"{words} was not answered with how the tool is used", said)
    code, said = run(first, "--drop")
    failures += expect(code == 0 and said == f"{name}: dropped\n" and not ground.saves(), "the command did not drop the tree's own save", said)
    return failures + expect(not any((home / "temporary").iterdir()), "the command left something in the temporary folder")


PROOFS = (prove_command, prove_placed, prove_refusals, prove_dropped, prove_nothing_lost, prove_woken, prove_elsewhere, prove_other_hands, prove_taken, prove_brought_back, prove_standing, prove_left_out, prove_followed, prove_untouched, prove_words)


def proven(proof: Callable[[Path], int], scratch: Path) -> int:
    """What one proof found wrong on ground of its own, one it could not finish counted as wrong and named."""
    try:
        return proof(scratch / proof.__name__)
    except RefusedError as refused:
        return expect(False, f"{proof.__name__} could not be finished, since {refused}")


def selftest() -> int:
    """Prove the tool over repositories of its own making, a remote and the machines and people around it, since a save that was never brought back proves nothing. No proof shares its ground with another, so they run side by side."""
    with tempfile.TemporaryDirectory(prefix="save-selftest-", ignore_cleanup_errors=True) as scratch, ThreadPoolExecutor() as pool:
        failures = sum(pool.map(partial(proven, scratch=Path(scratch)), PROOFS))
    if failures:
        print(f"\n{failures} proof(s) failed. The tool does not keep what its opening words say.")
        return 1
    print("every save holds")
    return 0


if __name__ == "__main__":
    sys.exit(main())

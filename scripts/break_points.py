"""Break a target's code one point at a time and hold what its proofs let pass to a written ledger.

A proof shows that a rule fires. Whether the proofs would notice the rule going wrong is a second
question, and this tool asks it. It takes one of the family's own checks, changes it at one point,
runs the check's own proofs over a copy of the tree, and sees whether they still pass. A step of a
proof passes when it ends clean and prints the words its target names. What is
changed is the check's own code, which is everything its entry reaches without passing through its
selftest or a proof; a proof is judged by the breaks it catches and is not broken itself. A break the
proofs let pass is either a gap, which gets a plant, or a change that alters nothing a run can
show, which a person judges and enters on the target's ledger with the reason. The command passes
when every break that passes stands on the ledger and every line of the ledger still names a break
that passes, so a ledger can neither fall behind its code nor outlive it.

The breaks are the closed list of the test rule, each one replacement of one span of the file's
bytes, so everything else in the file stays as it was:

constant     a number one higher, or a boolean turned over
element      one member dropped from a literal list, tuple, set or dictionary
pattern      one part of a regular expression changed: an alternative, a class member, a bound, an
             anchor, a lookaround, or a quantifier that allows one occurrence fewer or more
argument     the first two positional arguments swapped, or one keyword argument dropped
branch       a comparison turned to its neighbor or its opposite, a condition negated
condition    one operand of an and or an or ignored
side-effect  a statement that only acts taken out
return       the returned value replaced by the empty or default value of the declared type
guard        a check that refuses, returns early or skips taken out

Nothing is written to the working tree. Every break is made in a copy of the tracked files under
the system's temporary folder, a copy is put back as it was after each break, and the copies are
removed at the end.

A text the tree keeps in several places is one target, and each break is made in every copy of it
at once, so the copies must agree before any break is made. A proof may need a command to end
clean before it is asked, a tool on the path or a branch the repository holds, and a tree where
one does not is refused with the need named, since a proof that skips its plants passes breaks it
would have caught.

A long run is cut into shares, one for each job of several. The breaks of one scope all fall in
one share, so every line of a ledger is judged where its breaks are asked, and the shares together
ask every break once.

A step is handed no input. A break can leave a check reading what it was never meant to read, and
a proof that then read the input of whoever started the run would end or wait by how it was
started, so one tree would give two verdicts.

This tool reads Python. A check written in another language names a lister, a command that is
handed the file's path and prints the file's breaks as JSON, each with its kind, its line, the
span of bytes it replaces, what takes the span's place, its words and its scope. Each span is held
to the file before any break is made, and a lister that fails or prints anything else stops the
run with the reason.

A ledger is a text file. A line that begins at the margin names a break by its scope, its kind and
its words, as this tool prints them, and the indented lines under it give the reason it is
accepted. A star in place of the words covers every break of that scope and kind, and a star in
place of the kind as well covers the whole scope, for a table whose rows nothing else in the tree
repeats or for words that decide nothing. A line that begins with # is a comment.

Usage: break_points.py [NAME...] [--workers=N]   break the targets named, or every target
       break_points.py NAME --share=K/N          break the Kth of N shares of a target's breaks
       break_points.py --list [NAME...]          print the breaks of the targets and run nothing
       break_points.py --targets                 print the runs a workflow asks for, each a job
       break_points.py --selftest                prove the tool on a tree of its own making
"""

import ast
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tokenize
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent

# A node the syntax tree places in the file, a span of the file's bytes, and one point of a pattern, which is the
# span of the pattern's text, what replaces it and the words that name the change.
type Placed = ast.expr | ast.stmt | ast.keyword
type Span = tuple[int, int]
type Point = tuple[int, int, str, str]


@dataclass(frozen=True)
class Break:
    """One break, the bytes from start to end of the file replaced by new, with the words that name it."""

    kind: str
    line: int
    start: int
    end: int
    new: bytes
    note: str
    scope: str


def broken(source: bytes, one: Break) -> bytes:
    """The source with one break made and every other byte as it was."""
    return source[: one.start] + one.new + source[one.end :]


# The syntax tree's own name for the test that reads not in is one the spelling advisory takes for a slip of the
# pen, so the two lines that carry the name say so to that tool.
FLIPS: dict[type[ast.cmpop], list[tuple[str, str, str]]] = {
    ast.Eq: [(r"==", "!=", "opposite")],
    ast.NotEq: [(r"!=", "==", "opposite")],
    ast.Lt: [(r"<(?!=)", "<=", "boundary"), (r"<(?!=)", ">=", "opposite")],
    ast.LtE: [(r"<=", "<", "boundary"), (r"<=", ">", "opposite")],
    ast.Gt: [(r">(?!=)", ">=", "boundary"), (r">(?!=)", "<=", "opposite")],
    ast.GtE: [(r">=", ">", "boundary"), (r">=", "<", "opposite")],
    ast.Is: [(r"\bis\b", "is not", "opposite")],
    ast.IsNot: [(r"\bis\s+not\b", "is", "opposite")],
    ast.In: [(r"\bin\b", "not in", "opposite")],
    ast.NotIn: [(r"\bnot\s+in\b", "in", "opposite")],  # codespell:ignore notin
}
# The comparisons a flip already turns to their opposite, so the condition they stand in is not negated again.
OWN_NEGATION = (ast.Eq, ast.NotEq, ast.Is, ast.IsNot, ast.In, ast.NotIn)  # codespell:ignore notin
EXITS = (ast.Raise, ast.Return, ast.Continue, ast.Break)
SEQUENCES = ("list", "List", "Sequence", "Iterable", "Collection", "MutableSequence")
MAPPINGS = ("dict", "Dict", "Mapping", "MutableMapping")
PLAIN = {"bool": "False", "int": "0", "float": "0.0", "str": '""', "bytes": 'b""', "list": "[]", "dict": "{}", "set": "set()", "frozenset": "frozenset()", "tuple": "()"}
GENERIC = {**dict.fromkeys(SEQUENCES, "[]"), **dict.fromkeys(MAPPINGS, "{}"), "set": "set()", "Set": "set()", "AbstractSet": "set()", "frozenset": "frozenset()", "Optional": "None"}
NO_DEFAULT = {"Iterator", "Generator", "AsyncIterator", "AsyncGenerator", "Callable", "Awaitable", "Coroutine", "type", "ContextManager", "AbstractContextManager"}
BOUND = re.compile(r"\{(\d+)(,(\d*))?\}")


def default_for(annotation: ast.expr | None) -> tuple[str, bool] | None:
    """The empty or default value a declared return type allows and whether the type really allows it, or nothing where no such value exists."""
    if annotation is None:
        return "None", True
    if isinstance(annotation, ast.Constant):
        return default_for_constant(annotation)
    if isinstance(annotation, ast.Name):
        return (PLAIN[annotation.id], True) if annotation.id in PLAIN else ("None", annotation.id in {"object", "Any"})
    if isinstance(annotation, ast.BinOp) and isinstance(annotation.op, ast.BitOr):
        if any(isinstance(side, ast.Constant) and side.value is None for side in (annotation.left, annotation.right)):
            return "None", True
        return default_for(annotation.left)
    if isinstance(annotation, ast.Subscript) and isinstance(annotation.value, ast.Name):
        return default_for_generic(annotation.value.id, annotation.slice)
    return "None", False


def default_for_constant(annotation: ast.Constant) -> tuple[str, bool] | None:
    """The default for a return type written as a constant, which is None itself or a type in quotes."""
    if annotation.value is None:
        return None
    if isinstance(annotation.value, str):
        try:
            return default_for(ast.parse(annotation.value, mode="eval").body)
        except SyntaxError:
            return "None", False
    return "None", False


def default_for_generic(base: str, inner: ast.expr) -> tuple[str, bool] | None:
    """The default for a return type with a parameter, by the name it is built on."""
    if base in GENERIC:
        return GENERIC[base], True
    if base in NO_DEFAULT:
        return None
    if base not in {"tuple", "Tuple"}:
        return "None", False
    parts = inner.elts if isinstance(inner, ast.Tuple) else [inner]
    if len(parts) == 2 and isinstance(parts[1], ast.Constant) and parts[1].value is Ellipsis:
        return "()", True
    made = [default_for(part) for part in parts]
    known = [one for one in made if one is not None]
    if len(known) != len(made):
        return None
    texts = [text for text, _ in known]
    return "(" + ", ".join(texts) + ("," if len(texts) == 1 else "") + ")", all(typed for _, typed in known)


def escape_end(pattern: str, at: int) -> int:
    """Where the escape that starts at a backslash ends."""
    following = pattern[at + 1 : at + 2]
    widths = {"x": 4, "u": 6, "U": 10}
    if following in widths:
        return at + widths[following]
    if following == "N" and pattern[at + 2 : at + 3] == "{":
        return pattern.index("}", at) + 1
    if following.isdigit():
        end = at + 2
        while end < len(pattern) and end < at + 4 and pattern[end].isdigit():
            end += 1
        return end
    return at + 2


@dataclass
class Group:
    """One group of a pattern while it is open: where its body starts, where it opened, whether it is a lookaround, and where its bars stand."""

    start: int
    opened: int
    look: bool
    bars: list[int] = field(default_factory=list)


class PatternPoints:
    """Every single-point change of one regular expression, found in one walk over its text."""

    def __init__(self, pattern: str) -> None:
        self.pattern = pattern
        self.points: list[Point] = []
        self.groups = [Group(0, -1, False)]
        self.at = 0
        self.handlers: dict[str, Callable[[], None]] = {
            "\\": self.escape, "[": self.members, "(": self.open_group, ")": self.close_group, "|": self.bar,
            "^": self.anchor, "$": self.anchor, "{": self.bound, "+": self.quantifier, "*": self.quantifier, "?": self.quantifier,
        }

    def walk(self) -> list[Point]:
        """The points that alter the pattern and leave it one that compiles."""
        while self.at < len(self.pattern):
            handler = self.handlers.get(self.pattern[self.at])
            if handler is None:
                self.at += 1
            else:
                handler()
        self.alternatives(self.groups[0], len(self.pattern))
        return [point for point in self.points if self.changes(point)]

    def changes(self, point: Point) -> bool:
        """Whether a point alters the pattern and leaves it one that compiles."""
        start, end, new, _ = point
        changed = self.pattern[:start] + new + self.pattern[end:]
        if changed == self.pattern:
            return False
        try:
            re.compile(changed)
        except (re.error, RecursionError, OverflowError):
            return False
        return True

    def past(self, at: int) -> int:
        """Where the character or the escape at a place ends."""
        return escape_end(self.pattern, at) if self.pattern[at] == "\\" else at + 1

    def escape(self) -> None:
        """An escape is passed whole, and one that anchors is a point."""
        following = self.pattern[self.at + 1 : self.at + 2]
        if following and following in "bBAZ":
            self.points.append((self.at, self.at + 2, "", f"anchor \\{following} dropped"))
        self.at = escape_end(self.pattern, self.at)

    def members(self) -> None:
        """Each member of a class of two or more is a point."""
        pattern, opened = self.pattern, self.at
        at = opened + 1
        if pattern[at : at + 1] == "^":
            at += 1
        found: list[Span] = []
        first = True
        while at < len(pattern) and (pattern[at] != "]" or first):
            first = False
            start = at
            at = self.past(at)
            if at + 1 < len(pattern) and pattern[at] == "-" and pattern[at + 1] != "]":
                at = self.past(at + 1)
            found.append((start, at))
        if len(found) >= 2:
            self.points.extend((start, end, "", f"class member {pattern[start:end]!r} dropped from {pattern[opened:at + 1]!r}") for start, end in found)
        self.at = at + 1

    def group_body(self, at: int) -> tuple[int, bool, bool]:
        """Where a group's body starts, whether it is a lookaround, and whether it is a group at all and no comment, reference or flags alone."""
        pattern = self.pattern
        if not pattern.startswith("(?", at):
            return at + 1, False, True
        rest = pattern[at + 2 : at + 4]
        if rest[:1] in "=!" or rest in {"<=", "<!"}:
            return at + 2 + (1 if rest[:1] in "=!" else 2), True, True
        if rest[:1] == ":":
            return at + 3, False, True
        if pattern.startswith("(?P<", at):
            return pattern.index(">", at) + 1, False, True
        if rest[:1] in {"#", "P"}:
            return pattern.index(")", at) + 1, False, False
        stop = at + 2
        while stop < len(pattern) and pattern[stop] not in ":)":
            stop += 1
        return stop + 1, False, not (stop < len(pattern) and pattern[stop] == ")")

    def open_group(self) -> None:
        """A group opens, and what follows is read as its body."""
        body, look, grouped = self.group_body(self.at)
        if grouped:
            self.groups.append(Group(body, self.at, look))
        self.at = body

    def alternatives(self, group: Group, end: int) -> None:
        """Each alternative of a group that has bars is a point, dropped with the bar beside it."""
        if not group.bars:
            return
        edges = [group.start, *[bar + 1 for bar in group.bars]]
        ends = [*group.bars, end]
        for index, (start, stop) in enumerate(zip(edges, ends, strict=True)):
            span = (start, stop + 1) if index < len(group.bars) else (start - 1, stop)
            self.points.append((span[0], span[1], "", f"alternative {self.pattern[start:stop]!r} dropped"))

    def close_group(self) -> None:
        """A group closes, its alternatives are points, and a lookaround is one more."""
        group = self.groups.pop() if len(self.groups) > 1 else self.groups[0]
        self.alternatives(group, self.at)
        if group.look:
            self.points.append((group.opened, self.at + 1, "", f"lookaround {self.pattern[group.opened:self.at + 1]!r} dropped"))
        self.at += 1

    def bar(self) -> None:
        """A bar is kept for the group it stands in."""
        self.groups[-1].bars.append(self.at)
        self.at += 1

    def anchor(self) -> None:
        """An anchor is a point."""
        self.points.append((self.at, self.at + 1, "", f"anchor {self.pattern[self.at]} dropped"))
        self.at += 1

    def bound(self) -> None:
        """A count is a point one higher, and each end of a range a point one step in or out."""
        found = BOUND.match(self.pattern, self.at)
        if found is None:
            self.at += 1
            return
        low, high, text, end = int(found.group(1)), found.group(3), found.group(0), found.end()
        if found.group(2) is None:
            self.points.append((self.at, end, f"{{{low + 1}}}", f"count {text} one higher"))
        else:
            if not high or low + 1 <= int(high):
                self.points.append((self.at, end, f"{{{low + 1},{high}}}", f"lower bound of {text} one higher"))
            if low >= 1:
                self.points.append((self.at, end, f"{{{low - 1},{high}}}", f"lower bound of {text} one lower"))
            if high and int(high) - 1 >= max(low, 1):
                self.points.append((self.at, end, f"{{{low},{int(high) - 1}}}", f"upper bound of {text} one lower"))
        self.at = end
        self.past_suffix()

    def quantifier(self) -> None:
        """A quantifier is a point that allows one occurrence fewer or more."""
        char = self.pattern[self.at]
        new, effect = {"+": ("*", "may be absent"), "*": ("+", "must be present"), "?": ("", "must be present")}[char]
        self.points.append((self.at, self.at + 1, new, f"quantifier {char} after {self.pattern[max(0, self.at - 12):self.at]!r} changed, the part {effect}"))
        self.at += 1
        self.past_suffix()

    def past_suffix(self) -> None:
        """The mark that makes a quantifier lazy or possessive is passed with it."""
        if self.pattern[self.at : self.at + 1] in ("?", "+"):
            self.at += 1


class Finder:
    """One walk over a module that lists every break of the closed list, in the file's order."""

    def __init__(self, source: bytes, wanted: set[str] | None = None) -> None:
        self.source = source
        self.tree = ast.parse(source)
        self.starts = [0] + [index + 1 for index, byte in enumerate(source) if byte == 10]
        self.wanted = wanted
        self.found: list[Break] = []
        self.scope = "<module>"
        self.functions: list[ast.FunctionDef | ast.AsyncFunctionDef | ast.Lambda] = []
        self.raw_strings = self.raw_string_spans()
        self.guarded: set[int] = set()
        # Whether the statement being read is the only one of its block, so that taking it out leaves pass.
        self.alone = False
        self.statements: dict[type[ast.stmt], Callable[[Any], None]] = {
            ast.FunctionDef: self.on_function, ast.AsyncFunctionDef: self.on_function, ast.ClassDef: self.on_class,
            ast.If: self.on_test, ast.While: self.on_test, ast.For: self.on_loop, ast.AsyncFor: self.on_loop,
            ast.With: self.on_with, ast.AsyncWith: self.on_with, ast.Try: self.on_try, ast.Match: self.on_match,
            ast.Return: self.on_return, ast.Raise: self.on_raise, ast.Expr: self.on_act, ast.AugAssign: self.on_update,
            ast.Assign: self.on_assign, ast.AnnAssign: self.on_declared, ast.Delete: self.on_delete,
        }
        self.readers: tuple[tuple[tuple[type[ast.expr], ...], Callable[[Any], None]], ...] = (
            ((ast.IfExp,), self.on_choice), ((ast.UnaryOp,), self.on_not), ((ast.BoolOp,), self.on_chain), ((ast.Compare,), self.on_compare),
            ((ast.List, ast.Tuple, ast.Set), self.on_sequence), ((ast.Dict,), self.on_dict), ((ast.Call,), self.on_call),
            ((ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp), self.on_filter),
        )

    def a(self, node: Placed) -> int:
        """The byte a node starts at."""
        return self.starts[node.lineno - 1] + node.col_offset

    def b(self, node: Placed) -> int:
        """The byte a node ends before."""
        return self.starts[(node.end_lineno or node.lineno) - 1] + (node.end_col_offset or 0)

    def text(self, node: Placed) -> bytes:
        """A node's own bytes."""
        return self.source[self.a(node) : self.b(node)]

    def short(self, node: Placed, limit: int = 90) -> str:
        """A node's text on one line, cut where it runs long."""
        text = " ".join(self.text(node).decode("utf-8", "replace").split())
        return text if len(text) <= limit else text[: limit - 3] + "..."

    def line_end(self, at: int) -> int:
        """The byte after the line break that follows a place, or the file's end."""
        found = self.source.find(b"\n", at)
        return len(self.source) if found == -1 else found + 1

    def raw_string_spans(self) -> dict[int, Span]:
        """Each one-piece raw string of the file, by its first byte: where its content starts and ends."""
        spans: dict[int, Span] = {}
        try:
            tokens = list(tokenize.tokenize(io.BytesIO(self.source).readline))
        except (tokenize.TokenError, SyntaxError):
            return spans
        for token in tokens:
            found = re.match(r"([rR])(\"\"\"|'''|\"|')", token.string) if token.type == tokenize.STRING else None
            if found is None:
                continue
            line = self.source[self.starts[token.start[0] - 1] :].split(b"\n", 1)[0].decode("utf-8", "replace")
            start = self.starts[token.start[0] - 1] + len(line[: token.start[1]].encode("utf-8"))
            quote = len(found.group(2))
            spans[start] = (start + 1 + quote, start + len(token.string.encode("utf-8")) - quote)
        return spans

    def add(self, kind: str, node: Placed, start: int, end: int, new: bytes | str, note: str) -> None:
        """Keep one break under the scope being read."""
        self.found.append(Break(kind, node.lineno, start, end, new.encode("utf-8") if isinstance(new, str) else new, note, self.scope))

    def take_out(self, kind: str, node: ast.stmt, note: str) -> None:
        """Keep the break that takes a statement out: its whole lines where others stand in its block, and pass in its place where it stands alone or shares a line."""
        start, end = self.a(node), self.b(node)
        line_start, line_end = self.starts[node.lineno - 1], self.line_end(end)
        tail = self.source[end:line_end].strip()
        if self.alone or self.source[line_start:start].strip() or (tail and not tail.startswith(b"#")):
            self.add(kind, node, start, end, b"pass", note)
        else:
            self.add(kind, node, line_start, line_end, b"", note)

    def drop_listed(self, kind: str, node: Placed, spans: list[Span], index: int, note: str, keep_tuple: bool = False) -> None:
        """Keep the break that drops one member of a list written with commas, with the comma that goes with it."""
        start, end = spans[index]
        if keep_tuple and len(spans) == 2:
            other = spans[1 - index]
            whole_end = spans[-1][1]
            comma = b"" if self.source[whole_end : whole_end + 40].lstrip().startswith(b",") else b","
            self.add(kind, node, spans[0][0], whole_end, self.source[other[0] : other[1]] + comma, note)
            return
        after = end
        while after < len(self.source) and self.source[after : after + 1] in b" \t\r\n":
            after += 1
        if self.source[after : after + 1] == b",":
            after += 1
            while after < len(self.source) and self.source[after : after + 1] in b" \t":
                after += 1
            self.add(kind, node, start, after, b"", note)
            return
        before = start
        while before > 0 and self.source[before - 1 : before] in b" \t\r\n":
            before -= 1
        self.add(kind, node, before - 1 if self.source[before - 1 : before] == b"," else start, end, b"", note)

    def run(self) -> list[Break]:
        """Every break of the statements asked for, or of the whole module."""
        for node in self.tree.body:
            names = self.names_of(node)
            if self.wanted is not None and not (names & self.wanted):
                continue
            if isinstance(node, ast.If) and (b"__name__" in self.text(node.test) or b"TYPE_CHECKING" in self.text(node.test)):
                continue
            self.scope = min(names) if names else "<module>"
            self.alone = False
            self.statement(node)
        return self.valid()

    @staticmethod
    def names_of(node: ast.stmt) -> set[str]:
        """The names a statement at the top of a module gives, which name its breaks' scope."""
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return {node.name}
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            return {inner.id for target in targets for inner in ast.walk(target) if isinstance(inner, ast.Name)}
        return set()

    def valid(self) -> list[Break]:
        """The breaks that still parse and really change the program, each once.

        A break lies inside the lines of one statement at the top of the module, so those lines alone are parsed
        again, which keeps the listing of a long file to seconds.
        """
        spans: list[Span] = []
        for node in self.tree.body:
            decorators = node.decorator_list if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else []
            first = min([node.lineno, *[decorator.lineno for decorator in decorators]])
            spans.append((self.starts[first - 1], self.line_end(self.b(node))))
        dumps: dict[int, str] = {}
        seen: set[tuple[int, bytes]] = set()
        kept: list[Break] = []
        for one in self.found:
            home = next((index for index, (start, end) in enumerate(spans) if start <= one.start and one.end <= end), None)
            if home is None:
                continue
            start, end = spans[home]
            piece = self.source[start:end]
            changed = piece[: one.start - start] + one.new + piece[one.end - start :]
            if (home, changed) in seen:
                continue
            if home not in dumps:
                dumps[home] = ast.dump(ast.parse(piece))
            try:
                if ast.dump(ast.parse(changed)) == dumps[home]:
                    continue
            except (SyntaxError, ValueError):
                continue
            seen.add((home, changed))
            kept.append(one)
        return kept

    def body(self, statements: list[ast.stmt]) -> None:
        """Read a block's statements, its docstring apart."""
        for index, statement in enumerate(statements):
            if index == 0 and isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant) and isinstance(statement.value.value, str):
                continue
            self.alone = len(statements) == 1
            self.statement(statement)

    def statement(self, node: ast.stmt) -> None:
        """List the breaks of one statement and of everything inside it."""
        handler = self.statements.get(type(node))
        if handler is not None:
            handler(node)

    def on_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        """A function: its decorators, its defaults, and its body under its own return type."""
        for decorator in node.decorator_list:
            self.expression(decorator)
        for default in [*node.args.defaults, *[one for one in node.args.kw_defaults if one is not None]]:
            self.expression(default)
        self.functions.append(node)
        self.body(node.body)
        self.functions.pop()

    def on_class(self, node: ast.ClassDef) -> None:
        """A class: its decorators and its body."""
        for decorator in node.decorator_list:
            self.expression(decorator)
        self.body(node.body)

    def on_test(self, node: ast.If | ast.While) -> None:
        """A condition negated, and a check whose whole body leaves, which is a guard that can be taken out."""
        self.test(node, node.test)
        if isinstance(node, ast.If) and len(node.body) == 1 and isinstance(node.body[0], EXITS):
            self.guarded.add(id(node.body[0]))
            self.add("guard", node, self.a(node.test), self.b(node.test), "False", f"the check `{self.short(node.test)}` never fires, so its {type(node.body[0]).__name__.lower()} is lost")
        self.expression(node.test)
        self.body(node.body)
        self.body(node.orelse)

    def on_loop(self, node: ast.For | ast.AsyncFor) -> None:
        """A loop: what it runs over, and its bodies."""
        self.expression(node.iter)
        self.body(node.body)
        self.body(node.orelse)

    def on_with(self, node: ast.With | ast.AsyncWith) -> None:
        """A with block: what it enters, and its body."""
        for item in node.items:
            self.expression(item.context_expr)
        self.body(node.body)

    def on_try(self, node: ast.Try) -> None:
        """A try: its body, each handler with the errors it names, and what follows."""
        self.body(node.body)
        for handler in node.handlers:
            if handler.type is not None:
                self.expression(handler.type)
            self.body(handler.body)
        self.body(node.orelse)
        self.body(node.finalbody)

    def on_match(self, node: ast.Match) -> None:
        """A match: its subject and each case's body."""
        self.expression(node.subject)
        for case in node.cases:
            self.body(case.body)

    def on_return(self, node: ast.Return) -> None:
        """A return: the value made the default of the declared type, and the value's own breaks."""
        self.returned(node)
        if node.value is not None:
            self.expression(node.value)

    def on_raise(self, node: ast.Raise) -> None:
        """A raise no guard above already takes out is a refusal that can be taken out."""
        if id(node) not in self.guarded:
            self.take_out("guard", node, f"`{self.short(node)}` is never raised")
        if node.exc is not None:
            self.expression(node.exc)

    def on_act(self, node: ast.Expr) -> None:
        """A statement that is one call acts and gives nothing, so it can be taken out."""
        if isinstance(node.value, (ast.Call, ast.Await, ast.Yield, ast.YieldFrom)):
            self.take_out("side-effect", node, f"`{self.short(node)}` never happens")
        self.expression(node.value)

    def on_update(self, node: ast.AugAssign) -> None:
        """An update in place can be taken out."""
        self.take_out("side-effect", node, f"`{self.short(node)}` never happens")
        self.expression(node.value)

    def on_assign(self, node: ast.Assign) -> None:
        """An assignment to an attribute or an item acts on something that outlives it, so it can be taken out."""
        if all(isinstance(target, (ast.Attribute, ast.Subscript)) for target in node.targets):
            self.take_out("side-effect", node, f"`{self.short(node)}` never happens")
        self.expression(node.value)

    def on_declared(self, node: ast.AnnAssign) -> None:
        """A declared name: the value it is given."""
        if node.value is not None:
            self.expression(node.value)

    def on_delete(self, node: ast.Delete) -> None:
        """A deletion can be taken out."""
        self.take_out("side-effect", node, f"`{self.short(node)}` never happens")

    def test(self, owner: Placed, test: ast.expr) -> None:
        """Negate a condition that no flip of a comparison already negates."""
        if isinstance(test, ast.Compare) and len(test.ops) == 1 and isinstance(test.ops[0], OWN_NEGATION):
            return
        if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
            return
        self.add("branch", owner, self.a(test), self.b(test), b"not (" + self.text(test) + b")", f"the condition `{self.short(test)}` negated")

    def returned(self, node: ast.Return) -> None:
        """The value a function gives back replaced by the default of its declared type, where it has one and is no generator."""
        if not self.functions or isinstance(self.functions[-1], ast.Lambda) or node.value is None:
            return
        function = self.functions[-1]
        if any(isinstance(inner, (ast.Yield, ast.YieldFrom)) for inner in ast.walk(function)):
            return
        made = default_for(function.returns)
        if made is None:
            return
        value, typed = made
        if self.text(node.value).decode("utf-8", "replace").strip() == value:
            value = {"False": "True", "0": "1", "None": ""}.get(value, "")
            if not value:
                return
        self.add("return", node, self.a(node.value), self.b(node.value), value, f"`{self.short(node)}` gives back {value}" + ("" if typed else " (outside the declared type)"))

    def expression(self, node: ast.expr) -> None:
        """List the breaks of one expression and of everything inside it."""
        if isinstance(node, ast.JoinedStr):
            return
        if isinstance(node, ast.Constant):
            self.constant(node)
            return
        if isinstance(node, ast.Lambda):
            self.functions.append(node)
            self.expression(node.body)
            self.functions.pop()
            return
        for kinds, reader in self.readers:
            if isinstance(node, kinds):
                reader(node)
        self.inside(node)

    def inside(self, node: ast.expr) -> None:
        """Read the expressions inside one, a subscript by its value and its indexes and every other kind child by child."""
        if isinstance(node, ast.Subscript):
            self.expression(node.value)
            for element in node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]:
                self.expression(element)
            return
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.expr):
                self.expression(child)
            elif isinstance(child, ast.comprehension):
                self.expression(child.iter)
                for condition in child.ifs:
                    self.expression(condition)
            elif isinstance(child, ast.keyword):
                self.expression(child.value)

    def on_choice(self, node: ast.IfExp) -> None:
        """A choice between two values: its condition negated."""
        self.test(node, node.test)

    def on_not(self, node: ast.UnaryOp) -> None:
        """A not that is dropped."""
        if isinstance(node.op, ast.Not):
            self.add("branch", node, self.a(node), self.b(node), b"(" + self.text(node.operand) + b")", f"`{self.short(node)}` loses its not")

    def on_chain(self, node: ast.BoolOp) -> None:
        """Each operand of an and or an or, ignored in turn."""
        neutral = "True" if isinstance(node.op, ast.And) else "False"
        for value in node.values:
            self.add("condition", node, self.a(value), self.b(value), neutral, f"`{self.short(value)}` ignored in `{self.short(node)}`")

    def on_compare(self, node: ast.Compare) -> None:
        """Each comparison turned to its neighbor and to its opposite."""
        left = node.left
        for op, right in zip(node.ops, node.comparators, strict=True):
            gap_start = self.b(left)
            gap = self.source[gap_start : self.a(right)].decode("utf-8", "replace")
            for pattern, new, what in FLIPS.get(type(op), []):
                found = re.search(pattern, gap)
                if found:
                    start = gap_start + len(gap[: found.start()].encode("utf-8"))
                    end = gap_start + len(gap[: found.end()].encode("utf-8"))
                    self.add("branch", node, start, end, new, f"`{self.short(node)}` reads {new} ({what})")
            left = right

    def on_sequence(self, node: ast.List | ast.Tuple | ast.Set) -> None:
        """Each member of a literal list, tuple or set, dropped in turn."""
        if not isinstance(node, ast.Set) and not isinstance(node.ctx, ast.Load):
            return
        spans = [(self.a(element), self.b(element)) for element in node.elts]
        enough = len(spans) >= 2 if isinstance(node, ast.Tuple) else len(spans) >= 1
        if enough and not any(isinstance(element, ast.Starred) for element in node.elts):
            for index, element in enumerate(node.elts):
                self.drop_listed("element", node, spans, index, f"`{self.short(element, 70)}` dropped from a {type(node).__name__.lower()} of {len(spans)}", keep_tuple=isinstance(node, ast.Tuple))

    def on_dict(self, node: ast.Dict) -> None:
        """Each key of a literal dictionary, dropped in turn with its value."""
        pairs = [(key, value) for key, value in zip(node.keys, node.values, strict=True) if key is not None]
        if len(pairs) != len(node.keys):
            return
        spans = [(self.a(key), self.b(value)) for key, value in pairs]
        for index, (key, _) in enumerate(pairs):
            self.drop_listed("element", node, spans, index, f"key `{self.short(key, 70)}` dropped from a dictionary of {len(spans)}")

    def on_call(self, node: ast.Call) -> None:
        """The first two positional arguments of a call swapped, and each keyword argument dropped in turn."""
        plain = [argument for argument in node.args if not isinstance(argument, ast.Starred)]
        if len(node.args) >= 2 and len(plain) == len(node.args) and self.text(node.args[0]) != self.text(node.args[1]):
            first, second = node.args[0], node.args[1]
            swapped = self.text(second) + self.source[self.b(first) : self.a(second)] + self.text(first)
            self.add("argument", node, self.a(first), self.b(second), swapped, f"the first two arguments of `{self.short(node, 70)}` swapped")
        everything = sorted([(self.a(argument), self.b(argument)) for argument in node.args] + [(self.a(keyword), self.b(keyword)) for keyword in node.keywords])
        for keyword in node.keywords:
            if keyword.arg is not None:
                self.drop_listed("argument", node, everything, everything.index((self.a(keyword), self.b(keyword))), f"`{keyword.arg}=` dropped from `{self.short(node, 70)}`")

    def on_filter(self, node: ast.ListComp | ast.SetComp | ast.GeneratorExp | ast.DictComp) -> None:
        """Each filter of a comprehension, made to let everything through."""
        for generator in node.generators:
            for condition in generator.ifs:
                self.add("guard", node, self.a(condition), self.b(condition), "True", f"the filter `{self.short(condition)}` lets everything through")

    def constant(self, node: ast.Constant) -> None:
        """A boolean turned over, a number one higher, and every point of a pattern written as one raw string."""
        value = node.value
        if isinstance(value, bool):
            self.add("constant", node, self.a(node), self.b(node), str(not value), f"{value} becomes {not value}")
        elif isinstance(value, (int, float)):
            text = self.text(node).decode("ascii", "replace")
            if re.fullmatch(r"\d+", text):
                self.add("constant", node, self.a(node), self.b(node), str(value + 1), f"{value} becomes {value + 1}")
            elif re.fullmatch(r"\d+\.\d+", text):
                self.add("constant", node, self.a(node), self.b(node), repr(value + 1), f"{value} becomes {value + 1}")
        elif isinstance(value, str) and self.a(node) in self.raw_strings and node.lineno == node.end_lineno:
            self.pattern(node, value)

    def pattern(self, node: ast.Constant, value: str) -> None:
        """Every point of a raw string that compiles as a regular expression."""
        begin, end = self.raw_strings[self.a(node)]
        if end != self.b(node) - (begin - self.a(node) - 1):
            return
        try:
            re.compile(value)
        except (re.error, RecursionError, OverflowError):
            return
        for start, stop, new, note in PatternPoints(value).walk():
            self.add("pattern", node, begin + len(value[:start].encode("utf-8")), begin + len(value[:stop].encode("utf-8")), new, note)


# The names that mark a file's proofs. What its entry reaches without passing through one of them is its check
# code, and that is what is broken. A proof is judged by the breaks it catches and is not broken itself.
PROOF = re.compile(r"^(prove_|selftest$|run_proofs$)")


def mentions(node: ast.stmt) -> set[str]:
    """The names a statement reads, less the ones it binds itself, so a local never passes for a name of the module."""
    read = {inner.id for inner in ast.walk(node) if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Load)}
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return read
    bound = {inner.id for inner in ast.walk(node) if isinstance(inner, ast.Name) and isinstance(inner.ctx, ast.Store)}
    bound |= {inner.arg for inner in ast.walk(node) if isinstance(inner, ast.arg)}
    bound |= {inner.name for inner in ast.walk(node) if isinstance(inner, (ast.FunctionDef, ast.AsyncFunctionDef)) and inner is not node}
    declared = {name for inner in ast.walk(node) if isinstance(inner, (ast.Global, ast.Nonlocal)) for name in inner.names}
    return read - (bound - declared)


def check_code(source: bytes) -> set[str]:
    """The names of a file's check code: what main reaches, through functions and the module's own names, without passing through a proof."""
    nodes = {name: node for node in ast.parse(source).body for name in Finder.names_of(node)}
    edges = {name: mentions(node) & nodes.keys() for name, node in nodes.items()}
    reached: set[str] = set()
    waiting = ["main"]
    while waiting:
        name = waiting.pop()
        if name not in reached and name in edges and not PROOF.match(name):
            reached.add(name)
            waiting.extend(edges[name])
    return reached


def breaks_of(source: bytes) -> list[Break]:
    """Every break of a file's check code, in the file's order."""
    return Finder(source, check_code(source)).run()


def names_of(breaks: list[Break]) -> list[str]:
    """The line that names each break on a ledger, in the listing's order: its scope, its kind and its words, and a count after the first of several that share all three."""
    seen: dict[str, int] = {}
    names: list[str] = []
    for one in breaks:
        base = f"{one.scope} | {one.kind} | {one.note}"
        seen[base] = seen.get(base, 0) + 1
        names.append(base if seen[base] == 1 else f"{base} #{seen[base]}")
    return names


# One step of a proof: a command, run from the copy's root with {python} standing for this interpreter, and the
# words it must print. A step that ends clean without its words has not done its work, which is how a selftest
# that never runs, or a run that never reaches its verdict, is no pass.
type Step = tuple[tuple[str, ...], str]


# A command a proof needs to end clean before it is asked, written and run as a step's command is.
type Need = tuple[str, ...]


@dataclass(frozen=True)
class Target:
    """One text to break, the steps of its proof and its ledger; and where they apply, the other files that hold the same text, each broken with it, the commands that must end clean before the proof is asked, the number of shares its run is cut into, and the command that lists its breaks where the text is no Python."""

    file: str
    steps: tuple[Step, ...]
    ledger: str
    carries: tuple[str, ...] = ()
    needs: tuple[Need, ...] = ()
    shares: int = 1
    lister: tuple[str, ...] = ()


FAMILY_RUN: Step = (("{python}", "scripts/audit_family.py"), "The family's shared law is one text and every carried copy matches its original.")
TARGETS: dict[str, Target] = {
    "family": Target("scripts/audit_family.py", ((("{python}", "scripts/audit_family.py", "--selftest"), "The family audit's rules fire on every planted defect."), FAMILY_RUN), "scripts/breaks/family.txt"),
    # The family audit holds every tool to its rule for readers and for the first word of its entry, the treasury audit among them.
    "treasury": Target(
        "scripts/audit_treasury.py",
        ((("{python}", "scripts/audit_treasury.py", "--selftest"), "The treasury audit's checks fire on every planted defect and pass a sound index."), (("{python}", "scripts/audit_treasury.py"), "The index of shared names matches the findings"), FAMILY_RUN),
        "scripts/breaks/treasury.txt",
    ),
    # The design audit is one of the family's tools as well, so the family audit's run is a step of its proof.
    "design": Target(
        "Loft/scripts/audit_design.py",
        ((("{python}", "Loft/scripts/audit_design.py", "--selftest"), "plants rightly: every rule fires."), (("{python}", "Loft/scripts/audit_design.py"), "The design's ledgers agree with the six rules"), FAMILY_RUN),
        "scripts/breaks/design.txt",
    ),
    # The docs audit is one text in four seats, and the family audit holds each carried copy to the original, so a
    # break is made in every copy and the proof is the original's own, its selftest and its run, with the family
    # audit's run after them. That selftest plants what it can and names what it skips, so the proof needs the
    # speller on the path and a local main, without which two of its proofs skip, and its run is cut into shares.
    # One proof that fails is all a break is asked for, so the selftest is asked to stop at the first.
    "docs": Target(
        "Keel/scripts/audit_docs.py",
        ((("{python}", "Keel/scripts/audit_docs.py", "--selftest", "--first"), "every rule fires"), (("{python}", "Keel/scripts/audit_docs.py"), "The tree agrees with its own conventions"), FAMILY_RUN),
        "scripts/breaks/docs.txt",
        carries=("ArchtypeCore/scripts/audit_docs.py", "Quiver/arrows/coinwise/scripts/audit_docs.py", "Loft/scripts/audit_docs.py"),
        needs=(("codespell", "--version"), ("git", "rev-parse", "--verify", "--quiet", "refs/heads/main")),
        shares=12,
    ),
    # The host's audit is one text in one seat. Its proof is its selftest, asked for the first failure, and its run, with
    # the family audit's run after them, and like the docs audit's it needs the speller on the path and a local main,
    # without which proofs of it skip.
    "host": Target(
        "Quiver/scripts/audit_inquiry.py",
        ((("{python}", "Quiver/scripts/audit_inquiry.py", "--selftest", "--first"), "every rule fires"), (("{python}", "Quiver/scripts/audit_inquiry.py"), "The inquiry agrees with its own rules."), FAMILY_RUN),
        "scripts/breaks/host.txt",
        needs=(("codespell", "--version"), ("git", "rev-parse", "--verify", "--quiet", "refs/heads/main")),
        shares=10,
    ),
    # The client's audit is written in the client's language, so its breaks come from the lister beside this file,
    # which must prove itself before it is believed. Its proof is its own selftest, asked for the first failure, and
    # its run, with the family audit's run after them, and like the docs audit's it skips plants where the speller or
    # a local main is missing.
    "client": Target(
        "Helm/scripts/audit-docs.mjs",
        ((("node", "Helm/scripts/audit-docs-selftest.mjs", "--first"), "every rule fires"), (("node", "Helm/scripts/audit-docs.mjs"), "The tree agrees with its own conventions"), FAMILY_RUN),
        "scripts/breaks/client.txt",
        needs=(("node", "scripts/break_points_js.mjs", "--selftest"), ("codespell", "--version"), ("git", "rev-parse", "--verify", "--quiet", "refs/heads/main")),
        shares=8,
        lister=("node", "scripts/break_points_js.mjs"),
    ),
}


@dataclass(frozen=True)
class Entry:
    """One break a ledger accepts, by the scope, the kind and the words it names, with the line it stands on and the reason under it."""

    scope: str
    kind: str
    words: str
    line: int
    reason: str

    def name(self) -> str:
        """The entry as its line is written."""
        return f"{self.scope} | {self.kind} | {self.words}"

    def covers(self, name: str) -> bool:
        """Whether a break's line is this entry's own or falls under its star."""
        if self.words != "*":
            return name == self.name()
        scope, kind, _ = name.split(" | ", 2)
        return scope == self.scope and self.kind in ("*", kind)


def read_ledger(rel: str, text: str) -> tuple[list[Entry], list[str]]:
    """A ledger's entries, and everything about its lines that keeps it from being read: a line that names no break, a reason under none, an entry with no reason or written twice."""
    drafts: list[tuple[list[str], int, list[str]]] = []
    problems: list[str] = []
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.rstrip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(" | ", 2)
        if line[0] in " \t":
            if drafts:
                drafts[-1][2].append(line.strip())
            else:
                problems.append(f"{rel}:{number}: a reason stands under no break")
        elif len(parts) != 3 or (parts[1] == "*" and parts[2] != "*"):
            problems.append(f"{rel}:{number}: a line at the margin names a break by its scope, its kind and its words with a bar between them, and a star for the kind goes with a star for the words")
        else:
            drafts.append((parts, number, []))
    entries = [Entry(parts[0], parts[1], parts[2], number, " ".join(reason)) for parts, number, reason in drafts]
    problems += [f"{rel}:{entry.line}: {entry.name()} is given no reason; a break is accepted for a reason written under it" for entry in entries if not entry.reason]
    names = [entry.name() for entry in entries]
    problems += [f"{rel}:{entry.line}: {entry.name()} stands on the ledger twice" for index, entry in enumerate(entries) if entry.name() in names[:index]]
    return entries, problems


def judge(rel: str, names: list[str], passed: set[str], entries: list[Entry]) -> list[str]:
    """What a ledger and a run disagree on: a break that passes and stands on no line, and a line that names no break, or one the proofs catch, or covers none that passes."""
    problems = [
        f"{name}\n    passes its proofs and stands on no line of {rel}; plant what catches it, or enter it there with the reason it is accepted"
        for name in names if name in passed and not any(entry.covers(name) for entry in entries)
    ]
    for entry in entries:
        if entry.words == "*":
            if not any(entry.covers(name) for name in passed):
                problems.append(f"{rel}:{entry.line}: {entry.name()} covers no break that passes, so the line comes off")
        elif entry.name() not in names:
            problems.append(f"{rel}:{entry.line}: {entry.name()} names no break of the file as it stands, so the line comes off or is written again")
        elif entry.name() not in passed:
            problems.append(f"{rel}:{entry.line}: {entry.name()} is caught by the proofs now, so the line comes off")
    return problems


def quiet_env() -> dict[str, str]:
    """The environment a step or a question to git runs in: this one without git's own variables, which would point a copy's commands at another repository, and with no bytecode written beside a file that is about to change."""
    return {**{key: value for key, value in os.environ.items() if not key.startswith("GIT_")}, "PYTHONDONTWRITEBYTECODE": "1"}


def tracked(root: Path) -> list[str]:
    """Every file a copy of a tree takes: what git tracks or would track, as the working tree holds it, and the repository's own folder, so a proof that asks git is answered in a copy as it is in the tree."""
    # The arguments are this script's own constants and git is the tool the family runs on.
    listed = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=root, env=quiet_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
    files = {rel for rel in listed.stdout.split("\0") if rel and (root / rel).is_file()}
    return sorted(files | {path.relative_to(root).as_posix() for path in (root / ".git").rglob("*") if path.is_file()})


def copy_files(source: Path, files: list[str], into: Path) -> None:
    """Copy the files named from one root into another."""
    for rel in files:
        target = into / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / rel, target)


def standing(copy: Path) -> tuple[dict[str, Span], set[str]]:
    """How a copy stands: every file by its size and the time it was last written, and every folder, each under its path from the copy's root. A link is a file here and is never followed."""
    files: dict[str, Span] = {}
    folders: set[str] = set()
    waiting = [(copy, "")]
    while waiting:
        folder, under = waiting.pop()
        with os.scandir(folder) as entries:
            for entry in entries:
                rel = f"{under}{entry.name}"
                if entry.is_dir(follow_symlinks=False):
                    folders.add(rel)
                    waiting.append((Path(entry.path), f"{rel}/"))
                else:
                    status = entry.stat(follow_symlinks=False)
                    files[rel] = (status.st_size, status.st_mtime_ns)
    return files, folders


def mend(copy: Path, pristine: Path, stands: dict[str, Span], kept: set[str]) -> None:
    """Put a copy back as it was made: a folder or a file a run left behind is removed, and a file a run changed or removed is copied again."""
    files, folders = standing(copy)
    for rel in sorted(folders - kept):
        shutil.rmtree(copy / rel, ignore_errors=True)
    for rel in files.keys() - stands.keys():
        (copy / rel).unlink(missing_ok=True)
    for rel, stood in stands.items():
        if files.get(rel) != stood:
            (copy / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(pristine / rel, copy / rel)
            status = os.stat(copy / rel)
            stands[rel] = (status.st_size, status.st_mtime_ns)


def command_of(words: tuple[str, ...]) -> list[str]:
    """A step's or a need's command as it is run, with this interpreter where it says {python}."""
    return [sys.executable if word == "{python}" else word for word in words]


def passes(copy: Path, steps: tuple[Step, ...], limit: float) -> bool:
    """Whether every step of a proof ends clean in a copy and prints its words; a step that outlasts its limit has not passed."""
    for command, words in steps:
        try:
            # The command is a target's own, written in this file, and the interpreter is this one. It reads from nowhere.
            done = subprocess.run(command_of(command), cwd=copy, env=quiet_env(), stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=limit)
        except subprocess.TimeoutExpired:
            return False
        if done.returncode != 0 or words not in done.stdout:
            return False
    return True


def unmet(root: Path, target: Target) -> str:
    """Why a target cannot be judged in a tree before any break is made, or nothing: a place that is to hold the target's text and does not, or a command its proof needs that does not end clean there."""
    source = (root / target.file).read_bytes()
    for rel in target.carries:
        if not (root / rel).is_file() or (root / rel).read_bytes() != source:
            return f"{rel}: does not hold the text of {target.file}, and a text the tree keeps in several places is broken in every one at once, so bring the copies level first"
    for need in target.needs:
        try:
            # The command is a target's own, written in this file. It reads from nowhere.
            ended = subprocess.run(command_of(need), cwd=root, env=quiet_env(), stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=600.0).returncode
        except (OSError, subprocess.TimeoutExpired):
            ended = 1
        if ended != 0:
            return f"{target.file}: its proof needs `{' '.join(need)}` to end clean in this tree, and it does not, so no break can be judged"
    return ""


def dealt(names: list[str], count: int) -> dict[str, int]:
    """The share each scope's breaks fall in, counted from zero: the scopes are dealt largest first, each to the share that holds the fewest breaks so far, so no scope is cut and the dealing is the same on every machine."""
    sizes: dict[str, int] = {}
    for name in names:
        scope = name.split(" | ", 1)[0]
        sizes[scope] = sizes.get(scope, 0) + 1
    held = [0] * count
    owner: dict[str, int] = {}
    for scope in sorted(sizes, key=lambda scope: (-sizes[scope], scope)):
        owner[scope] = held.index(min(held))
        held[owner[scope]] += sizes[scope]
    return owner


def ask(target: Target, source: bytes, pristine: Path, limit: float, copy: Path, lot: list[tuple[str, Break]]) -> list[str]:
    """Ask the proof of each break of a lot in one copy of the tree, one at a time, the break made in every place that holds the text and the copy put back after each; the names of the breaks that passed."""
    stands, kept = standing(copy)
    passed: list[str] = []
    for name, one in lot:
        for rel in (target.file, *target.carries):
            (copy / rel).write_bytes(broken(source, one))
        if passes(copy, target.steps, limit):
            passed.append(name)
        mend(copy, pristine, stands, kept)
    return passed


# What a lister prints for one break, each word with the kind of value it holds.
LISTED: dict[str, type] = {"kind": str, "line": int, "start": int, "end": int, "new": str, "note": str, "scope": str}


def listed(root: Path, target: Target, source: bytes) -> list[Break] | str:
    """A target's breaks as its own lister prints them, or the reason they could not be had: a lister that could not be run or did not end clean, one that printed no list this tool can read, or one that named a span the file does not hold or a break that changes nothing."""
    said = f"`{' '.join(target.lister)} {target.file}`"
    try:
        # The command is a target's own, written in this file. It reads from nowhere.
        done = subprocess.run([*command_of(target.lister), target.file], cwd=root, env=quiet_env(), stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False, timeout=600.0)
    except (OSError, subprocess.TimeoutExpired):
        return f"{target.file}: its lister {said} could not be run to its end, so no break can be judged"
    if done.returncode != 0:
        return f"{target.file}: its lister {said} ended with status {done.returncode}, so no break can be judged"
    try:
        rows = json.loads(done.stdout)
    except ValueError:
        rows = None
    if not isinstance(rows, list) or not all(isinstance(row, dict) and all(type(row.get(word)) is kind for word, kind in LISTED.items()) for row in rows):
        return f"{target.file}: its lister {said} printed no list of breaks this tool can read, so no break can be judged"
    breaks = [Break(row["kind"], row["line"], row["start"], row["end"], row["new"].encode("utf-8"), row["note"], row["scope"]) for row in rows]
    for one in breaks:
        if not 0 <= one.start <= one.end <= len(source) or source[one.start : one.end] == one.new:
            return f"{target.file}: its lister {said} named a break this file cannot take, `{one.note}` at bytes {one.start} to {one.end}, so no break can be judged"
    return breaks


def breaks_for(root: Path, target: Target, source: bytes) -> list[Break] | str:
    """Every break of a target's text, listed by this tool where the text is Python and by the target's lister where it names one; or the reason no listing could be had."""
    return listed(root, target, source) if target.lister else breaks_of(source)


def campaign(root: Path, target: Target, workers: int, share: tuple[int, int] = (1, 1)) -> tuple[list[str], set[str], set[str]] | str:
    """Every break of one share of a target's text by its name, the names of those its proof lets pass, and the scopes the other shares hold; or the reason nothing could be judged. The share is its place among its count, the one share of one being the whole."""
    if not (root / ".git").is_dir():
        return f"{target.file}: the tree keeps its repository somewhere else, as a linked working tree does, so no copy of it can answer for it; run this from a tree that holds its own"
    refused = unmet(root, target)
    if refused:
        return refused
    source = (root / target.file).read_bytes()
    breaks = breaks_for(root, target, source)
    if isinstance(breaks, str):
        return breaks
    names = names_of(breaks)
    owner = dealt(names, share[1])
    named = [(name, one) for name, one in zip(names, breaks, strict=True) if owner[one.scope] == share[0] - 1]
    files = tracked(root)
    with tempfile.TemporaryDirectory(prefix="break-points-") as scratch:
        pristine = Path(scratch) / "pristine"
        copy_files(root, files, pristine)
        sound = Path(scratch) / "sound"
        copy_files(pristine, files, sound)
        began = time.monotonic()
        if not passes(sound, target.steps, 600.0):
            return f"{target.file}: its proof fails on the tree as it stands, so no break can be judged"
        limit = max(60.0, 10 * (time.monotonic() - began))
        count = max(1, min(workers, len(named)))
        lots = [named[index::count] for index in range(count)]
        copies = [Path(scratch) / f"copy{index}" for index in range(count)]
        # The copies are made one after another, since many files written at once is what a desk's own guards slow or refuse.
        for copy in copies:
            copy_files(pristine, files, copy)
        with ThreadPoolExecutor(max_workers=count) as pool:
            passed = {name for part in pool.map(partial(ask, target, source, pristine, limit), copies, lots) for name in part}
    return [name for name, _ in named], passed, {scope for scope, index in owner.items() if index != share[0] - 1}


def verdict(root: Path, name: str, target: Target, workers: int, share: tuple[int, int] = (1, 1)) -> list[str]:
    """Everything wrong with one target, or with one share of it: a ledger that is missing or cannot be read, a proof that fails unbroken, or what the ledger and the run disagree on. A share judges the ledger's lines for the scopes it holds, and the first share those for a scope no share holds."""
    ledger = root / target.ledger
    if not ledger.is_file():
        return [f"{target.ledger}: missing; the target {name} has no ledger"]
    entries, problems = read_ledger(target.ledger, ledger.read_text(encoding="utf-8", errors="replace"))
    if problems:
        return problems
    run = campaign(root, target, workers, share)
    if isinstance(run, str):
        return [run]
    names, passed, elsewhere = run
    part = "" if share[1] == 1 else f", share {share[0]} of {share[1]}"
    print(f"{name}{part}: {len(names)} breaks of {target.file}, {len(names) - len(passed)} caught and {len(passed)} passed")
    here = {entry_name.split(" | ", 1)[0] for entry_name in names}
    return judge(target.ledger, names, passed, [entry for entry in entries if entry.scope in here or (share[0] == 1 and entry.scope not in elsewhere)])


def runs_of(targets: dict[str, Target]) -> list[str]:
    """The runs a workflow asks for, each a job of its own: a target by its name, or every share of a target whose run is cut, as the words this tool takes."""
    return [name if target.shares == 1 else f"{name} --share={place}/{target.shares}" for name, target in targets.items() for place in range(1, target.shares + 1)]


# A module that carries a break of every kind in its check code, with a proof, a helper only the proof reaches
# and a name nothing reaches, none of which is broken. A parameter and a local of the check code are named like
# those two and a function inside it like a third, and none of those names draws them in. One name of the module
# is reached only through another.
SAMPLE = b'''import re

LIMIT = 3
BOUNDS = (LIMIT, 9)
SHAPE = re.compile(r"^a|b+$")
UNREACHED = [1, 2]


def unused() -> int:
    """Nothing reaches this."""
    return 5


def count(values: list[int], found: dict[str, int], helper: int = 0) -> int:
    """Count."""
    if not values:
        return 0
    if len(values) > BOUNDS[0] and SHAPE.match("a"):
        found["many"] = 1
    UNREACHED = len([one for one in values if one])
    found.update(seen=UNREACHED + helper)
    return max(len(values), 0)


def helper() -> list[int]:
    """Only the proof reaches this."""
    return [0, 1]


def prove_count() -> int:
    """A proof, which is not broken."""
    return 0 if count(helper(), {}) == 2 else 1


def main() -> int:
    """Run."""
    def unused() -> int:
        return 7

    if prove_count():
        return unused()
    return count([1, 2], {})
'''
SAMPLE_NAMES = (
    "LIMIT | constant | 3 becomes 4",
    "BOUNDS | element | `LIMIT` dropped from a tuple of 2",
    "BOUNDS | element | `9` dropped from a tuple of 2",
    "BOUNDS | constant | 9 becomes 10",
    "SHAPE | pattern | anchor ^ dropped",
    "SHAPE | pattern | quantifier + after '^a|b' changed, the part may be absent",
    "SHAPE | pattern | anchor $ dropped",
    "SHAPE | pattern | alternative '^a' dropped",
    "SHAPE | pattern | alternative 'b+$' dropped",
    "count | constant | 0 becomes 1",
    "count | guard | the check `not values` never fires, so its return is lost",
    "count | branch | `not values` loses its not",
    "count | return | `return 0` gives back 1",
    'count | branch | the condition `len(values) > BOUNDS[0] and SHAPE.match("a")` negated',
    'count | condition | `len(values) > BOUNDS[0]` ignored in `len(values) > BOUNDS[0] and SHAPE.match("a")`',
    'count | condition | `SHAPE.match("a")` ignored in `len(values) > BOUNDS[0] and SHAPE.match("a")`',
    "count | branch | `len(values) > BOUNDS[0]` reads >= (boundary)",
    "count | branch | `len(values) > BOUNDS[0]` reads <= (opposite)",
    "count | constant | 0 becomes 1 #2",
    'count | side-effect | `found["many"] = 1` never happens',
    "count | constant | 1 becomes 2",
    "count | guard | the filter `one` lets everything through",
    "count | side-effect | `found.update(seen=UNREACHED + helper)` never happens",
    "count | argument | `seen=` dropped from `found.update(seen=UNREACHED + helper)`",
    "count | return | `return max(len(values), 0)` gives back 0",
    "count | argument | the first two arguments of `max(len(values), 0)` swapped",
    "count | constant | 0 becomes 1 #3",
    "main | return | `return 7` gives back 0",
    "main | constant | 7 becomes 8",
    "main | branch | the condition `prove_count()` negated",
    "main | guard | the check `prove_count()` never fires, so its return is lost",
    "main | return | `return unused()` gives back 0",
    "main | return | `return count([1, 2], {})` gives back 0",
    "main | argument | the first two arguments of `count([1, 2], {})` swapped",
    "main | element | `1` dropped from a list of 2",
    "main | element | `2` dropped from a list of 2",
    "main | constant | 1 becomes 2",
    "main | constant | 2 becomes 3",
)

# A tree of the selftest's own making. Its checker borrows a folder and a file of its own, a tracked file it
# removes with the two folders above it and one it changes, and gives each back, so a break that keeps one from
# coming back leaves the tree unfit for the next break. Its proof refuses such a tree, and a tree that holds the
# file git is told to ignore. One tracked file is gone from the tree, as a deleted file not yet committed is. A break that keeps the proof
# from running is caught by the words alone, and one that only changes the run's status by the status alone.
PLANTED_CHECK = '''import shutil
import sys
from pathlib import Path

WORDS = ["sound", "kept"]


def verdict(values):
    work = Path("work")
    work.mkdir()
    Path("mark.tmp").write_bytes(b"x")
    Path("README.md").write_bytes(b"busy\\n")
    held = Path("kept/deep/needed.txt").read_bytes()
    shutil.rmtree("kept")
    Path("kept/deep").mkdir(parents=True)
    Path("kept/deep/needed.txt").write_bytes(held)
    Path("README.md").write_bytes(b"idle\\n")
    Path("mark.tmp").unlink()
    work.rmdir()
    if not values:
        return 1
    print(WORDS[0])
    print("The family's shared law is one text and every carried copy matches its original.")
    return 0


def fit():
    return not Path("work").exists() and not Path("mark.tmp").exists() and not Path("ignored.tmp").exists() and Path("README.md").read_bytes() == b"idle\\n" and Path("kept/deep/needed.txt").is_file()


def prove_verdict():
    if not fit():
        return 3
    first = verdict([]) == 1
    second = verdict(["x"]) is not None
    if first and second and fit():
        print("The family audit's rules fire on every planted defect.")
        return 0
    return 1


def main():
    if "--selftest" in sys.argv:
        return prove_verdict()
    return verdict(["x"])


if __name__ == "__main__":
    sys.exit(main())
'''
PLANTED_FILES = {"scripts/audit_family.py": PLANTED_CHECK, "README.md": "idle\n", "kept/deep/needed.txt": "needed\n", "kept/gone.txt": "gone\n", ".gitignore": "ignored.tmp\nkept/\n", "ignored.tmp": "left by some other run\n"}
PLANTED_PASSES = (
    'WORDS | element | `"sound"` dropped from a list of 2',
    'WORDS | element | `"kept"` dropped from a list of 2',
    'verdict | side-effect | `Path("README.md").write_bytes(b"busy\\n")` never happens',
    "verdict | side-effect | `print(WORDS[0])` never happens",
    "verdict | constant | 0 becomes 1",
)
PLANTED_COUNT = 27


def wrong(message: str) -> int:
    """Report one thing the tool got wrong and count it."""
    print(f"WRONG: {message}")
    return 1


def ledger_of(names: tuple[str, ...]) -> str:
    """A ledger that accepts the breaks named, each for the selftest's own reason."""
    return "# A ledger of the selftest's own making.\n" + "".join(f"{name}\n    Accepted in the selftest's own tree.\n" for name in names)


def planted_tree(root: Path, ledger: str | None, extra: str = "", more: dict[str, str] | None = None) -> None:
    """Make the selftest's own tree in an empty folder: the checker and what it borrows, its ledger where one is given, a file git is told to ignore, two files tracked in a folder git is told to ignore, one of them then removed, a copy of this tool, one more file where the tree is to be unfit, and whatever more a proof asks for; all in a repository of its own."""
    files = {**PLANTED_FILES, **({} if ledger is None else {"scripts/breaks/family.txt": ledger}), **({extra: "unfit\n"} if extra else {}), **(more or {})}
    for rel, content in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(content.encode())
    (root / "scripts" / Path(__file__).name).write_bytes(Path(__file__).read_bytes())
    for words in (("init", "-q"), ("add", "-f", "kept/deep/needed.txt", "kept/gone.txt")):
        # The arguments are this script's own constants and git is the tool the family runs on.
        subprocess.run(["git", *words], cwd=root, env=quiet_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
    (root / "kept/gone.txt").unlink()


def held(root: Path) -> dict[str, bytes]:
    """Every file of a tree outside its repository's own folder, by its bytes."""
    return {path.relative_to(root).as_posix(): path.read_bytes() for path in sorted(root.rglob("*")) if path.is_file() and ".git" not in path.relative_to(root).parts}


def prove_kinds() -> int:
    """The lister names a break of every kind in a module's check code, in the file's order, a name reached only through another included, and none in a proof, in what only a proof reaches or in what nothing reaches, a parameter, a local or an inner function named like those notwithstanding; a statement among others is taken out with its lines, one alone in its block leaves pass, and a module with no entry has no break."""
    breaks = breaks_of(SAMPLE)
    names = names_of(breaks)
    failures = 0
    if tuple(names) != SAMPLE_NAMES:
        failures += wrong(f"the sample's breaks were named {[name for name in names if name not in SAMPLE_NAMES][:3]} beyond the expected ones, and {[name for name in SAMPLE_NAMES if name not in names][:3]} went unnamed, or their order changed")
    by_name = dict(zip(names, breaks, strict=True))
    whole = by_name.get("count | side-effect | `found.update(seen=UNREACHED + helper)` never happens")
    lone = by_name.get('count | side-effect | `found["many"] = 1` never happens')
    if whole is None or broken(SAMPLE, whole) != SAMPLE.replace(b"    found.update(seen=UNREACHED + helper)\n", b""):
        failures += wrong("a statement that stands among others was not taken out with its whole line")
    if lone is None or lone.new != b"pass":
        failures += wrong("a statement that stands alone in its block did not leave pass in its place")
    if breaks_of(b"LIMIT = 3\n"):
        failures += wrong("a module with no entry was given breaks, though nothing in it is reached")
    return failures


# The names of a run the ledger proof judges, one of them with a bar in its words, and the ones among them that passed.
JUDGED = (
    "a | constant | 1 becomes 2",
    "a | constant | 1 becomes 2 #2",
    "a | side-effect | `x()` never happens",
    "a | element | `1` dropped from a list of 1",
    "T | element | `str | None` dropped from a tuple of 2",
    "T | element | `2` dropped from a tuple of 2",
    "a | constant | 3 becomes 4",
)
JUDGED_PASSED = (JUDGED[1], JUDGED[3], JUDGED[4], JUDGED[5], JUDGED[6])
WHY = "\n    It changes nothing a run shows.\n"
EACH = WHY.join(JUDGED_PASSED) + WHY
UNLISTED = "\n    passes its proofs and stands on no line of LEDGER"
# Ledgers for that run, each with the findings it must raise, in order; none where the ledger and the run agree.
LEDGERS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (EACH, ()),
    ("# A comment.\r\n\r\n" + EACH.replace("\n", "\r\n"), ()),
    (f"{JUDGED[1]}{WHY}{JUDGED[3]}{WHY}{JUDGED[6]}{WHY}T | element | *{WHY}", ()),
    (f"{JUDGED[1]}{WHY}{JUDGED[3]}{WHY}{JUDGED[6]}{WHY}T | * | *{WHY}", ()),
    (f"T | element | *{WHY}", (f"{JUDGED[1]}{UNLISTED}", f"{JUDGED[3]}{UNLISTED}", f"{JUDGED[6]}{UNLISTED}")),
    (EACH.removesuffix(JUDGED[6] + WHY), (f"{JUDGED[6]}{UNLISTED}",)),
    (EACH + JUDGED[0] + WHY, (f"LEDGER:11: {JUDGED[0]} is caught by the proofs now",)),
    (EACH + "a | constant | 9 becomes 10" + WHY, ("LEDGER:11: a | constant | 9 becomes 10 names no break of the file as it stands",)),
    (EACH + "a | side-effect | *" + WHY, ("LEDGER:11: a | side-effect | * covers no break that passes",)),
    (EACH.removesuffix(WHY) + "\n", (f"LEDGER:9: {JUDGED[6]} is given no reason",)),
    (EACH + JUDGED[1] + WHY, (f"LEDGER:11: {JUDGED[1]} stands on the ledger twice",)),
    ("    A reason with nothing above it.\n" + EACH, ("LEDGER:1: a reason stands under no break",)),
    ("words that name no break\n" + EACH, ("LEDGER:1: a line at the margin names a break by its scope, its kind and its words",)),
    (EACH + "a | * | 1 becomes 2" + WHY, ("LEDGER:11: a line at the margin names a break by its scope, its kind and its words",)),
)


def prove_ledger() -> int:
    """A ledger that accepts exactly the breaks that pass raises nothing, by a line each or by a star, with comments and either line ending, and each way a ledger can be unreadable or disagree with a run raises its findings and no other; a line covers the one break it names and a star the one scope it names."""
    failures = 0
    for text, needles in LEDGERS:
        entries, problems = read_ledger("LEDGER", text)
        problems = problems or judge("LEDGER", list(JUDGED), set(JUDGED_PASSED), entries)
        if len(problems) != len(needles) or any(needle not in problem for needle, problem in zip(needles, problems, strict=False)):
            failures += wrong(f"the ledger {text[:60]!r} was to raise {needles} and raised {problems[:3]}")
    return failures


def prove_campaign() -> int:
    """Over a tree of the proof's own making, the breaks the proof catches are caught and the ones it lets pass are named, which takes a folder, a changed file and a removed one that a break left behind being put right before the next is asked, the ignored file never being copied and the tracked one always; the tree itself is left byte for byte, and git's own variables in the environment mislead nothing."""
    kept = os.environ.get("GIT_DIR")
    with tempfile.TemporaryDirectory() as scratch:
        root = Path(scratch)
        planted_tree(root, "")
        before = held(root)
        os.environ["GIT_DIR"] = str(root / "nowhere")
        try:
            run = campaign(root, TARGETS["family"], 1)
        finally:
            os.environ.pop("GIT_DIR")
            os.environ.update({} if kept is None else {"GIT_DIR": kept})
        after = held(root)
    if isinstance(run, str):
        return wrong(f"the planted tree could not be judged: {run}")
    names, passed, elsewhere = run
    failures = 0
    if elsewhere:
        failures += wrong(f"a whole run left the scopes {sorted(elsewhere)} to another share")
    if len(names) != PLANTED_COUNT or passed != set(PLANTED_PASSES):
        failures += wrong(f"of {len(names)} breaks in the planted tree, {sorted(passed - set(PLANTED_PASSES))} passed that the proof catches and {sorted(set(PLANTED_PASSES) - passed)} were caught that it lets pass")
    if before != after:
        failures += wrong(f"the planted tree was changed by the run: {sorted(name for name in before.keys() | after.keys() if before.get(name) != after.get(name))[:3]}")
    return failures


def prove_refusals() -> int:
    """A tree whose proof fails before any break is made, and a tree that keeps its repository somewhere else, are each refused with the reason and judged no further."""
    failures = 0
    with tempfile.TemporaryDirectory() as scratch:
        planted_tree(Path(scratch), "", extra="work/left.txt")
        unfit = campaign(Path(scratch), TARGETS["family"], 1)
    if not isinstance(unfit, str) or "its proof fails on the tree as it stands" not in unfit:
        failures += wrong(f"a tree whose proof fails unbroken was judged: {unfit!r}")
    with tempfile.TemporaryDirectory() as scratch:
        (Path(scratch) / "scripts").mkdir()
        (Path(scratch) / "scripts/audit_family.py").write_bytes(PLANTED_CHECK.encode())
        (Path(scratch) / ".git").write_bytes(b"gitdir: somewhere/else\n")
        linked = campaign(Path(scratch), TARGETS["family"], 1)
    if not isinstance(linked, str) or "keeps its repository somewhere else" not in linked:
        failures += wrong(f"a tree that keeps its repository somewhere else was judged: {linked!r}")
    return failures


# A target of the selftest's own whose text stands in two places, with a proof that runs the second and needs a command that ends clean.
PLANTED_CARRY = "carried/audit_family.py"
CARRIED = Target(
    "scripts/audit_family.py",
    ((("{python}", PLANTED_CARRY, "--selftest"), "The family audit's rules fire on every planted defect."), (("{python}", PLANTED_CARRY), FAMILY_RUN[1])),
    "scripts/breaks/family.txt",
    carries=(PLANTED_CARRY,),
    needs=(("{python}", "-c", "pass"),),
)


def prove_carries() -> int:
    """A break is made in every place that holds a target's text, so a proof that runs a carried copy catches what the file's own proof catches; and a tree is refused, with the reason, where a carried copy is missing or holds another text, and where a command the proof needs fails or is no command."""
    failures = 0
    with tempfile.TemporaryDirectory() as scratch:
        planted_tree(Path(scratch), "", more={PLANTED_CARRY: PLANTED_CHECK})
        run = campaign(Path(scratch), CARRIED, 1)
    if isinstance(run, str) or len(run[0]) != PLANTED_COUNT or run[1] != set(PLANTED_PASSES):
        failures += wrong(f"a proof that runs the carried copy was to pass {len(PLANTED_PASSES)} of {PLANTED_COUNT} breaks, and the run said {run if isinstance(run, str) else (len(run[0]), sorted(run[1]))!r}")
    refusals: tuple[tuple[dict[str, str], Target, str], ...] = (
        ({}, CARRIED, f"{PLANTED_CARRY}: does not hold the text of scripts/audit_family.py"),
        ({PLANTED_CARRY: PLANTED_CHECK + "# A line of its own.\n"}, CARRIED, f"{PLANTED_CARRY}: does not hold the text of scripts/audit_family.py"),
        ({}, Target(CARRIED.file, CARRIED.steps, CARRIED.ledger, needs=(("{python}", "-c", "raise SystemExit(1)"),)), "its proof needs `{python} -c raise SystemExit(1)` to end clean in this tree"),
        ({}, Target(CARRIED.file, CARRIED.steps, CARRIED.ledger, needs=(("a-command-no-machine-holds",),)), "its proof needs `a-command-no-machine-holds` to end clean in this tree"),
    )
    for more, target, needle in refusals:
        with tempfile.TemporaryDirectory() as scratch:
            planted_tree(Path(scratch), "", more=more)
            refused = campaign(Path(scratch), target, 1)
        if not isinstance(refused, str) or needle not in refused:
            failures += wrong(f"a tree that was to be refused with {needle!r} was answered {refused if isinstance(refused, str) else 'with a run'!r}")
    return failures


def planted_halves() -> list[list[str]]:
    """The planted tree's breaks by name as two shares hold them."""
    names = names_of(breaks_of(PLANTED_CHECK.encode()))
    owner = dealt(names, 2)
    return [[name for name in names if owner[name.split(" | ", 1)[0]] == place] for place in (0, 1)]


def prove_shares() -> int:
    """Scopes are dealt whole, the largest first and each to the lightest share, whatever order the names come in; two shares of the planted tree's run ask every break once between them, pass between them what the whole run passes, and each names the scopes the other holds; and the runs a workflow asks for are a target's name or each of its shares."""
    failures = 0
    names = ["a | k | 1", "a | k | 2", "a | k | 3", "b | k | 1", "b | k | 2", "c | k | 1", "c | k | 2", "d | k | 1"]
    if dealt(names, 2) != {"a": 0, "b": 1, "c": 1, "d": 0} or dealt(names[::-1], 2) != dealt(names, 2) or dealt(names, 1) != dict.fromkeys("abcd", 0) or dealt(names, 3) != {"a": 0, "b": 1, "c": 2, "d": 1}:
        failures += wrong(f"eight breaks of four scopes were dealt {dealt(names, 2)} to two shares, {dealt(names, 3)} to three and {dealt(names, 1)} to one")
    halves = planted_halves()
    with tempfile.TemporaryDirectory() as scratch:
        planted_tree(Path(scratch), "")
        runs = [campaign(Path(scratch), TARGETS["family"], 1, (place, 2)) for place in (1, 2)]
    for place, (run, half) in enumerate(zip(runs, halves, strict=True)):
        other = {name.split(" | ", 1)[0] for name in halves[1 - place]}
        if isinstance(run, str) or run[0] != half or run[1] != set(half) & set(PLANTED_PASSES) or run[2] != other:
            failures += wrong(f"share {place + 1} of 2 over the planted tree was to ask {len(half)} breaks, pass {sorted(set(half) & set(PLANTED_PASSES))} and leave {sorted(other)} to the other, and the run said {run if isinstance(run, str) else (len(run[0]), sorted(run[1]), sorted(run[2]))!r}")
    if not all(halves) or sorted(halves[0] + halves[1]) != sorted(names_of(breaks_of(PLANTED_CHECK.encode()))):
        failures += wrong("two shares of the planted tree do not hold every break once between them, or one holds none")
    cut = {"one": Target("a.py", (), "a.txt"), "cut": Target("b.py", (), "b.txt", shares=3)}
    if runs_of(cut) != ["one", "cut --share=1/3", "cut --share=2/3", "cut --share=3/3"]:
        failures += wrong(f"a target and a target cut in three were to be four runs, and were named {runs_of(cut)}")
    return failures


# A lister of the selftest's own, which prints what this tool lists for the file it is handed, so a target that
# names it must be judged exactly as the same target without it; and what it prints instead where it is to be refused.
PLANTED_LISTER = "scripts/list_breaks.py"
LISTER = '''import json
import sys

sys.path.insert(0, "scripts")
import break_points

SAID
source = open(sys.argv[1], "rb").read()
print(json.dumps([{"kind": one.kind, "line": one.line, "start": one.start, "end": one.end, "new": one.new.decode(), "note": one.note, "scope": one.scope} for one in break_points.breaks_of(source)]))
'''
LISTING = Target("scripts/audit_family.py", ((("{python}", "scripts/audit_family.py", "--selftest"), "The family audit's rules fire on every planted defect."), FAMILY_RUN), "scripts/breaks/family.txt", lister=("{python}", PLANTED_LISTER))


def prove_lister() -> int:
    """A target that names a lister is judged by the breaks the lister prints, which for a lister that prints this tool's own listing is the judgment the tool makes alone; and a lister that fails, prints no list, prints a list with a word missing, names a span past the file's end or a break that changes nothing, or cannot be run, stops the run with the reason."""
    failures = 0
    with tempfile.TemporaryDirectory() as scratch:
        planted_tree(Path(scratch), "", more={PLANTED_LISTER: LISTER.replace("SAID\n", "")})
        run = campaign(Path(scratch), LISTING, 1)
    if isinstance(run, str) or len(run[0]) != PLANTED_COUNT or run[1] != set(PLANTED_PASSES):
        failures += wrong(f"a target listed by a lister was to pass {len(PLANTED_PASSES)} of {PLANTED_COUNT} breaks, and the run said {run if isinstance(run, str) else (len(run[0]), sorted(run[1]))!r}")
    past = 'print(json.dumps([{"kind": "constant", "line": 1, "start": 0, "end": 10 ** 9, "new": "", "note": "planted past the end", "scope": "x"}]))\nsys.exit(0)'
    same = 'print(json.dumps([{"kind": "constant", "line": 1, "start": 0, "end": 0, "new": "", "note": "planted to change nothing", "scope": "x"}]))\nsys.exit(0)'
    short = 'print(json.dumps([{"kind": "constant", "line": 1, "start": 0, "end": 1, "new": "", "note": "planted without a scope"}]))\nsys.exit(0)'
    refusals: tuple[tuple[str, tuple[str, ...], str], ...] = (
        ("sys.exit(3)", LISTING.lister, "ended with status 3"),
        ('print("no list")\nsys.exit(0)', LISTING.lister, "printed no list of breaks this tool can read"),
        ('print(json.dumps({"kind": "constant"}))\nsys.exit(0)', LISTING.lister, "printed no list of breaks this tool can read"),
        (short, LISTING.lister, "printed no list of breaks this tool can read"),
        (past, LISTING.lister, "named a break this file cannot take, `planted past the end`"),
        (same, LISTING.lister, "named a break this file cannot take, `planted to change nothing`"),
        ("", ("a-command-no-machine-holds",), "could not be run to its end"),
    )
    for said, lister, needle in refusals:
        with tempfile.TemporaryDirectory() as scratch:
            planted_tree(Path(scratch), "", more={PLANTED_LISTER: LISTER.replace("SAID", said)})
            refused = campaign(Path(scratch), Target(LISTING.file, LISTING.steps, LISTING.ledger, lister=lister), 1)
        if not isinstance(refused, str) or needle not in refused:
            failures += wrong(f"a lister that was to be refused with {needle!r} was answered {refused if isinstance(refused, str) else 'with a run'!r}")
    return failures


# A step and a need that end clean only where they can read nothing.
READS_NOTHING: tuple[str, ...] = ("{python}", "-c", "import sys; sys.exit(1 if sys.stdin.read() else 0)")


def prove_no_input() -> int:
    """With words waiting on this process's own input, a step that fails on anything it can read passes, and so does a need, since each is handed no input; the process's input is put back as it was."""
    reader, writer = os.pipe()
    os.write(writer, b"planted\n")
    os.close(writer)
    kept = os.dup(0)
    os.dup2(reader, 0)
    try:
        with tempfile.TemporaryDirectory() as scratch:
            planted_tree(Path(scratch), "")
            step = passes(Path(scratch), ((READS_NOTHING, ""),), 60.0)
            need = unmet(Path(scratch), Target(TARGETS["family"].file, (), "", needs=(READS_NOTHING,)))
    finally:
        os.dup2(kept, 0)
        os.close(kept)
        os.close(reader)
    failures = 0
    if not step:
        failures += wrong("a step read the input of the run that asked it")
    if need:
        failures += wrong(f"a need read the input of the run that asked it, and the tree was refused: {need}")
    return failures


def prove_red_exit() -> int:
    """A copy of this tool in a tree of the proof's own making ends clean and counts its breaks where the ledger accepts every one that passes, and names what is wrong and ends with a failing status where the ledger lacks a line, is missing or cannot be read, where the tree is unfit, where a target has no ledger, and where a word is no target or option; asked to list, it prints the breaks and runs nothing, and asked for its runs, it names each; asked for one share of two, it counts that share's breaks and judges the ledger's lines for that share's scopes alone, the first share judging a line whose scope no share holds."""
    whole, short = ledger_of(PLANTED_PASSES), ledger_of(PLANTED_PASSES[:-1])
    halves = planted_halves()
    said = [f"family, share {place + 1} of 2: {len(half)} breaks of scripts/audit_family.py, {len(half) - len(set(half) & set(PLANTED_PASSES))} caught and {len(set(half) & set(PLANTED_PASSES))} passed" for place, half in enumerate(halves)]
    lacked = 1 + next(place for place, half in enumerate(halves) if PLANTED_PASSES[-1] in half)
    caught = next(name for name in halves[1] if name not in PLANTED_PASSES)
    stale, ghost = whole + ledger_of((caught,)).split("\n", 1)[1], whole + ledger_of(("ghost | constant | 1 becomes 2",)).split("\n", 1)[1]
    counted = f"family: {PLANTED_COUNT} breaks of scripts/audit_family.py, {PLANTED_COUNT - len(PLANTED_PASSES)} caught and {len(PLANTED_PASSES)} passed"
    runs: tuple[tuple[str | None, str, tuple[str, ...], int, tuple[str, ...]], ...] = (
        (whole, "", ("family", "--workers=2"), 0, (counted, "Every break the proofs let pass is a judged one.")),
        (short, "", ("family", "--workers=1"), 1, (f"{PLANTED_PASSES[-1]}\n    passes its proofs and stands on no line of scripts/breaks/family.txt", "1 problem(s). A break passes that nobody judged, or a ledger names what is no longer so.")),
        (whole, "", (), 1, (counted, *(f"{target.ledger}: missing; the target {name} has no ledger" for name, target in TARGETS.items() if name != "family"), f"{len(TARGETS) - 1} problem(s).")),
        (whole, "", ("--targets",), 0, (json.dumps(runs_of(TARGETS)),)),
        (whole, "", ("family", "--share=1/2", "--workers=1"), 0, (said[0], "Every break the proofs let pass is a judged one.")),
        (whole, "", ("family", "--share=2/2"), 0, (said[1], "Every break the proofs let pass is a judged one.")),
        (short, "", ("family", f"--share={lacked}/2"), 1, (f"{PLANTED_PASSES[-1]}\n    passes its proofs and stands on no line of scripts/breaks/family.txt", "1 problem(s).")),
        (short, "", ("family", f"--share={3 - lacked}/2"), 0, (said[2 - lacked], "Every break the proofs let pass is a judged one.")),
        (stale, "", ("family", "--share=2/2"), 1, (f"{caught} is caught by the proofs now", "1 problem(s).")),
        (stale, "", ("family", "--share=1/2"), 0, (said[0], "Every break the proofs let pass is a judged one.")),
        (ghost, "", ("family", "--share=1/2"), 1, ("ghost | constant | 1 becomes 2 names no break of the file as it stands", "1 problem(s).")),
        (ghost, "", ("family", "--share=2/2"), 0, (said[1], "Every break the proofs let pass is a judged one.")),
        (whole, "", ("family", "--share=0/2"), 1, ("--share=0/2: not a target or an option of this tool",)),
        (whole, "", ("family", "--share=3/2"), 1, ("--share=3/2: not a target or an option of this tool",)),
        (whole, "", ("family", "--share=1/0"), 1, ("--share=1/0: not a target or an option of this tool",)),
        (whole, "", ("family", "--share=x"), 1, ("--share=x: not a target or an option of this tool",)),
        (whole, "", ("family", "--share"), 1, ("--share: not a target or an option of this tool",)),
        (whole, "", ("family", "--workers"), 1, ("--workers: not a target or an option of this tool",)),
        (None, "", ("family",), 1, ("scripts/breaks/family.txt: missing; the target family has no ledger",)),
        ("words that name no break\n", "", ("family",), 1, ("scripts/breaks/family.txt:1: a line at the margin names a break",)),
        (whole, "work/left.txt", ("family",), 1, ("scripts/audit_family.py: its proof fails on the tree as it stands",)),
        (whole, "", ("planted",), 1, ("planted: not a target or an option of this tool",)),
        (whole, "", ("family", "--workers=0"), 1, ("--workers=0: not a target or an option of this tool",)),
        (whole, "", ("family", "--wokers=2"), 1, ("--wokers=2: not a target or an option of this tool",)),
        (whole, "", ("family", "--workers=x"), 1, ("--workers=x: not a target or an option of this tool",)),
        (whole, "", ("--list", "family"), 0, (f"{PLANTED_PASSES[0]}\n",)),
    )
    failures = 0
    for ledger, extra, words, status, needles in runs:
        with tempfile.TemporaryDirectory() as scratch:
            planted_tree(Path(scratch), ledger, extra)
            # The interpreter is this one and the script is this file's own copy.
            done = subprocess.run([sys.executable, f"scripts/{Path(__file__).name}", *words], cwd=scratch, env=quiet_env(), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        if done.returncode != status or any(needle not in done.stdout for needle in needles) or "Traceback" in done.stderr or ("--list" in words and "caught" in done.stdout):
            failures += wrong(f"a copy of the tool asked for {' '.join(words) or 'every target'} was to end with status {status} and say {needles}; it ended with {done.returncode} and said {(done.stderr or done.stdout).strip()[-300:]!r}")
    return failures


def selftest() -> int:
    """The lister names every kind of break and no proof's code, each agreement and disagreement of a ledger and a run is read rightly, a campaign over a tree of its own making catches and passes what it must and leaves the tree alone, an unfit tree is refused, a text kept in two places is broken in both, a run is cut into shares that judge a ledger between them, a target's own lister is believed only as far as the file bears it out, a step reads nothing of the run's own input, and a run that finds something ends with a failing status."""
    failures = prove_kinds() + prove_ledger() + prove_campaign() + prove_refusals() + prove_carries() + prove_shares() + prove_lister() + prove_no_input() + prove_red_exit()
    if failures:
        print(f"{failures} proof(s) of the tool failed.")
        return 1
    print("The tool lists, asks, judges and fails as it should.")
    return 0


def speak_utf8() -> None:
    """Make what this run prints UTF-8 whatever the machine's own encoding, so a line that quotes the tree is never one the console cannot carry."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


# A share as the command names it, its place among its count, each a number from one up.
SHARE = re.compile(r"([1-9]\d*)/([1-9]\d*)")


def strangers(names: list[str], options: list[str]) -> list[str]:
    """Each word of a command that is no target of this tool and no option of it, an option whose value it cannot take among them."""
    strange = [name for name in names if name not in TARGETS]
    for word in options:
        key, _, value = word.partition("=")
        found = SHARE.fullmatch(value)
        known = word in ("--list", "--targets") or (key == "--workers" and value.isdigit() and int(value) >= 1) or (key == "--share" and found is not None and int(found.group(1)) <= int(found.group(2)))
        if not known:
            strange.append(word)
    return strange


def main() -> int:
    """Break each target named, or every target, whole or one share of it, and hold what its proofs let pass to its ledger; or print the breaks, or the runs a workflow asks for; or prove the tool."""
    speak_utf8()
    words = sys.argv[1:]
    if "--selftest" in words:
        return selftest()
    names = [word for word in words if not word.startswith("--")] or list(TARGETS)
    options = [word for word in words if word.startswith("--")]
    strange = strangers(names, options)
    if strange:
        print(f"{', '.join(strange)}: not a target or an option of this tool; the targets are {', '.join(TARGETS)}, and the options --list, --targets, --workers=N, --share=K/N and --selftest")
        return 1
    if "--targets" in options:
        print(json.dumps(runs_of(TARGETS)))
        return 0
    if "--list" in options:
        for name in names:
            listing = breaks_for(ROOT, TARGETS[name], (ROOT / TARGETS[name].file).read_bytes())
            if isinstance(listing, str):
                print(listing)
                return 1
            print("\n".join(names_of(listing)))
        return 0
    workers = [int(word.removeprefix("--workers=")) for word in options if word.startswith("--workers=")]
    shares = [(int(place), int(count)) for place, _, count in (word.removeprefix("--share=").partition("/") for word in options if word.startswith("--share="))]
    problems = [problem for name in names for problem in verdict(ROOT, name, TARGETS[name], workers[-1] if workers else os.cpu_count() or 1, shares[-1] if shares else (1, 1))]
    for problem in problems:
        print(problem)
    if problems:
        print(f"\n{len(problems)} problem(s). A break passes that nobody judged, or a ledger names what is no longer so.")
        return 1
    print("Every break the proofs let pass is a judged one.")
    return 0


if __name__ == "__main__":
    sys.exit(main())

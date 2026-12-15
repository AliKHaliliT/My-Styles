"""Start a design's plan from the chains the treasury's study of design holds.

Study 0007 holds, for each field of design it read, the field's own steps and checks in the
order the work runs. A project built from the design style starts from one or more of them:
this tool copies the chains of the fields named into the project's docs/CHAIN.md, one table
for each field, stamped with the commit of this repository the study was read at. From that
line on the file is the project's own. Every row ends with a cell the project fills, where
the step lives in its tree or why it is left out, and nothing ever compares the file with the
study again, because the study suggests and the project decides.

    python scripts/take_chain.py --list
    python scripts/take_chain.py <project> "<field>" ["<field>" ...] [--replace]
    python scripts/take_chain.py --fields <file>

The first form names every field the study holds a chain for. The second writes the plan, and
refuses to write over a plan that exists unless --replace says the old one is given up. The
third writes the list of fields the design style carries, which the family audit holds to the
study's own headings. A field's section that does not read whole, entry for entry, is refused
and never copied in part.
"""

import argparse
import io
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STUDY = "treasury/0007-design-as-code"
STUDY_URL = "https://github.com/AliKHaliliT/My-Styles/blob/main/treasury/0007-design-as-code"
# The files of the study that are no chain file: its research record, its findings, its dated table of programs and its guide.
NOT_CHAINS = ("01-", "02-", "12-", "HOW-TO-USE")
FIELD = re.compile(r"^## (.+)$", re.MULTILINE)
NUMBERED = re.compile(r"^\d+\. \*\*", re.MULTILINE)
ENTRY = re.compile(
    r"^(?P<number>\d+)\. \*\*(?P<name>.+?)\*\*(?:, also .+?)?: (?P<stage>specify|concept|detail|verify|release|across),"
    r" (?P<role>[a-z]+), (?P<who>program|judgment|signoff)\. (?P<rest>.+)$",
    re.MULTILINE,
)
LISTS = re.compile(r" (?:Takes|Yields|Reports|Governed by|Chosen among): ")
UNDECIDED = "Undecided."


class Refusal(Exception):
    """A plan the tool will not write, with the reason."""


def chain_files(root: Path) -> list[Path]:
    """The study's chain files in their order, shared practice first."""
    return sorted(path for path in (root / STUDY).glob("*.md") if not path.name.startswith(NOT_CHAINS))


def fields(root: Path) -> dict[str, tuple[str, str]]:
    """Every field the study holds a chain for, in the study's order, with the file it stands in and its section's text."""
    found: dict[str, tuple[str, str]] = {}
    for path in chain_files(root):
        parts = FIELD.split(path.read_text(encoding="utf-8", errors="replace"))
        for name, body in zip(parts[1::2], parts[2::2], strict=True):
            found[name.strip()] = (path.name, body)
    return found


def section(name: str, body: str) -> tuple[str, list[tuple[str, str, str, str, str, str]]]:
    """A field's opening paragraph and its entries, each a number, a name, a stage, a role, who does it and what it is; refused unless every entry reads."""
    opening = " ".join(body.split("Order from:", maxsplit=1)[0].split())
    entries = [
        (str(found["number"]), str(found["name"]), str(found["stage"]), str(found["role"]), str(found["who"]), LISTS.split(str(found["rest"]))[0].strip())
        for found in ENTRY.finditer(body)
    ]
    numbered = len(NUMBERED.findall(body))
    if not entries or len(entries) != numbered or [entry[0] for entry in entries] != [str(position) for position in range(1, numbered + 1)]:
        raise Refusal(f"the study's section on {name} holds {numbered} numbered entries and {len(entries)} of them read; the study's form has moved, and a chain is copied whole or not at all")
    return opening, entries


def cell(text: str) -> str:
    """A text as one cell of a table."""
    return text.replace("|", "\\|")


def plan(root: Path, names: list[str], commit: str) -> str:
    """The plan of a design, the chains of the fields named, each a table whose last cell the project fills."""
    held = fields(root)
    unknown = [name for name in names if name not in held]
    if unknown:
        raise Refusal(f"the study holds no chain for {', '.join(unknown)}; --list names every field it holds, spelled as it must be given")
    lines = [
        "# The Chain",
        "",
        (
            "The plan of this design, the steps and checks it runs from its brief to the maker's package. It was copied from study 0007 of the My-Styles treasury"
            f" as the study stood at commit `{commit}`, for the fields named below, and from this line on it is this project's own. A row is kept, changed, added or"
            " dropped as the work decides, and no check compares this file with the study. The last cell of a row is the project's answer for it, where the step"
            " lives in this tree, the record that decided it, or why it is left out."
        ),
        "",
        (
            "A row gives the entry's name in the study, its stage, its role and who does it, a program, a person's judgment or the signoff of a named authority, then what it is."
            " A check's cell also says what a clean result shows and what it does not show, and that second sentence is where a requirement's own account of what a pass"
            " does not show starts from. The study's entry holds more, the other names the step goes by, the files it takes and yields, the quantities it reports and"
            " the standards that govern it."
        ),
    ]
    for name in names:
        opening, entries = section(name, held[name][1])
        lines += ["", f"## {name}", "", opening, "", "| # | Entry | Stage | Role | Who | What it is | Here |", "| --- | --- | --- | --- | --- | --- | --- |"]
        lines += [f"| {number} | {cell(entry)} | {stage} | {role} | {who} | {cell(gloss)} | {UNDECIDED} |" for number, entry, stage, role, who, gloss in entries]
    return "\n".join(lines) + "\n"


def field_list(root: Path) -> str:
    """The list of fields the design style carries, every field of the study with the chain file it stands in."""
    held = fields(root)
    for name, (_, body) in held.items():
        section(name, body)
    shared = chain_files(root)[0].name
    lines = [
        "# The Fields",
        "",
        (
            "The fields of design the family's treasury holds a chain for, as its study of design lists them. Part of the rules of design, [DESIGN.md](DESIGN.md), and frozen with"
            " them: owned by the style, changed only inside the template, never edited in a project built from it. Read when starting a design."
        ),
        "",
        (
            "A chain is a field's own steps and checks in the order the work runs, each with who does it, a program, a person's judgment or the signoff of a named authority,"
            " and each check with what a clean result shows and what it does not show. It is a suggestion and never a rule. The start tool in the family's repository copies the"
            " chains of the fields a project names into the project's own plan, and from that line on the plan is the project's to change."
        ),
        "",
        (
            f"The first {sum(1 for file, _ in held.values() if file == shared)} rows are practices every field shares, how a requirement is written and verified, how a change is controlled, how a tolerance is stated, how a"
            " file is handed over and how a simulation earns belief. A project reads them beside its own field's chain. A field this list does not hold starts from the five steps"
            " every field shares, the brief, the concept, the description of the design, its simulation and the package for the maker, and from those shared practices."
            f" The study also holds a [dated table of the programs]({STUDY_URL}/12-what-a-program-can-run.md) a field's steps can be run with. That table was true on its date,"
            " and it is checked before it is relied on."
        ),
        "",
        "| Field | Chain file |",
        "| --- | --- |",
    ]
    lines += [f"| {cell(name)} | [{file}]({STUDY_URL}/{file}) |" for name, (file, _) in held.items()]
    return "\n".join(lines) + "\n"


def take(root: Path, project: Path, names: list[str], replace: bool) -> Path:
    """Write the plan into the project's docs folder and give the file written."""
    target = project / "docs" / "CHAIN.md"
    if not (project / "docs").is_dir():
        raise Refusal(f"{project} holds no docs folder; a plan is written into a project built from the design style")
    if target.exists() and not replace:
        raise Refusal(f"{target} already holds a plan; --replace gives the old one up, which is how a new project replaces the demo's")
    done = subprocess.run(["git", "rev-parse", "--short=12", "HEAD"], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    if done.returncode != 0 or not done.stdout.strip():
        raise Refusal("this repository names no commit to stamp the plan with; the study is read from a checkout of the family's repository")
    target.write_text(plan(root, names, done.stdout.strip()), encoding="utf-8", newline="\n")
    return target


def speak_utf8() -> None:
    """Make what this run prints UTF-8 whatever the machine's own encoding, so a line that quotes the tree is never one the console cannot carry."""
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")


def main() -> int:
    """List the fields, write a project's plan from the chains of the fields it names, or write the list the design style carries."""
    speak_utf8()
    parser = argparse.ArgumentParser(description="Start a design's plan from the chains the treasury's study of design holds.")
    parser.add_argument("project", nargs="?", type=Path, help="the project whose docs/CHAIN.md is written")
    parser.add_argument("names", nargs="*", metavar="field", help="a field of the study, spelled as --list gives it")
    parser.add_argument("--list", action="store_true", help="name every field the study holds a chain for")
    parser.add_argument("--fields", type=Path, metavar="FILE", help="write the list of fields the design style carries")
    parser.add_argument("--replace", action="store_true", help="write over a plan that exists, giving the old one up")
    arguments = parser.parse_args()
    try:
        if arguments.list:
            print("\n".join(fields(ROOT)))
        elif arguments.fields is not None:
            arguments.fields.write_text(field_list(ROOT), encoding="utf-8", newline="\n")
            print(f"Wrote {arguments.fields}, {len(fields(ROOT))} fields.")
        elif arguments.project is not None and arguments.names:
            written = take(ROOT, arguments.project, arguments.names, arguments.replace)
            print(f"Wrote {written}. Every row's last cell reads {UNDECIDED} until the project answers it.")
        else:
            parser.print_help()
            return 2
    except Refusal as refusal:
        print(f"REFUSED: {refusal}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

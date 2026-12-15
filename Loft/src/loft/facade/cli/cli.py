import argparse
from collections.abc import Callable

from pydantic import BaseModel

from loft.domain.exceptions import BenchException, ToolMissingError
from loft.facade.bench import Bench, BenchBuilder

_DONE, _FAILED, _NOT_RUN = 0, 1, 2


def build_parser() -> argparse.ArgumentParser:

    """

    Builds the argument parser for the console entry point.


    Parameters
    ----------
    None.


    Returns
    -------
    argparse.ArgumentParser
        The configured parser.


    Raises
    ------
    None.

    """

    parser = argparse.ArgumentParser(
        prog="loft",
        description="Measure the design in this folder, or write its package for the maker.",
    )
    parser.add_argument("--design", default="design", help="The folder holding the design's text files")
    parser.add_argument("--tools", default="tools.toml", help="The tools ledger naming the programs to run")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("measure", help="Print every measure the bench takes on the design")
    package = commands.add_parser("package", help="Write the maker's package into a folder")
    package.add_argument("folder", help="The folder to write into, created when it does not exist")

    return parser


def _print_measures(take: Callable[[], BaseModel]) -> int:

    """

    Prints one report's measures, or the line that says its tool is missing.

    """

    try:
        report = take()
    except ToolMissingError as error:
        print(f"not run: {error}")
        return _NOT_RUN

    for name, value in report.model_dump().items():
        print(f"{name} = {value!r}")

    return _DONE


def _run(bench: Bench, arguments: argparse.Namespace) -> int:

    """

    Runs the command the arguments name against the bench.

    """

    if arguments.command == "package":
        report = bench.package(arguments.folder)
        for name in report.files:
            print(f"{report.folder}/{name}")
        return _DONE

    return max(_print_measures(bench.filter_report), _print_measures(bench.case_report))


def main(argv: list[str] | None = None) -> int:

    """

    Entry point for the console script and module execution.


    Parameters
    ----------
    argv : list[str] | None, optional
        The argument vector; None defers to sys.argv.


    Returns
    -------
    exit_code : int
        0 when the command ran whole, 1 when the design or a tool failed, 2 when a tool is missing and a part was not run.


    Raises
    ------
    None.

    """

    arguments = build_parser().parse_args(argv)

    try:
        bench = BenchBuilder().with_design_folder(arguments.design).with_tools_file(arguments.tools).build()
        return _run(bench, arguments)
    except ToolMissingError as error:
        print(f"not run: {error}")
        return _NOT_RUN
    except BenchException as error:
        print(f"failed: {error}")
        return _FAILED

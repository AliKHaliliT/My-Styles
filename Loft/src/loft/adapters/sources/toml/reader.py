import shutil
import tomllib
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from loft.domain.exceptions import DesignError, ToolMissingError
from loft.domain.schemas.circuit import LowPassFilter
from loft.domain.schemas.design import Design
from loft.domain.schemas.enclosure import Board, Case


def _table(path: Path) -> dict[str, Any]:

    """

    Reads one TOML file as a table.


    Parameters
    ----------
    path : Path
        The file to read.


    Returns
    -------
    table : dict[str, Any]
        The file's content as TOML parsed it.


    Raises
    ------
    DesignError
        If the file is missing, or is not UTF-8 text that parses as TOML.

    """

    try:
        return tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise DesignError(f"The file is missing: '{path}'") from error
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as error:
        raise DesignError(f"The file cannot be read as TOML: '{path}': {error}") from error


def read_design(folder: Path) -> Design:

    """

    Reads the design from the three text files that state it.


    Usage
    -----
    The design is whatever these files say, and nothing in the package holds
    a second copy of any number in them. A folder other than the project's
    own is how a check is run against a deliberately broken design.
    ```python
    from pathlib import Path

    from loft.adapters.sources.toml import read_design

    design = read_design(Path("design"))
    print(design.circuit.c1.value, design.case.wall_mm)
    ```


    Parameters
    ----------
    folder : Path
        The folder holding `filter.toml`, `board.toml` and `case.toml`.


    Returns
    -------
    Design
        The circuit, the board and the case as the files state them.


    Raises
    ------
    TypeError
        If `folder` is not a Path.

    DesignError
        If a file states a value the design cannot have.

    """

    if not isinstance(folder, Path):
        raise TypeError(f"folder must be a Path. Received: {folder} with type {type(folder)}")


    try:
        return Design(
            circuit=LowPassFilter.model_validate(_table(folder / "filter.toml")),
            board=Board.model_validate(_table(folder / "board.toml")),
            case=Case.model_validate(_table(folder / "case.toml")),
        )
    except ValidationError as error:
        raise DesignError(f"The design in '{folder}' states a value it cannot have: {error}") from error


def find_program(tools_file: Path, name: str) -> str:

    """

    Finds on this machine the program the tools ledger names.


    Parameters
    ----------
    tools_file : Path
        The tools ledger, the one place a tool is chosen.

    name : str
        The tool's name in the ledger.


    Returns
    -------
    program : str
        The full path of the first of the tool's commands found on the search path.


    Raises
    ------
    TypeError
        If `tools_file` is not a Path, or `name` is not a string.

    DesignError
        If the ledger names no program under `name`.

    ToolMissingError
        If none of the tool's commands is installed.

    """

    if not isinstance(tools_file, Path):
        raise TypeError(f"tools_file must be a Path. Received: {tools_file} with type {type(tools_file)}")
    if not isinstance(name, str):
        raise TypeError(f"name must be a string. Received: {name} with type {type(name)}")


    entries = [tool for tool in _table(tools_file).get("tool", []) if isinstance(tool, dict) and tool.get("name") == name]
    commands = entries[0].get("commands") if entries else None
    if not isinstance(commands, list) or not commands:
        raise DesignError(f"The tools ledger '{tools_file}' names no program called '{name}'")

    for command in commands:
        found = shutil.which(str(command))
        if found is not None:
            return found

    raise ToolMissingError(f"None of the commands the tools ledger gives for '{name}' is installed: {', '.join(map(str, commands))}")

from pathlib import Path

import pytest

from loft import Bench, BenchBuilder

# A design check measures through the same bench the command line builds, with the real tools
# behind it. The harness says which design the run is on, the drawn one or a copy with the
# requirement's planted break, and a bench is kept for each, since the drawn design is measured
# by every check and a design does not change under a bench that holds it.


@pytest.fixture(scope="session")
def benches() -> dict[Path, Bench]:
    return {}


@pytest.fixture
def bench(design_folder: Path, benches: dict[Path, Bench], pytestconfig: pytest.Config) -> Bench:
    if design_folder not in benches:
        benches[design_folder] = BenchBuilder().with_design_folder(design_folder).with_tools_file(pytestconfig.rootpath / "tools.toml").build()
    return benches[design_folder]

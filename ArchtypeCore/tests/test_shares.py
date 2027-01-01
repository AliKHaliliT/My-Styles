import shutil
from pathlib import Path

import pytest

# The share option lives in the test setup, so each case asks a run of a scratch project what it
# would collect. The project carries a copy of that setup and of the configuration beside seven
# suites in five folders, under both roots the configuration names. It holds none of this
# project's code, which the setup may import, so a setup at its root says where that code stands.
# A setup can import a library that takes a new process seconds to load, so a run that only
# collects is made in this process, with the setup it has already loaded. The case that changes
# the setup and the one that runs the suites have a process each.

ROOT = Path(__file__).resolve().parents[1]
SUITES = {
    "tests/app/test_first.py": 3,
    "tests/app/test_second.py": 1,
    "tests/db/test_third.py": 2,
    "tests/db/test_fourth.py": 1,
    "tests/test_fifth.py": 2,
    "engines/demo/tests/test_sixth.py": 1,
    "engines/demo/tests/test_seventh.py": 4,
}


@pytest.fixture
def project(pytester: pytest.Pytester) -> pytest.Pytester:
    shutil.copy(ROOT / "pyproject.toml", pytester.path / "pyproject.toml")
    for name, cases in SUITES.items():
        suite = pytester.path / name
        suite.parent.mkdir(parents=True, exist_ok=True)
        suite.write_text("".join(f"def test_case_{n}() -> None:\n    assert True\n\n\n" for n in range(cases)), encoding="utf-8")
    shutil.copy(ROOT / "tests" / "conftest.py", pytester.path / "tests" / "conftest.py")
    (pytester.path / "conftest.py").write_text(f"import sys\n\nsys.path.insert(0, {str(ROOT)!r})\n", encoding="utf-8")
    return pytester


def cases_of(run: pytest.RunResult) -> list[str]:
    return sorted(line for line in run.outlines if "::" in line)


def suites_of(cases: list[str]) -> set[str]:
    return {case.partition("::")[0] for case in cases}


def test_a_run_that_asks_for_no_share_collects_every_case(project: pytest.Pytester) -> None:
    whole = cases_of(project.runpytest_inprocess("--collect-only", "-q"))

    assert len(whole) == 14
    assert suites_of(whole) == set(SUITES)


def test_a_setup_that_imports_this_project_s_code_finds_it(project: pytest.Pytester) -> None:
    setup = project.path / "tests" / "conftest.py"
    setup.write_text(setup.read_text(encoding="utf-8") + "\n\nfrom db.session import async_session\n", encoding="utf-8")

    whole = cases_of(project.runpytest_subprocess("--collect-only", "-q"))

    assert len(whole) == 14


def test_the_shares_of_a_run_hold_every_case_once_and_each_suite_whole(project: pytest.Pytester) -> None:
    whole = cases_of(project.runpytest_inprocess("--collect-only", "-q"))
    thirds = [cases_of(project.runpytest_inprocess("--collect-only", "-q", "--share", f"{index}/3")) for index in (1, 2, 3)]
    suites = [suites_of(share) for share in thirds]

    assert sorted(case for share in thirds for case in share) == whole
    assert [len(share) for share in suites] == [3, 2, 2]
    assert sum(len(share) for share in suites) == len(set().union(*suites)) == 7


def test_a_share_holds_the_same_suites_whatever_order_a_run_shuffles_into(project: pytest.Pytester) -> None:
    one = cases_of(project.runpytest_inprocess("--collect-only", "-q", "--share", "2/3", "--randomly-seed=1"))
    other = cases_of(project.runpytest_inprocess("--collect-only", "-q", "--share", "2/3", "--randomly-seed=2"))

    assert one == other
    assert len(suites_of(one)) == 2


def test_a_share_says_how_many_cases_it_left_to_the_others(project: pytest.Pytester) -> None:
    outcomes = project.runpytest_subprocess("--share", "1/3").parseoutcomes()

    assert outcomes["passed"] + outcomes["deselected"] == 14
    assert 0 < outcomes["passed"] != outcomes["deselected"]


@pytest.mark.parametrize("asked", ["0/3", "4/3", "two/3", "2/three", "2"])
def test_a_share_that_is_no_index_within_a_count_is_refused(project: pytest.Pytester, asked: str) -> None:
    refused = project.runpytest_inprocess("--collect-only", "-q", "--share", asked)

    assert refused.ret == pytest.ExitCode.USAGE_ERROR
    refused.stderr.fnmatch_lines([f"*--share {asked}: a share is written INDEX/COUNT*"])


def test_a_share_that_holds_no_suite_fails_the_run(project: pytest.Pytester) -> None:
    empty = project.runpytest_inprocess("--collect-only", "-q", "--share", "8/8")

    assert empty.ret == pytest.ExitCode.NO_TESTS_COLLECTED

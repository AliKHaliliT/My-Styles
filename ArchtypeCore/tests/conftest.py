import hashlib
import os

import pytest

# The share option's suite runs scratch projects, through pytest's own tool for that.
pytest_plugins = ("pytester",)

# The settings module builds its Settings instance at import time and four values carry no
# default, so the suite supplies them before any application module loads. They are
# deliberately fake, and they are assigned rather than defaulted so that a real environment
# on the machine running the tests can never leak into a run.
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///:memory:"
os.environ["SERVER_IP"] = "127.0.0.1"
os.environ["SERVER_PUBKEY"] = "test-only-server-public-key"
os.environ["SECRET_KEY"] = "test-only-secret-key-long-enough-for-every-hmac-algorithm-of-the-family"

# A suite grown long runs as shares, one job a share and side by side, so a run waits for its
# slowest share and no longer for the whole suite. A share is cut from the test files the run
# collected: they are sorted by the hash of each file's path, so one folder's files spread over
# the shares, and the list is divided into equal parts, the first ones a file longer. Every job
# of a run collects the same files, so the shares together hold each file once, whatever order
# a job shuffles its cases into, and a run that asks for no share runs them all.


def share_of(files: list[str], index: int, count: int) -> set[str]:
    ordered = sorted(files, key=lambda name: hashlib.sha1(name.encode(), usedforsecurity=False).hexdigest())
    size, longer = divmod(len(ordered), count)
    start = (index - 1) * size + min(index - 1, longer)
    return set(ordered[start : start + size + (1 if index <= longer else 0)])


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--share",
        default=None,
        metavar="INDEX/COUNT",
        help="run one share of the collected test files, the INDEX-th of COUNT",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    asked = config.getoption("--share")
    if asked is None:
        return
    index, _, count = asked.partition("/")
    if not (index.isdigit() and count.isdigit() and 1 <= int(index) <= int(count)):
        raise pytest.UsageError(f"--share {asked}: a share is written INDEX/COUNT, the index from 1 to the count")
    mine = share_of(sorted({item.nodeid.partition("::")[0] for item in items}), int(index), int(count))
    config.hook.pytest_deselected(items=[item for item in items if item.nodeid.partition("::")[0] not in mine])
    items[:] = [item for item in items if item.nodeid.partition("::")[0] in mine]

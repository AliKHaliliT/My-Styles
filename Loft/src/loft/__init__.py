from importlib.metadata import PackageNotFoundError, version
from logging import NullHandler, getLogger

from loft.core.config import BenchConfig
from loft.core.logging import PACKAGE_LOGGER_NAME
from loft.facade.bench import Bench, BenchBuilder
from loft.facade.schemas import CaseReport, FilterReport, PackageReport

try:
    __version__ = version("loft")
except PackageNotFoundError:
    __version__ = "0.0.0"

getLogger(PACKAGE_LOGGER_NAME).addHandler(NullHandler())

__all__ = [
    "Bench",
    "BenchBuilder",
    "BenchConfig",
    "CaseReport",
    "FilterReport",
    "PackageReport",
    "__version__",
]

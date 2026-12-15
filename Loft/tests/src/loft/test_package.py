import logging
import os
import subprocess
import sys

# Library citizenship, pinned: the package logger stays silent by default, importing the
# package reads no environment and needs no design tool, and the version is the style's fixed 0.0.1.


def test_the_package_logger_carries_a_null_handler() -> None:
    import loft  # noqa: F401

    handlers = logging.getLogger("loft").handlers
    assert any(isinstance(h, logging.NullHandler) for h in handlers)


def test_importing_the_package_needs_no_environment() -> None:
    # A clean interpreter with an emptied environment imports the package or it does not;
    # an import-time environment read would crash right here.
    result = subprocess.run(
        [sys.executable, "-c", "import loft"],
        env={"PATH": os.environ.get("PATH", ""), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr


def test_importing_the_package_loads_no_design_tool() -> None:
    # The kernel is heavy and optional, so the package root never reaches for it; only the
    # builder does, and only when a measure first needs the default modeler.
    result = subprocess.run(
        [sys.executable, "-c", "import sys, loft; sys.exit(int('build123d' in sys.modules))"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr


def test_the_style_version_is_pinned() -> None:
    import loft

    assert loft.__version__ == "0.0.1"

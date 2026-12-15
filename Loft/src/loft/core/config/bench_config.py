from pydantic import BaseModel, ConfigDict, Field


class BenchConfig(BaseModel):

    """

    Immutable configuration for how the bench takes its measurements.


    Usage
    -----
    This model is a plain, frozen value object. It holds how a measurement is
    taken and nothing of the design, which lives in the design files. As a
    library, the bench never reads environment variables at import time; the
    embedding application decides where values come from and passes them in.
    ```python
    from loft.core.config import BenchConfig

    config = BenchConfig(sweep_points_per_decade=200, probe_spacing_mm=4.0)
    ```

    """

    sweep_start_hz: float = Field(default=10.0, gt=0, description="Lowest frequency swept, where the passband gain is read")
    sweep_stop_hz: float = Field(default=1_000_000.0, gt=0, description="Highest frequency swept")
    sweep_points_per_decade: int = Field(default=100, ge=10, le=1000, description="Frequencies simulated in each decade of the sweep")
    tool_timeout_seconds: float = Field(default=60.0, gt=0, description="Wall-clock budget for one run of an external program")
    mesh_tolerance_mm: float = Field(default=0.05, gt=0, description="How far a surface triangle may stand off the surface it approximates")
    probe_spacing_mm: float = Field(default=8.0, gt=0, description="Longest edge of a surface triangle a wall is probed under")

    model_config = ConfigDict(frozen=True)

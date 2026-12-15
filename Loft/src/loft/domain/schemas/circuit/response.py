import math

from pydantic import BaseModel, ConfigDict, Field

from loft.domain.exceptions import MeasurementError

# Half the power, in decibels. The cutoff of a filter is read where its gain has fallen this far.
_HALF_POWER_DB = 10 * math.log10(2)


class Sweep(BaseModel):

    """

    Domain schema for the frequencies a response is asked at, spaced evenly on a logarithmic scale.

    """

    start_hz: float = Field(gt=0)
    stop_hz: float = Field(gt=0)
    points_per_decade: int = Field(ge=1)

    model_config = ConfigDict(frozen=True)


class ResponsePoint(BaseModel):

    """

    Domain schema for the gain of a circuit at one frequency.

    """

    frequency_hz: float = Field(gt=0)
    gain_db: float

    model_config = ConfigDict(frozen=True)


class FrequencyResponse(BaseModel):

    """

    Domain schema for the gain of a circuit over a sweep, lowest frequency first.

    """

    points: tuple[ResponsePoint, ...] = Field(min_length=2)

    model_config = ConfigDict(frozen=True)

    def passband_gain_db(self) -> float:

        """

        The gain at the lowest frequency swept, where a low-pass filter passes its signal whole.

        """

        return self.points[0].gain_db

    def peaking_db(self) -> float:

        """

        How far the highest gain in the sweep stands above the passband gain.

        """

        return max(point.gain_db for point in self.points) - self.passband_gain_db()

    def cutoff_hz(self) -> float:

        """

        The lowest frequency at which the gain has fallen to half the passband's power.


        Parameters
        ----------
        None.


        Returns
        -------
        cutoff_hz : float
            The frequency, read between the two swept points that straddle the fall.


        Raises
        ------
        MeasurementError
            If the gain never falls that far inside the sweep.

        """

        floor_db = self.passband_gain_db() - _HALF_POWER_DB

        for above, below in zip(self.points, self.points[1:], strict=False):
            if above.gain_db > floor_db >= below.gain_db:
                share = (above.gain_db - floor_db) / (above.gain_db - below.gain_db)
                return float(above.frequency_hz * (below.frequency_hz / above.frequency_hz) ** share)

        raise MeasurementError(f"The gain never falls {_HALF_POWER_DB:.2f} dB below its passband level between {self.points[0].frequency_hz} Hz and {self.points[-1].frequency_hz} Hz")

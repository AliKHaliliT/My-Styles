import itertools
import math

from pydantic import BaseModel, ConfigDict, Field


class Part(BaseModel):

    """

    Domain schema for one resistor or capacitor, its value and how far a bought part may stray from it.

    """

    value: float = Field(gt=0)
    tolerance: float = Field(ge=0, lt=1)

    model_config = ConfigDict(frozen=True)

    def extremes(self) -> tuple[Part, Part]:

        """

        The part at the low end and at the high end of its tolerance.

        """

        return (
            Part(value=self.value * (1 - self.tolerance), tolerance=self.tolerance),
            Part(value=self.value * (1 + self.tolerance), tolerance=self.tolerance),
        )


class Amplifier(BaseModel):

    """

    Domain schema for the operational amplifier, modeled as one pole behind a finite gain.

    """

    dc_gain: float = Field(gt=0)
    gain_bandwidth_hz: float = Field(gt=0)
    input_ohms: float = Field(gt=0)
    output_ohms: float = Field(gt=0)

    model_config = ConfigDict(frozen=True)


class LowPassFilter(BaseModel):

    """

    Domain schema for a second-order Sallen-Key low-pass filter at unity gain.

    """

    r1: Part
    r2: Part
    c1: Part
    c2: Part
    amplifier: Amplifier

    model_config = ConfigDict(frozen=True)

    def textbook_cutoff_hz(self) -> float:

        """

        The frequency at which an ideal amplifier would leave the gain 3 dB down, from the closed form.

        """

        product = self.r1.value * self.r2.value * self.c1.value * self.c2.value
        natural_hz = 1 / (2 * math.pi * math.sqrt(product))
        quality = math.sqrt(product) / (self.c2.value * (self.r1.value + self.r2.value))
        shape = 1 - 1 / (2 * quality**2)

        return natural_hz * math.sqrt(shape + math.sqrt(shape**2 + 1))

    def corners(self) -> tuple[LowPassFilter, ...]:

        """

        The filter rebuilt at every combination of its four parts' extremes, sixteen in all.

        """

        return tuple(
            self.model_copy(update={"r1": r1, "r2": r2, "c1": c1, "c2": c2})
            for r1, r2, c1, c2 in itertools.product(self.r1.extremes(), self.r2.extremes(), self.c1.extremes(), self.c2.extremes())
        )

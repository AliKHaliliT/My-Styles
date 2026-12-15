from hypothesis import given, settings
from hypothesis import strategies as st

from loft.domain.schemas.circuit import Amplifier, LowPassFilter, Part
from loft.domain.schemas.measures import CaseMeasures, FilterMeasures
from loft.facade.translators import (domain_to_facade_case_report,
                                     domain_to_facade_filter_report,
                                     domain_to_facade_parts_list)

# The translators are the facade's whole boundary: a number measured in the domain reaches the
# caller under the same name and unchanged, whatever the number is.

MEASURED = st.floats(allow_nan=False, allow_infinity=False)


@settings(derandomize=True, max_examples=50)
@given(st.builds(FilterMeasures, cutoff_hz=MEASURED, passband_gain_db=MEASURED, peaking_db=MEASURED, corner_shift_hz=MEASURED, textbook_gap_pct=MEASURED))
def test_property_a_filter_report_carries_its_measures_without_loss(measures: FilterMeasures) -> None:
    assert domain_to_facade_filter_report(measures).model_dump() == measures.model_dump()


@settings(derandomize=True, max_examples=50)
@given(st.builds(CaseMeasures, board_clearance_mm=MEASURED, thinnest_wall_mm=MEASURED, overhang_mm2=MEASURED, mass_g=MEASURED, post_offset_mm=MEASURED))
def test_property_a_case_report_carries_its_measures_without_loss(measures: CaseMeasures) -> None:
    assert domain_to_facade_case_report(measures).model_dump() == measures.model_dump()


def test_the_parts_list_names_every_part_with_its_value_and_its_tolerance_in_percent() -> None:
    circuit = LowPassFilter(
        r1=Part(value=11e3, tolerance=0.01),
        r2=Part(value=12e3, tolerance=0.02),
        c1=Part(value=22e-9, tolerance=0.05),
        c2=Part(value=10e-9, tolerance=0.1),
        amplifier=Amplifier(dc_gain=1e5, gain_bandwidth_hz=1e6, input_ohms=1e12, output_ohms=50.0),
    )

    assert domain_to_facade_parts_list(circuit).splitlines() == [
        "reference,kind,value,unit,tolerance_percent",
        "R1,resistor,11000.0,ohm,1.0",
        "R2,resistor,12000.0,ohm,2.0",
        "C1,capacitor,2.2e-08,farad,5.0",
        "C2,capacitor,1e-08,farad,10.0",
        "U1,operational amplifier,1000000.0,hertz of gain bandwidth,",
    ]

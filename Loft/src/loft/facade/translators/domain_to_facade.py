from loft.domain.schemas.circuit import LowPassFilter
from loft.domain.schemas.measures import CaseMeasures, FilterMeasures
from loft.facade.schemas import CaseReport, FilterReport


def domain_to_facade_filter_report(measures: FilterMeasures) -> FilterReport:

    """

    Convert Domain FilterMeasures to a facade FilterReport.

    """

    return FilterReport(
        cutoff_hz=measures.cutoff_hz,
        passband_gain_db=measures.passband_gain_db,
        peaking_db=measures.peaking_db,
        corner_shift_hz=measures.corner_shift_hz,
        textbook_gap_pct=measures.textbook_gap_pct,
    )


def domain_to_facade_case_report(measures: CaseMeasures) -> CaseReport:

    """

    Convert Domain CaseMeasures to a facade CaseReport.

    """

    return CaseReport(
        board_clearance_mm=measures.board_clearance_mm,
        thinnest_wall_mm=measures.thinnest_wall_mm,
        overhang_mm2=measures.overhang_mm2,
        mass_g=measures.mass_g,
        post_offset_mm=measures.post_offset_mm,
    )


def domain_to_facade_parts_list(circuit: LowPassFilter) -> str:

    """

    Convert a Domain LowPassFilter to the parts list a maker buys from, as comma-separated text.

    """

    rows = [
        "reference,kind,value,unit,tolerance_percent",
        *(
            f"{reference},{kind},{part.value!r},{unit},{part.tolerance * 100!r}"
            for reference, kind, unit, part in (
                ("R1", "resistor", "ohm", circuit.r1),
                ("R2", "resistor", "ohm", circuit.r2),
                ("C1", "capacitor", "farad", circuit.c1),
                ("C2", "capacitor", "farad", circuit.c2),
            )
        ),
        f"U1,operational amplifier,{circuit.amplifier.gain_bandwidth_hz!r},hertz of gain bandwidth,",
    ]

    return "\n".join(rows) + "\n"

from loft.domain.exceptions import ToolFailedError
from loft.domain.schemas.circuit import FrequencyResponse, ResponsePoint


def provider_to_domain_responses(table: str, count: int) -> tuple[FrequencyResponse, ...]:

    """

    Convert the table ngspice wrote, a frequency and a gain column for each filter, to Domain FrequencyResponses.

    """

    rows: list[list[float]] = []
    for line in table.splitlines():
        if not line.strip():
            continue
        try:
            row = [float(cell) for cell in line.split()]
        except ValueError as error:
            raise ToolFailedError(f"The simulator wrote a line that is not numbers: '{line.strip()}'") from error
        if len(row) != 2 * count:
            raise ToolFailedError(f"The simulator wrote {len(row)} columns where {count} filters need {2 * count}")
        rows.append(row)

    if len(rows) < 2:
        raise ToolFailedError(f"The simulator wrote {len(rows)} frequencies, too few to read a response from")

    return tuple(
        FrequencyResponse(points=tuple(ResponsePoint(frequency_hz=row[2 * index], gain_db=row[2 * index + 1]) for row in rows))
        for index in range(count)
    )

class BenchException(Exception):

    """

    Base bench exception.

    """

    pass


class DesignError(BenchException):

    """

    Raised when a design file is missing, cannot be read, or describes a design that cannot exist.

    """

    pass


class ToolMissingError(BenchException):

    """

    Raised when a tool the bench was asked to run is not installed.

    """

    pass


class ToolFailedError(BenchException):

    """

    Raised when a tool runs and fails, or reports something that cannot be read.

    """

    pass


class MeasurementError(BenchException):

    """

    Raised when a measure cannot be taken from what a tool reported.

    """

    pass

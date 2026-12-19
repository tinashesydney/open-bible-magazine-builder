"""Errors raised by the publisher."""


class ProjectError(Exception):
    """The book file could not be read or parsed as a project."""


class ComplianceError(Exception):
    """A build was refused because the compliance report failed.

    `report` is a :class:`bible_mag.compliance.Report`.
    """

    def __init__(self, report):
        self.report = report
        super().__init__(report.summary_line())

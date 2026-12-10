class Problem(Exception):
    """Safe, stable error suitable for a job record or API response."""

    def __init__(self, code, message, status=400):
        super().__init__(message)
        self.error = {"code": code, "message": message}
        self.status = status


class Retry(Exception):
    """Leave the SQS message available for another delivery."""

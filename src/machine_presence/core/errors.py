"""Domain-level errors."""


class DomainValidationError(ValueError):
    """Raised when a domain object is created from invalid data."""

"""Storage-layer error types."""


class StorageError(RuntimeError):
    """Base class for storage failures with domain meaning."""


class DuplicateControlError(StorageError):
    """Raised when create-only control registration sees an existing ID."""


class UnknownControlError(StorageError):
    """Raised when a requested control does not exist."""


class UnknownModelError(StorageError):
    """Raised when a requested control/model pair does not exist."""


class StorageIntegrityError(StorageError):
    """Raised when persisted data violates the canonical contract."""

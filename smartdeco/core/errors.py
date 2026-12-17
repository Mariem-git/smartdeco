"""Erreurs métier : levées par les services, traduites en HTTP par l'API et en messages par les pages."""


class DomainError(Exception):
    status = 400
    code = "bad_request"

    def __init__(self, message: str, details=None):
        super().__init__(message)
        self.message = message
        self.details = details


class BadRequest(DomainError):
    pass


class Forbidden(DomainError):
    status = 403
    code = "forbidden"


class NotFound(DomainError):
    status = 404
    code = "not_found"


class Conflict(DomainError):
    status = 409
    code = "conflict"


class QuotaExceeded(DomainError):
    status = 429
    code = "quota_exceeded"


class ServiceUnavailable(DomainError):
    status = 503
    code = "unavailable"

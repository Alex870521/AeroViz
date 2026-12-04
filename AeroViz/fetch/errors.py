"""Exceptions and warnings raised by the data API client. Catch ``FetchError`` to catch them all."""


class FetchError(Exception):
    """Base of every API error. ``status_code`` is None when no response arrived."""

    def __init__(self, message: str, status_code=None) -> None:
        super().__init__(message)
        self.status_code = status_code


class AuthError(FetchError):
    """401 / 403: the key is invalid, expired or revoked, the holder lacks the
    "Data API" permission, or the holder's account is disabled."""


class BadRequest(FetchError):
    """400 / 422: unknown station, instrument or variable, or bad dates. The message is the server's."""


class RateLimited(FetchError):
    """429: still over a rate limit after retrying."""


class ServerError(FetchError):
    """5xx: the server failed."""


class ConnectionFailed(FetchError):
    """The server could not be reached, or did not answer in time."""


class DataNote(UserWarning):
    """The data returned carries a usage note (e.g. a period known to read low).

    To silence: ``warnings.filterwarnings('ignore', category=DataNote)``
    """

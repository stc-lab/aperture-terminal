"""Typed errors. Anything raised to the user is an ApertureError with an actionable message."""


class ApertureError(Exception):
    status = 400


class NotFound(ApertureError):
    status = 404


class ProviderError(ApertureError):
    status = 502


class ProviderUnavailable(ProviderError):
    """Network failure, open circuit, or the provider is switched off."""


class MissingKey(ProviderError):
    """The provider needs a user-supplied key that is not configured."""


class InsufficientData(ApertureError):
    status = 422

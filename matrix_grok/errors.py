"""Errors the operator has to fix before the process can run."""


class OperatorError(Exception):
    """Config or account problem. Exit 0 so Docker on-failure does not loop."""


class AuthRejected(OperatorError):
    """The homeserver rejected the access token."""

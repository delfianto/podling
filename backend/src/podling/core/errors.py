"""Base domain and configuration error types for Podling."""


class PodlingError(Exception):
    """Base error raised by Podling core and domain logic."""


class ConfigurationError(PodlingError, ValueError):
    """Invalid, missing, or conflicting runtime configuration."""

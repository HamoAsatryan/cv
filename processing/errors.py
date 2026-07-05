"""
processing/errors.py
--------------------
The Processing context's domain-typed exception hierarchy.

Every failure raised inside the Processing Pipeline module is a subclass of
:class:`ProcessingError`, so the presentation layer can catch one base type and
map each variant onto the right HTTP status without ever seeing a raw SQLAlchemy
or runtime exception (Dependency Inversion, Clean Architecture).

Hierarchy::

    ProcessingError                     (base — all processing failures)
    ├── ProcessingJobNotFoundError      (no such job)
    ├── ProcessingJobAlreadyExistsError (name already taken within the project)
    └── ProcessingStateError            (an illegal lifecycle transition)
"""

from __future__ import annotations


class ProcessingError(Exception):
    """Base class for every failure raised by the Processing context."""


class ProcessingJobNotFoundError(ProcessingError):
    """No processing job matched the supplied identifier."""


class ProcessingJobAlreadyExistsError(ProcessingError):
    """A job with the supplied name already exists in the project."""


class ProcessingStateError(ProcessingError):
    """The requested lifecycle transition is not allowed from the current state."""


__all__ = [
    "ProcessingError",
    "ProcessingJobNotFoundError",
    "ProcessingJobAlreadyExistsError",
    "ProcessingStateError",
]

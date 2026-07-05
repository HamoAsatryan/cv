"""
processing.api
==============
The REST presentation layer for the Processing Pipeline Platform.

Exposes the processing-job lifecycle (list, create, read, start, stop, restart,
status) with JWT authentication and project-scoped ``processing:*`` RBAC, mounted
alongside the Identity & Multi-Tenant Foundation endpoints so a single deployment
offers authentication, tenancy, and processing.
"""

from __future__ import annotations

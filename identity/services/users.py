"""
identity/services/users.py
--------------------------
The :class:`UserService` — user profile and account-lifecycle use cases:
fetch profile, update profile, change password, and change account status
(disable / re-enable).

Like the other services it is a thin orchestrator over the Identity ports and
owns no session or transaction; the caller's unit of work commits its writes.
"""

from __future__ import annotations

from dataclasses import replace
from uuid import UUID

from identity.domain.entities import User
from identity.domain.enums import AccountStatus
from identity.errors import InvalidCredentialsError, UserNotFoundError
from identity.ports.clock import Clock
from identity.ports.password_hasher import PasswordHasher
from identity.ports.repositories import UserRepository


class UserService:
    """Profile and account-status use cases for a single user."""

    def __init__(
        self,
        *,
        users: UserRepository,
        password_hasher: PasswordHasher,
        clock: Clock,
    ) -> None:
        self._users = users
        self._hasher = password_hasher
        self._clock = clock

    def get(self, user_id: UUID) -> User:
        """
        Return the user with ``user_id``.

        Raises:
            UserNotFoundError: No such user.
        """
        user = self._users.get(user_id)
        if user is None:
            raise UserNotFoundError(f"no user with id {user_id}")
        return user

    def update_profile(self, user_id: UUID, *, full_name: str) -> User:
        """Update the user's display name and persist it."""
        user = self.get(user_id)
        updated = user.with_profile(
            full_name=full_name.strip(), now=self._clock.now()
        )
        self._users.update(updated)
        return updated

    def change_password(
        self, user_id: UUID, *, current_password: str, new_password: str
    ) -> User:
        """
        Change the user's password after verifying the current one.

        Raises:
            InvalidCredentialsError: ``current_password`` does not match.
        """
        user = self.get(user_id)
        if not self._hasher.verify(current_password, user.hashed_password):
            raise InvalidCredentialsError("current password is incorrect")
        updated = user.with_password(
            self._hasher.hash(new_password), now=self._clock.now()
        )
        self._users.update(updated)
        return updated

    def set_status(self, user_id: UUID, *, status: AccountStatus) -> User:
        """Set the account status (e.g. disable or re-enable) and persist it."""
        user = self.get(user_id)
        updated = user.with_status(status, now=self._clock.now())
        self._users.update(updated)
        return updated

    def disable(self, user_id: UUID) -> User:
        """Disable the account so it can no longer authenticate."""
        return self.set_status(user_id, status=AccountStatus.DISABLED)

    def enable(self, user_id: UUID) -> User:
        """Re-enable a previously disabled account."""
        return self.set_status(user_id, status=AccountStatus.ACTIVE)

    def set_super_admin(self, user_id: UUID, *, is_super_admin: bool) -> User:
        """
        Grant or revoke the global super-admin role.

        This is the sole path to the ``SUPER_ADMIN`` role; it is intentionally
        not exposed as a public self-service endpoint (only invoked by an
        existing super admin or a bootstrap/seed step).
        """
        user = self.get(user_id)
        updated = replace(
            user, is_super_admin=is_super_admin, updated_at=self._clock.now()
        )
        self._users.update(updated)
        return updated


__all__ = ["UserService"]

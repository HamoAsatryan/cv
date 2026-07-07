"""
create_super_admin.py
---------------------
Bootstrap helper: create (or promote) a global SUPER_ADMIN user.

The platform intentionally exposes no public endpoint for granting the
SUPER_ADMIN role, so the very first super admin must be seeded out-of-band.
This script builds the Identity container against the same SQLite database the
Identity API uses and registers the user (or promotes an existing one), then
flips ``is_super_admin`` on.

Usage (from the project root, with the venv Python):

    python create_super_admin.py --email admin@example.com --password "ChangeMe123!" --name "Admin"

It reuses ``RIP_IDENTITY_DATABASE_URL`` if set (defaults to the local
``identity.db``), so run the Identity API with the *same* database URL.
"""

from __future__ import annotations

import argparse
import os

from identity.config import DEFAULT_DATABASE_URL, IdentityConfig
from identity.errors import UserAlreadyExistsError
from identity_api.container import build_container


def main() -> None:
    parser = argparse.ArgumentParser(description="Create or promote a super admin.")
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--name", default="Super Admin")
    args = parser.parse_args()

    database_url = os.environ.get("RIP_IDENTITY_DATABASE_URL", DEFAULT_DATABASE_URL)
    # The secret is irrelevant here (no tokens are signed), it only needs to be
    # long enough to satisfy config validation.
    jwt_secret = os.environ.get(
        "RIP_IDENTITY_JWT_SECRET", "bootstrap-secret-not-used-for-signing"
    )
    config = IdentityConfig(jwt_secret=jwt_secret, database_url=database_url)
    container = build_container(config, create_schema=True)

    try:
        with container.unit_of_work() as uow:
            auth = container.authentication_service(uow.session)
            users = container.user_service(uow.session)
            try:
                user = auth.register(
                    email=args.email, password=args.password, full_name=args.name
                )
                created = True
            except UserAlreadyExistsError:
                # Already exists: look it up and just (re)promote it.
                from identity.services.authentication import normalise_email
                from identity.infrastructure.repositories import SqlUserRepository

                repo = SqlUserRepository(uow.session)
                existing = repo.get_by_email(normalise_email(args.email))
                assert existing is not None
                user = existing
                created = False

            users.set_super_admin(user.user_id, is_super_admin=True)
            uow.commit()
            user_id = user.user_id
    finally:
        container.close()

    action = "Created" if created else "Promoted existing"
    print(f"{action} super admin:")
    print(f"  id:    {user_id}")
    print(f"  email: {args.email}")
    print(f"  db:    {database_url}")


if __name__ == "__main__":
    main()

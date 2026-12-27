"""Create accounts for a site without a backup and print them. Piped into the backend container."""

import asyncio
import secrets

from app.core.database import AsyncSessionLocal
from app.core.enums import UserRole
from app.crud.user import create_user, get_user_by_account

ACCOUNTS = [("teacher", "老師", UserRole.TEACHER)] + [
    (f"student-{n}", f"學生 {n}", UserRole.USER) for n in range(1, 6)
]


async def main() -> None:
    async with AsyncSessionLocal() as db:
        for account_id, name, role in ACCOUNTS:
            if await get_user_by_account(db, account_id):
                continue
            password = secrets.token_urlsafe(12)
            await create_user(
                db, account_id=account_id, name=name, password=password, role=role
            )
            print(f"{account_id} {password}")


asyncio.run(main())

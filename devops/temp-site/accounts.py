"""Create accounts for a site without a backup. Reads "account password" lines from stdin."""

import asyncio
import sys

from app.core.database import AsyncSessionLocal
from app.core.enums import UserRole
from app.crud.user import create_user


async def main() -> None:
    async with AsyncSessionLocal() as db:
        for line in sys.stdin:
            account_id, password = line.split()
            teacher = account_id == "teacher"
            await create_user(
                db,
                account_id=account_id,
                name="老師" if teacher else account_id.replace("student-", "學生 "),
                password=password,
                role=UserRole.TEACHER if teacher else UserRole.USER,
            )


asyncio.run(main())

import asyncio
from app.services.seed import create_or_seed_admin


async def main():
    try:
        user = await create_or_seed_admin()
        print(f"Successfully verified/seeded admin account: {user.email}")
    except ValueError as e:
        print(f"ERROR: {e}")
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())

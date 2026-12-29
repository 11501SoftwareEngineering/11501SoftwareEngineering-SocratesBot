"""``python -m scripts.demo seed | show | replay | check | docs`` (see docs/PR展示.md)."""

from __future__ import annotations

import argparse
import asyncio
import sys

import httpx

from app.core.database import AsyncSessionLocal
from app.core.migration import run_migrations
from scripts.demo.check import DemoChecker
from scripts.demo.guide import GUIDE_PATH, demo_lines, render_guide
from scripts.demo.registry import PrDemo, load_registry
from scripts.demo.replay import replay
from scripts.seed.catalog import PACK_ORDER
from scripts.seed.errors import SeedError
from scripts.seed.packs.demo import clear_demo
from scripts.seed.runner import require_development, run_seed_db


async def _seed(*, reset: bool) -> None:
    require_development()
    await run_migrations()
    if reset:
        async with AsyncSessionLocal() as db:
            await clear_demo(db)
            await db.commit()
    await run_seed_db(packs=PACK_ORDER, print_summary=False)


def _selected(number: int | None) -> list[PrDemo]:
    registry = load_registry()
    if number is None:
        return registry.prs
    found = [demo for demo in registry.prs if demo.pr == number]
    if found:
        return found
    if number in registry.dependabot:
        raise SeedError(f"PR {number} 是 Dependabot 的套件更新，沒有可以展示的功能")
    raise SeedError(f"prs.yaml 裡沒有 PR {number}")


def _show(number: int | None) -> None:
    demos = _selected(number)
    if number is not None:
        print("\n".join(demo_lines(demos[0])))
        return
    for demo in demos:
        print(f"{demo.pr:>4}  {'無' if demo.none else '✓'}  {demo.title}")
    print("\n看一個 PR 的步驟：make -C backend demo-show PR=337")


def _check(number: int | None, base_url: str) -> int:
    failed = passed = 0
    with httpx.Client(timeout=30, trust_env=False) as client:
        checker = DemoChecker(client, base_url)
        for demo in _selected(number):
            for result in checker.run(demo):
                if result.problems:
                    failed += 1
                    print(f"✗ PR {result.pr}  {result.request}")
                    print("".join(f"    {problem}\n" for problem in result.problems))
                else:
                    passed += 1
                    if number is not None:
                        print(f"✓ PR {result.pr}  {result.request}")
    print(f"{passed} 項通過，{failed} 項不符")
    if failed:
        print("如果操作過示範資料，先執行 make -C backend demo RESET=1 還原再檢查。")
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(prog="scripts.demo")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("seed").add_argument("--reset", action="store_true")
    commands.add_parser("show").add_argument("--pr", type=int)
    commands.add_parser("replay").add_argument("--pr", type=int, required=True)
    check = commands.add_parser("check")
    check.add_argument("--pr", type=int)
    check.add_argument("--base-url", default="http://localhost:8000")
    commands.add_parser("docs")
    args = parser.parse_args()
    if args.command == "seed":
        asyncio.run(_seed(reset=args.reset))
        print("展示資料已準備好。步驟見 docs/PR展示.md，或 make -C backend demo-show")
    elif args.command == "show":
        _show(args.pr)
    elif args.command == "replay":
        asyncio.run(replay(args.pr))
    elif args.command == "check":
        return _check(args.pr, args.base_url)
    else:
        GUIDE_PATH.write_text(render_guide(load_registry()), encoding="utf-8")
        print(f"已更新 {GUIDE_PATH.name}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except SeedError as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(1)
    except httpx.TransportError:
        print("error: 連不到後端，請先執行 make -C backend dev", file=sys.stderr)
        sys.exit(1)

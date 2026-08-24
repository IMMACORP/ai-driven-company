"""M3.1 verify — gọi 3 model (Haiku/Sonnet/Opus) + kiểm cache hit.

Cần AWS creds + quyền Bedrock InvokeModel ở ap-northeast-1 (3 model Claude 4.x
đã enable). Usage (trong container):
    docker compose exec backend python scripts/check_bedrock.py
"""

from __future__ import annotations

import asyncio

from app.llm.client import invoke

# system đủ lớn (> 4096 token ~ >14k ký tự) để vượt ngưỡng cache Opus
_BIG_SYSTEM = (
    "あなたは Sample Co AI Revenue Squad のアシスタントです。\n"
    + ("これは prompt caching を検証するための長い静的コンテキストです。" * 700)
)


async def main() -> None:
    print("=== 1) Gọi 3 model (routing) ===")
    for agent, label in [("senses", "Haiku"), ("profiler", "Sonnet"), ("keigo_copywriter", "Opus")]:
        try:
            r = await invoke(agent=agent, user_content="1文字で『OK』とだけ返答してください。", system=None)
            print(f"  {label:7} ({agent}): stop={r.stop_reason} text={r.text[:30]!r}")
        except Exception as exc:  # noqa: BLE001
            print(f"  {label:7} ({agent}): ERROR {exc}")

    print("=== 2) Cache hit (Opus, system lớn, gọi 2 lần) ===")
    try:
        r1 = await invoke(agent="keigo_copywriter", user_content="続けてください。", system=_BIG_SYSTEM)
        print(f"  call#1 cache_write={r1.cache_write_tokens} cache_read={r1.cache_read_tokens}")
        await asyncio.sleep(2)
        r2 = await invoke(agent="keigo_copywriter", user_content="続けてください。", system=_BIG_SYSTEM)
        print(f"  call#2 cache_write={r2.cache_write_tokens} cache_read={r2.cache_read_tokens}")
        print("  CACHE HIT ✓" if r2.cache_read_tokens > 0 else "  (no cache read — kiểm ngưỡng/region)")
    except Exception as exc:  # noqa: BLE001
        print(f"  cache test ERROR: {exc}")


if __name__ == "__main__":
    asyncio.run(main())

"""
临时脚本：验证 rag_service.search() 混合检索效果
使用方式（容器内执行）：
    docker exec -it app-app python shell/test_rag_search.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.session import async_session
from app.services.common.rag_service import search


async def run_case(query: str, rerank: bool = False) -> None:
    async with async_session() as db:
        results = await search(db, query, top_k=3, rerank=rerank)
        print(f"\n查询: {query!r} (rerank={rerank})")
        for r in results:
            print(f"  score={r.score:.4f} source={r.source} section={r.chunk_metadata.get('section_title')}")
            print(f"    content={r.content[:60]}")


async def main() -> None:
    await run_case("胸痛 心内科", rerank=False)
    await run_case("胸痛 心内科", rerank=True)
    await run_case("糖尿病症状", rerank=False)
    # search() 内部用 asyncio.create_task 做 fire-and-forget 日志写入，
    # 脚本场景下事件循环随 main() 结束即退出，需等待日志任务写完再退出
    await asyncio.sleep(1)


if __name__ == "__main__":
    asyncio.run(main())

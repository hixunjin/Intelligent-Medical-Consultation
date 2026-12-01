"""
临时脚本：验证 llm_service.call() DeepSeek 调用链路
使用方式（容器内执行）：
    docker exec -it app-app python shell/test_llm_call.py
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db.session import async_session
from app.services.common.llm_service import call


async def main() -> None:
    async with async_session() as db:
        result = await call(
            db,
            prompt="用一句话说明高血压的定义",
            agent_type="report_interpret",
        )
        await db.commit()
        print(f"content={result.content}")
        print(f"input_tokens={result.input_tokens} output_tokens={result.output_tokens} latency_ms={result.latency_ms}")


if __name__ == "__main__":
    asyncio.run(main())

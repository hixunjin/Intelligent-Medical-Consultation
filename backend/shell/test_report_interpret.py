"""
端到端测试报告解读 Agent：
1. 创建测试报告
2. 同步执行 Celery 任务函数（模拟 worker 环境，任务内部自建事件循环）
3. 检查数据库结果

解决事件循环冲突：每个步骤都使用独立的引擎和会话工厂
"""
import asyncio
import sys
import glob
import importlib
from pathlib import Path

sys.path.insert(0, "/app")

# 导入所有模型以确保 SQLAlchemy 能解析外键引用（使用容器内绝对路径，不依赖脚本自身位置）
models_path = Path("/app/app/models")
for model_file in glob.glob(str(models_path / "*.py")):
    if not model_file.endswith("__init__.py"):
        module_name = Path(model_file).stem
        importlib.import_module(f"app.models.{module_name}")

from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession
from app.db.base import create_scheduler_engine, create_scheduler_session_factory
from app.models.report import Report
from app.models.user import User
from app.models.llm_call_log import LLMCallLog
from app.schedule.jobs.report_interpret import execute as report_interpret_task


def create_test_report_sync():
    """步骤 1: 创建测试报告并返回 report_id（独立事件循环）"""
    print("=== 步骤 1: 创建测试报告 ===")

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    engine = create_scheduler_engine()
    SessionFactory = create_scheduler_session_factory(engine)

    async def _create():
        test_report_content = {
            "items": [
                {"name": "白细胞计数", "value": "12.5", "unit": "×10^9/L", "reference": "3.5-9.5", "status": "偏高"},
                {"name": "红细胞计数", "value": "4.8", "unit": "×10^12/L", "reference": "4.3-5.8", "status": "正常"},
                {"name": "血红蛋白", "value": "145", "unit": "g/L", "reference": "130-175", "status": "正常"}
            ]
        }

        async with SessionFactory() as db:
            patient = (await db.execute(select(User).where(User.email == "patient1@test.com"))).scalar_one_or_none()
            if not patient:
                raise ValueError("未找到 patient1@test.com")

            report = Report(patient_id=patient.id, type="血常规", content=test_report_content, interpretation_status="pending")
            db.add(report)
            await db.commit()
            await db.refresh(report)
            report_id = report.id
            print(f"✓ 报告已创建，ID={report_id}, type={report.type}, patient_id={patient.id}\n")
            return report_id

    try:
        report_id = loop.run_until_complete(_create())
    finally:
        loop.run_until_complete(engine.dispose())
        loop.close()

    return report_id


def check_results_sync(report_id):
    """步骤 3: 检查数据库写入结果（独立事件循环）"""
    print("=== 步骤 3: 检查数据库写入结果 ===")

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    engine = create_scheduler_engine()
    SessionFactory = create_scheduler_session_factory(engine)

    async def _check():
        async with SessionFactory() as db:
            report = (await db.execute(select(Report).where(Report.id == report_id))).scalar_one()

            print(f"interpretation_status: {report.interpretation_status}")
            print(f"interpretation_at: {report.interpretation_at}")
            print(f"referenced_chunks: {report.referenced_chunks}")

            if report.ai_interpretation:
                print(f"ai_interpretation (前200字符): {report.ai_interpretation[:200]}...")
                if "仅供参考" in report.ai_interpretation:
                    print("✓ 包含免责声明")
                else:
                    print("✗ 缺少免责声明")
            else:
                print("✗ ai_interpretation 为空")

            print("\n检查 LLM 调用日志...")
            log = (await db.execute(
                select(LLMCallLog).where(LLMCallLog.agent_type == "report_interpret").order_by(desc(LLMCallLog.created_at)).limit(1)
            )).scalar_one_or_none()

            if log:
                print(f"✓ 找到日志：status={log.status}, input_tokens={log.input_tokens}, output_tokens={log.output_tokens}, latency_ms={log.latency_ms}")
            else:
                print("✗ 未找到 report_interpret 的 LLM 调用日志")

    try:
        loop.run_until_complete(_check())
    finally:
        loop.run_until_complete(engine.dispose())
        loop.close()

    print("\n=== 测试完成 ===")


if __name__ == "__main__":
    report_id = create_test_report_sync()

    print("=== 步骤 2: 执行报告解读任务 ===")
    result = report_interpret_task(report_id)
    print(f"✓ 任务执行完成：{result}\n")

    check_results_sync(report_id)

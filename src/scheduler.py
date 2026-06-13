"""
APScheduler 定时任务模块
每日自动更新赛程、赔率、排名并生成次日预测。
"""
import logging
from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from src.config import DAILY_UPDATE_HOUR, DAILY_UPDATE_MINUTE
from src.data_fetcher import run_full_update
from src.report_generator import run_full_generation
from src.virtual_bet import settle_all_pending

logger = logging.getLogger(__name__)

_scheduler: BackgroundScheduler | None = None


def _daily_job():
    """
    每日定时执行的任务。
    自动检测次日比赛并生成预测。
    """
    tomorrow = (datetime.now() + timedelta(days=1)).strftime("%Y-%m-%d")
    today    = datetime.now().strftime("%Y-%m-%d")

    logger.info("===== 定时任务：开始每日数据更新 =====")
    try:
        # 1. 先结算前一天已完赛的投注
        settled = settle_all_pending()
        if settled:
            logger.info(f"自动结算 {len(settled)} 笔投注")

        # 2. 更新今天 + 明天的数据
        run_full_update(today)
        run_full_update(tomorrow)

        # 生成明天预测（主要输出）
        run_full_generation(tomorrow)
        # 也生成今天的（如果有比赛）
        run_full_generation(today)

        logger.info(f"===== 定时任务：完成（已生成 {tomorrow} 预测）=====")
    except Exception as e:
        logger.error(f"定时任务执行失败: {e}", exc_info=True)


def start_scheduler() -> BackgroundScheduler:
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        logger.info("调度器已在运行中")
        return _scheduler

    _scheduler = BackgroundScheduler(daemon=True)
    trigger = CronTrigger(
        hour=DAILY_UPDATE_HOUR,
        minute=DAILY_UPDATE_MINUTE,
    )
    _scheduler.add_job(
        _daily_job,
        trigger=trigger,
        id="daily_update",
        name="每日世界杯预测更新",
        replace_existing=True,
    )
    _scheduler.start()
    logger.info(
        f"调度器已启动，每天 {DAILY_UPDATE_HOUR:02d}:{DAILY_UPDATE_MINUTE:02d} 执行更新"
    )
    return _scheduler


def stop_scheduler():
    global _scheduler
    if _scheduler and _scheduler.running:
        _scheduler.shutdown(wait=False)
        _scheduler = None
        logger.info("调度器已停止")


def get_scheduler_status() -> dict:
    if _scheduler is None or not _scheduler.running:
        return {"running": False, "next_run": None, "jobs": []}

    jobs = []
    for job in _scheduler.get_jobs():
        jobs.append({
            "id":       job.id,
            "name":     job.name,
            "next_run": str(job.next_run_time) if job.next_run_time else None,
        })

    next_run = jobs[0]["next_run"] if jobs else None
    return {
        "running":  True,
        "next_run": next_run,
        "jobs":     jobs,
    }


def trigger_manual_update(date_str: str | None = None):
    """手动触发一次更新。"""
    logger.info(f"手动触发数据更新: {date_str or 'auto'}")
    # 先结算
    settle_all_pending()
    if date_str:
        run_full_update(date_str)
        run_full_generation(date_str)
    else:
        _daily_job()

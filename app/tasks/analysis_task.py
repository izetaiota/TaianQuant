"""AI 股票分析 Celery 任务"""
import logging

from app.tasks.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(
    name="app.tasks.analysis_task.task_run_stock_analysis",
    bind=True,
    max_retries=1,
    default_retry_delay=30,
    queue="model_inference",
    time_limit=1800,      # 最多运行 30 分钟
    soft_time_limit=1500,
)
def task_run_stock_analysis(self, task_id: str) -> dict:
    """异步执行 AI 股票分析任务"""
    logger.info("开始分析任务: %s", task_id)
    try:
        from app.services.stock_analysis.runner import run_stock_analysis
        run_stock_analysis(task_id)
        return {"status": "success", "task_id": task_id}
    except Exception as exc:
        logger.exception("分析任务失败: %s (retry %d/%d)", task_id, self.request.retries, self.max_retries)
        is_final = self.request.retries >= self.max_retries
        try:
            from app.services.stock_analysis.progress import update_progress
            if is_final:
                update_progress(task_id, status="failed", progress=0, step="error", message=str(exc))
            else:
                update_progress(
                    task_id,
                    status="running",
                    progress=5,
                    step="retrying",
                    message=f"分析遇到临时错误，即将重试: {exc}",
                )
        except Exception:
            pass
        raise self.retry(exc=exc)

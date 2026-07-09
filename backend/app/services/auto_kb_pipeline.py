# -*- coding:utf-8 -*-
"""
自动构建 + 评测门禁 + 自动发布管道
每晚定时：创建 KB 版本 → 构建 → 创建评测任务 → 外部引擎评测 → 对比指标 → 自动发布或告警
"""
import threading
import time as _time
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy.orm import Session as DBSession
from sqlalchemy import func

from app.config import get_settings

# 调度线程
_scheduler_thread: Optional[threading.Thread] = None
_scheduler_stop = threading.Event()

# 互斥锁，防止同一项目并发触发
_run_lock = threading.Lock()


def _parse_cron(cron_expr: str, now: datetime) -> bool:
    """简易 cron 解析，支持 "M H D M DOW" 5 字段格式。

    返回 True 表示当前时间匹配。
    """
    try:
        parts = cron_expr.strip().split()
        if len(parts) != 5:
            return False
        minute, hour, dom, month, dow = parts

        def _match(field: str, actual: int) -> bool:
            if field == "*":
                return True
            for segment in field.split(","):
                if "-" in segment:
                    lo, hi = segment.split("-", 1)
                    if int(lo) <= actual <= int(hi):
                        return True
                elif segment == str(actual):
                    return True
            return False

        return (
            _match(minute, now.minute)
            and _match(hour, now.hour)
            and _match(dom, now.day)
            and _match(month, now.month)
            and _match(dow, now.isoweekday() % 7)  # 0=Sun, 1=Mon...
        )
    except Exception:
        return False


def _load_and_run():
    """加载所有启用的 auto-build 配置，检查是否需要执行"""
    from app.models.database import get_session_local

    SessionLocal = get_session_local()
    db = SessionLocal()
    try:
        from app.models.eval import AutoBuildConfig, EvalProject

        configs = db.query(AutoBuildConfig).filter(
            AutoBuildConfig.enabled == True  # noqa: E712
        ).all()

        now = datetime.utcnow()
        for cfg in configs:
            if not _parse_cron(cfg.cron_expression, now):
                continue

            # 避免同一分钟内重复触发（检查上次运行时间）
            if cfg.last_run_at and (now - cfg.last_run_at) < timedelta(minutes=5):
                continue

            project = db.query(EvalProject).filter(
                EvalProject.id == cfg.project_id
            ).first()
            if not project:
                continue

            print(f"[AutoBuild] Triggering for project {project.code} ({project.name})")
            # 标记运行时间防重复
            cfg.last_run_at = now
            cfg.last_status = "running"
            cfg.last_message = "构建中..."
            db.commit()

            # 在后台线程中执行，不阻塞 scheduler 检查其他项目
            _run_pipeline_async(cfg.id, project.code)

    except Exception as e:
        print(f"[AutoBuild] Scheduler error: {e}")
    finally:
        db.close()


def _run_pipeline_async(config_id: int, project_code: str):
    """后台异步执行完整管道：构建 → 评测 → 门禁检查"""
    thread = threading.Thread(
        target=_run_pipeline,
        args=(config_id, project_code),
        daemon=True,
    )
    thread.start()


def _run_pipeline(config_id: int, project_code: str):
    """执行完整管道（在后台线程中）"""
    from app.models.database import get_session_local

    SessionLocal = get_session_local()
    db = SessionLocal()
    try:
        from app.models.eval import (
            AutoBuildConfig, EvalProject, EvalDatasetVersion, EvalVersionStatus,
        )

        cfg = db.query(AutoBuildConfig).filter(AutoBuildConfig.id == config_id).first()
        if not cfg:
            return

        project = db.query(EvalProject).filter(EvalProject.id == cfg.project_id).first()
        if not project:
            _mark_status(db, cfg, "error", "项目不存在")
            return

        # ── 1. 创建 KB 版本并等待构建完成 ──
        print(f"[AutoBuild] Step 1: Creating KB version for {project.code}")
        from app.services.kb_version import create_kb_version, get_kb_version
        from app.models.eval import KBVersionStatus

        version_name = f"auto_{datetime.utcnow().strftime('%Y%m%d_%H%M')}"
        kbv = create_kb_version(
            db,
            version_name=version_name,
            description=f"自动构建 - {project.name} ({datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')})",
            build_config={},
            created_by="auto_build",
        )
        db.commit()
        kb_version_id = kbv.id

        # 等待构建完成（最多 30 分钟）
        print(f"[AutoBuild] Waiting for KB build {kb_version_id} to complete...")
        for _ in range(180):  # 30min / 10s
            _time.sleep(10)
            db.expire_all()  # 刷新缓存，确保读到构建线程提交的状态
            kbv = get_kb_version(db, kb_version_id)
            if kbv is None:
                _mark_status(db, cfg, "error", f"KB 版本 {kb_version_id} 丢失")
                return
            if kbv.status == KBVersionStatus.READY.value:
                break
            if kbv.status == KBVersionStatus.FAILED.value:
                _mark_status(db, cfg, "error", f"KB 构建失败: {kbv.error_message}")
                return
        else:
            _mark_status(db, cfg, "error", "KB 构建超时（30 分钟）")
            return

        print(f"[AutoBuild] KB build complete: {kbv.chunk_count} chunks")

        # ── 2. 查找评测数据集 ──
        print(f"[AutoBuild] Step 2: Finding dataset version for {project.code}")
        latest_dataset = db.query(EvalDatasetVersion).filter(
            EvalDatasetVersion.project_id == project.id,
            EvalDatasetVersion.status == EvalVersionStatus.PUBLISHED.value,
        ).order_by(EvalDatasetVersion.published_at.desc()).first()

        if not latest_dataset:
            _mark_status(db, cfg, "error", f"项目 {project.code} 没有已发布的评测数据集，跳过评测")
            return

        # ── 3. 创建评测任务 ──
        print(f"[AutoBuild] Step 3: Creating eval task for dataset {latest_dataset.version}")
        from app.services.eval_task import create_eval_task
        from app.models.eval import EvalTask, EvalTaskStatus

        task = create_eval_task(
            db,
            task_name=f"[Auto] {project.code} - {version_name}",
            project_id=project.id,
            dataset_version_id=latest_dataset.id,
            knowledge_version_id=kb_version_id,
            eval_config={"auto_build": True},
            sample_size=None,
            created_by="auto_build",
        )
        # 标记为自动构建任务
        task.is_auto_build = True
        db.commit()
        task_id = task.id

        _mark_status(
            db, cfg, "awaiting_eval",
            f"评测任务 #{task_id} 已创建，等待外部引擎执行（数据集: {latest_dataset.version}）",
        )

        print(f"[AutoBuild] Eval task #{task_id} created. "
              f"Pipeline will resume when external engine posts results.")

    except Exception as e:
        print(f"[AutoBuild] Pipeline error for {project_code}: {e}")
        try:
            cfg = db.query(AutoBuildConfig).filter(AutoBuildConfig.id == config_id).first()
            if cfg:
                cfg.last_status = "error"
                cfg.last_message = str(e)[:500]
                db.commit()
        except Exception:
            pass
    finally:
        db.close()


def handle_auto_build_completed(db: DBSession, task_id: int, report: dict):
    """评测报告生成后调用：检查是否是 auto-build 任务，执行门禁并自动发布/告警"""
    from app.models.eval import (
        EvalTask, EvalReport, AutoBuildConfig, KnowledgeBaseVersion, KBVersionStatus,
    )
    from app.services.kb_version import promote_to_production

    task = db.query(EvalTask).filter(EvalTask.id == task_id).first()
    if not task or not task.is_auto_build:
        return

    print(f"[AutoBuild] Step 4: Auto-build task #{task_id} completed, checking gate...")

    cfg = db.query(AutoBuildConfig).filter(
        AutoBuildConfig.project_id == task.project_id
    ).first()

    # ── 4. 获取生产版本的上一次评测报告作为基线 ──
    baseline_metrics = _get_baseline_metrics(db, task.project_id, task.knowledge_version_id)

    if baseline_metrics is None:
        # 没有基线（可能是第一次运行），直接发布
        print(f"[AutoBuild] No baseline, auto-promoting...")
        _auto_promote(db, task, cfg, report, baseline=None)

    else:
        # ── 5. 门禁检查：对比指标 ──
        threshold = cfg.regression_threshold if cfg else 0.05
        min_regressed = cfg.min_regressed_metrics if cfg else 2

        regressions = []
        new_metrics = report.get("metrics", {})

        for metric, baseline_val in baseline_metrics.items():
            new_val = new_metrics.get(metric)
            if new_val is None or baseline_val is None:
                continue
            delta = new_val - baseline_val
            if delta < -threshold:
                regressions.append({
                    "metric": metric,
                    "baseline": round(baseline_val, 4),
                    "current": round(new_val, 4),
                    "delta": round(delta, 4),
                })

        if len(regressions) >= min_regressed:
            # 退化告警
            msg = f"有 {len(regressions)} 个指标退化超过 {threshold*100:.0f}%，不自动发布。"
            print(f"[AutoBuild] ⚠️  Regression detected: {regressions}")
            _mark_status(db, cfg, "regression", msg + " " + str(regressions))
            # 记录退化数据到报告
            existing_report = db.query(EvalReport).filter(
                EvalReport.task_id == task_id
            ).first()
            if existing_report:
                existing_report.improvement_data = {
                    "regressions": regressions,
                    "baseline_task_id": baseline_metrics.get("_task_id"),
                    "auto_promoted": False,
                }
                db.commit()
        else:
            # 通过门禁，自动发布
            print(f"[AutoBuild] ✅ Gate passed, auto-promoting...")
            _auto_promote(db, task, cfg, report, baseline=baseline_metrics)


def _get_baseline_metrics(db: DBSession, project_id: int, exclude_kb_version_id: int) -> Optional[dict]:
    """获取当前生产版本最近一次评测的指标作为基线"""
    from app.models.eval import (
        EvalTask, EvalTaskStatus, EvalReport, KnowledgeBaseVersion,
    )

    # 找当前生产版本
    prod_kbv = db.query(KnowledgeBaseVersion).filter(
        KnowledgeBaseVersion.is_production == True,  # noqa: E712
        KnowledgeBaseVersion.id != exclude_kb_version_id,
    ).first()

    if not prod_kbv:
        return None

    # 找生产版本最近一次完成的评测任务
    baseline_task = db.query(EvalTask).filter(
        EvalTask.knowledge_version_id == prod_kbv.id,
        EvalTask.project_id == project_id,
        EvalTask.status == EvalTaskStatus.COMPLETED.value,
    ).order_by(EvalTask.completed_at.desc()).first()

    if not baseline_task:
        return None

    baseline_report = db.query(EvalReport).filter(
        EvalReport.task_id == baseline_task.id
    ).first()

    if not baseline_report:
        return None

    return {
        "_task_id": baseline_task.id,
        "faithfulness": baseline_report.avg_faithfulness,
        "answer_relevancy": baseline_report.avg_answer_relevancy,
        "context_relevancy": baseline_report.avg_context_relevancy,
        "context_precision": baseline_report.avg_context_precision,
        "answer_correctness": baseline_report.avg_answer_correctness,
        "answer_similarity": baseline_report.avg_answer_similarity,
    }


def _auto_promote(db: DBSession, task, cfg, report, baseline: Optional[dict]):
    """自动发布 + 记录状态"""
    from app.models.eval import EvalReport, PromoteHistory, PromoteActionType

    try:
        from app.services.kb_version import promote_to_production

        promote_to_production(db, task.knowledge_version_id, performed_by="auto_build")

        _mark_status(db, cfg, "success",
                     f"已自动发布 KB 版本 #{task.knowledge_version_id}")

        # 记录 baseline 用于后续对比
        existing_report = db.query(EvalReport).filter(
            EvalReport.task_id == task.id
        ).first()
        if existing_report:
            existing_report.improvement_data = {
                "baseline_task_id": baseline.get("_task_id") if baseline else None,
                "auto_promoted": True,
            }
            db.commit()

    except Exception as e:
        _mark_status(db, cfg, "error", f"自动发布失败: {e}")


def _mark_status(db: DBSession, cfg, status: str, message: str):
    """更新 auto-build config 的状态"""
    if cfg is None:
        return
    from app.models.eval import AutoBuildConfig as ABCfg
    # 重新查询，避免 session 过期问题（调用方可能在之前提交了其他事务）
    cfg_obj = db.query(ABCfg).filter(ABCfg.id == cfg.id).first()
    if cfg_obj:
        cfg_obj.last_status = status
        cfg_obj.last_message = message[:500]
        cfg_obj.last_run_at = datetime.utcnow()
        db.commit()


# ==================== 调度器 ====================


def start_auto_build_scheduler():
    """启动自动构建调度器（后台线程，每 30 秒检查一次）"""
    global _scheduler_thread, _scheduler_stop

    if _scheduler_thread and _scheduler_thread.is_alive():
        return

    _scheduler_stop.clear()

    def _loop():
        print("[AutoBuild] Scheduler started (interval: 30s)")
        while not _scheduler_stop.is_set():
            try:
                _load_and_run()
            except Exception as e:
                print(f"[AutoBuild] Scheduler loop error: {e}")
            _scheduler_stop.wait(30)

    _scheduler_thread = threading.Thread(target=_loop, daemon=True)
    _scheduler_thread.start()


def stop_auto_build_scheduler():
    """停止自动构建调度器"""
    global _scheduler_stop
    _scheduler_stop.set()
    print("[AutoBuild] Scheduler stopped")

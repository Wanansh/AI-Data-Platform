# -*- coding: utf-8 -*-
"""
评测集管理服务
"""
import re
from datetime import datetime
from typing import List, Optional, Tuple

from sqlalchemy.orm import Session as DBSession
from sqlalchemy import func

from app.models.eval import (
    EvalProject,
    EvalDatasetVersion,
    EvalDatasetCase,
    EvalCaseStatus,
    EvalVersionStatus,
)


VERSION_PATTERN = re.compile(r"^V\d+\.\d+$", re.IGNORECASE)


def _display_name(user) -> str:
    if not user:
        return "system"
    return user.nickname or user.username or "unknown"


def _refresh_version_case_count(db: DBSession, version_id: int) -> int:
    count = db.query(func.count(EvalDatasetCase.id)).filter(
        EvalDatasetCase.version_id == version_id,
        EvalDatasetCase.status == EvalCaseStatus.APPROVED.value,
    ).scalar() or 0
    version = db.query(EvalDatasetVersion).filter(EvalDatasetVersion.id == version_id).first()
    if version:
        version.case_count = count
    return count


def list_projects(db: DBSession, active_only: bool = True) -> List[EvalProject]:
    query = db.query(EvalProject)
    if active_only:
        query = query.filter(EvalProject.is_active == True)  # noqa: E712
    return query.order_by(EvalProject.id.asc()).all()


def create_project(
    db: DBSession,
    code: str,
    name: str,
    description: Optional[str],
    created_by: str,
) -> EvalProject:
    code = code.strip().lower()
    if db.query(EvalProject).filter(EvalProject.code == code).first():
        raise ValueError(f"项目 code 已存在: {code}")

    project = EvalProject(
        code=code,
        name=name.strip(),
        description=description,
        created_by=created_by,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


def list_versions(
    db: DBSession,
    project_id: int,
    status: Optional[str] = None,
) -> List[EvalDatasetVersion]:
    query = db.query(EvalDatasetVersion).filter(EvalDatasetVersion.project_id == project_id)
    if status:
        query = query.filter(EvalDatasetVersion.status == status)
    return query.order_by(EvalDatasetVersion.created_at.desc()).all()


def get_version_by_label(
    db: DBSession,
    project_id: int,
    version_label: str,
) -> Optional[EvalDatasetVersion]:
    return db.query(EvalDatasetVersion).filter(
        EvalDatasetVersion.project_id == project_id,
        EvalDatasetVersion.version == version_label.upper(),
    ).first()


def get_version(db: DBSession, version_id: int) -> Optional[EvalDatasetVersion]:
    return db.query(EvalDatasetVersion).filter(EvalDatasetVersion.id == version_id).first()


def create_version(
    db: DBSession,
    project_id: int,
    version: str,
    title: Optional[str],
    description: Optional[str],
    changelog: Optional[str],
    created_by: str,
    parent_version_id: Optional[int] = None,
    copy_parent_cases: bool = True,
) -> EvalDatasetVersion:
    version = version.strip().upper()
    if not VERSION_PATTERN.match(version):
        raise ValueError("版本号格式应为 V1.0、V1.2 等")

    project = db.query(EvalProject).filter(EvalProject.id == project_id).first()
    if not project:
        raise ValueError("项目不存在")

    if get_version_by_label(db, project_id, version):
        raise ValueError(f"版本 {version} 已存在")

    parent = None
    if parent_version_id:
        parent = get_version(db, parent_version_id)
        if not parent or parent.project_id != project_id:
            raise ValueError("父版本不存在或不属于当前项目")

    new_version = EvalDatasetVersion(
        project_id=project_id,
        version=version,
        title=title or f"{project.name} {version}",
        description=description,
        changelog=changelog,
        status=EvalVersionStatus.DRAFT.value,
        parent_version_id=parent_version_id,
        created_by=created_by,
    )
    db.add(new_version)
    db.flush()

    if parent and copy_parent_cases:
        parent_cases = db.query(EvalDatasetCase).filter(
            EvalDatasetCase.version_id == parent.id,
            EvalDatasetCase.status == EvalCaseStatus.APPROVED.value,
        ).all()
        for case in parent_cases:
            db.add(EvalDatasetCase(
                version_id=new_version.id,
                question=case.question,
                ground_truth=case.ground_truth,
                expected_chunks=case.expected_chunks or [],
                category=case.category,
                source=case.source,
                status=EvalCaseStatus.APPROVED.value,
                created_by=case.created_by,
                reviewed_by=case.reviewed_by,
                reviewed_at=case.reviewed_at,
            ))

    _refresh_version_case_count(db, new_version.id)
    db.commit()
    db.refresh(new_version)
    return new_version


def publish_version(db: DBSession, version_id: int, published_by: str) -> EvalDatasetVersion:
    version = get_version(db, version_id)
    if not version:
        raise ValueError("版本不存在")
    if version.status == EvalVersionStatus.PUBLISHED.value:
        raise ValueError("版本已发布")

    approved_count = db.query(func.count(EvalDatasetCase.id)).filter(
        EvalDatasetCase.version_id == version_id,
        EvalDatasetCase.status == EvalCaseStatus.APPROVED.value,
    ).scalar() or 0
    if approved_count == 0:
        raise ValueError("没有已审批通过的用例，无法发布")

    pending_count = db.query(func.count(EvalDatasetCase.id)).filter(
        EvalDatasetCase.version_id == version_id,
        EvalDatasetCase.status.in_([
            EvalCaseStatus.DRAFT.value,
            EvalCaseStatus.PENDING_REVIEW.value,
        ]),
    ).scalar() or 0
    if pending_count > 0:
        raise ValueError(f"仍有 {pending_count} 条用例未审批完成，无法发布")

    version.status = EvalVersionStatus.PUBLISHED.value
    version.published_by = published_by
    version.published_at = datetime.utcnow()
    version.case_count = approved_count
    db.commit()
    db.refresh(version)
    return version


def list_cases(
    db: DBSession,
    version_id: int,
    status: Optional[str] = None,
    category: Optional[str] = None,
) -> List[EvalDatasetCase]:
    query = db.query(EvalDatasetCase).filter(EvalDatasetCase.version_id == version_id)
    if status:
        query = query.filter(EvalDatasetCase.status == status)
    if category:
        query = query.filter(EvalDatasetCase.category == category)
    return query.order_by(EvalDatasetCase.id.asc()).all()


def create_case(
    db: DBSession,
    version_id: int,
    question: str,
    ground_truth: str,
    expected_chunks: Optional[List[str]],
    category: str,
    source: str,
    created_by: str,
    auto_submit: bool = False,
) -> EvalDatasetCase:
    version = get_version(db, version_id)
    if not version:
        raise ValueError("版本不存在")
    if version.status == EvalVersionStatus.PUBLISHED.value:
        raise ValueError("已发布版本不可直接新增用例，请创建新版本")

    question = question.strip()
    ground_truth = ground_truth.strip()
    if not question or not ground_truth:
        raise ValueError("question 和 ground_truth 不能为空")

    case = EvalDatasetCase(
        version_id=version_id,
        question=question,
        ground_truth=ground_truth,
        expected_chunks=expected_chunks or [],
        category=category,
        source=source,
        status=EvalCaseStatus.PENDING_REVIEW.value if auto_submit else EvalCaseStatus.DRAFT.value,
        created_by=created_by,
    )
    db.add(case)
    db.commit()
    db.refresh(case)
    return case


def update_case(
    db: DBSession,
    case_id: int,
    question: Optional[str],
    ground_truth: Optional[str],
    expected_chunks: Optional[List[str]],
    category: Optional[str],
    source: Optional[str],
    editor: str,
    is_reviewer: bool,
) -> EvalDatasetCase:
    case = db.query(EvalDatasetCase).filter(EvalDatasetCase.id == case_id).first()
    if not case:
        raise ValueError("用例不存在")

    version = get_version(db, case.version_id)
    if version and version.status == EvalVersionStatus.PUBLISHED.value:
        raise ValueError("已发布版本中的用例不可修改")

    if case.status == EvalCaseStatus.APPROVED.value and not is_reviewer:
        raise ValueError("已审批通过的用例不可修改")

    if case.status == EvalCaseStatus.PENDING_REVIEW.value and not is_reviewer:
        raise ValueError("审批中的用例不可修改，请先撤回")

    if question is not None:
        case.question = question.strip()
    if ground_truth is not None:
        case.ground_truth = ground_truth.strip()
    if expected_chunks is not None:
        case.expected_chunks = expected_chunks
    if category is not None:
        case.category = category
    if source is not None:
        case.source = source

    db.commit()
    db.refresh(case)
    return case


def submit_case(db: DBSession, case_id: int, submitter: str) -> EvalDatasetCase:
    case = db.query(EvalDatasetCase).filter(EvalDatasetCase.id == case_id).first()
    if not case:
        raise ValueError("用例不存在")
    if case.status not in (EvalCaseStatus.DRAFT.value, EvalCaseStatus.REJECTED.value):
        raise ValueError("仅草稿或被驳回的用例可提交审批")

    version = get_version(db, case.version_id)
    if version and version.status == EvalVersionStatus.PUBLISHED.value:
        raise ValueError("已发布版本不可提交新用例")

    case.status = EvalCaseStatus.PENDING_REVIEW.value
    case.review_notes = None
    db.commit()
    db.refresh(case)
    return case


def review_case(
    db: DBSession,
    case_id: int,
    action: str,
    reviewer: str,
    review_notes: Optional[str] = None,
) -> EvalDatasetCase:
    case = db.query(EvalDatasetCase).filter(EvalDatasetCase.id == case_id).first()
    if not case:
        raise ValueError("用例不存在")
    if case.status != EvalCaseStatus.PENDING_REVIEW.value:
        raise ValueError("仅待审批用例可审核")

    if action == "approve":
        case.status = EvalCaseStatus.APPROVED.value
    elif action == "reject":
        case.status = EvalCaseStatus.REJECTED.value
    else:
        raise ValueError("action 必须是 approve 或 reject")

    case.reviewed_by = reviewer
    case.reviewed_at = datetime.utcnow()
    case.review_notes = review_notes
    _refresh_version_case_count(db, case.version_id)
    db.commit()
    db.refresh(case)
    return case


def export_dataset(
    db: DBSession,
    project_code: str,
    version_label: str,
    approved_only: bool = True,
) -> dict:
    project = db.query(EvalProject).filter(EvalProject.code == project_code).first()
    if not project:
        raise ValueError("项目不存在")

    version = get_version_by_label(db, project.id, version_label.upper())
    if not version:
        raise ValueError("版本不存在")

    query = db.query(EvalDatasetCase).filter(EvalDatasetCase.version_id == version.id)
    if approved_only:
        query = query.filter(EvalDatasetCase.status == EvalCaseStatus.APPROVED.value)
    cases = query.order_by(EvalDatasetCase.id.asc()).all()

    return {
        "project": {
            "code": project.code,
            "name": project.name,
        },
        "version": version.version,
        "status": version.status,
        "case_count": len(cases),
        "published_at": version.published_at.isoformat() if version.published_at else None,
        "items": [
            {
                "id": c.id,
                "question": c.question,
                "ground_truth": c.ground_truth,
                "expected_chunks": c.expected_chunks or [],
                "category": c.category,
                "source": c.source,
                "created_by": c.created_by,
                "created_at": c.created_at.isoformat() if c.created_at else None,
            }
            for c in cases
        ],
    }


def get_pending_reviews(db: DBSession, project_id: Optional[int] = None) -> List[EvalDatasetCase]:
    query = db.query(EvalDatasetCase).filter(
        EvalDatasetCase.status == EvalCaseStatus.PENDING_REVIEW.value
    )
    if project_id:
        query = query.join(EvalDatasetVersion).filter(EvalDatasetVersion.project_id == project_id)
    return query.order_by(EvalDatasetCase.created_at.asc()).all()

# -*- coding: utf-8 -*-
"""
种子数据脚本：生成钢铁行业评测集第一版本
运行方式：在 backend 目录执行 python scripts/seed_eval_data.py
"""
import sys
import os

# 确保 backend/app 在 sys.path 中
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.models.database import get_session_local, Base, get_engine
from app.models.eval import (
    EvalProject, EvalDatasetVersion, EvalDatasetCase,
    EvalCaseStatus, EvalVersionStatus,
)

# ==================== 评测用例数据 ====================

SEED_CASES = [
    # ---------- 规格咨询 ----------
    {
        "question": "DC01 冷轧钢卷的厚度范围是多少？",
        "ground_truth": "DC01 冷轧钢卷标准厚度范围为 0.3mm～3.0mm，宽度范围为 800mm～1850mm。具体规格需根据客户需求定制。",
        "expected_chunks": [
            "DC01 冷轧低碳钢卷，执行标准 EN 10130/GB/T 5213，厚度 0.3-3.0mm，宽度 800-1850mm",
            "冷轧产品规格表：DC01 厚度公差 ±0.05mm（厚度≤1.5mm 时），±0.08mm（厚度 1.5-3.0mm 时）",
        ],
        "category": "spec_inquiry",
    },
    {
        "question": "Q235B 和 Q345B 有什么区别？各自用途是什么？",
        "ground_truth": "Q235B 屈服强度≥235MPa，用于一般结构件；Q345B 屈服强度≥345MPa，用于承重结构和高强度要求场景。Q345B 强度更高，价格也更高。",
        "expected_chunks": [
            "Q235B：屈服强度≥235MPa，抗拉强度 370-500MPa，适用于建筑钢结构、普通机械零件",
            "Q345B：屈服强度≥345MPa，抗拉强度 470-630MPa，适用于桥梁、高层建筑、重型机械",
            "Q345B 对比 Q235B：强度高约 47%，价格高约 10%-15%",
        ],
        "category": "spec_inquiry",
    },
    {
        "question": "热轧和冷轧钢卷有什么区别，怎么选？",
        "ground_truth": "热轧（HR）高温轧制，表面较粗糙，尺寸精度低，价格低，适合结构件；冷轧（CR）常温轧制，表面光滑，尺寸精度高，价格贵，适合外观件和精密零件。根据表面要求和精度要求选择。",
        "expected_chunks": [
            "热轧钢卷（HR）：700-1250℃轧制，表面有氧化铁皮，厚度 1.2-25mm，价格较低",
            "冷轧钢卷（CR）：室温轧制后退火，表面光洁 Ra≤0.8μm，厚度 0.3-3.0mm，价格较高",
            "选型建议：结构件→热轧，外观件/冲压件→冷轧",
        ],
        "category": "spec_inquiry",
    },
    # ---------- 工艺咨询 ----------
    {
        "question": "SPCC 材料能做深拉伸件吗？需要注意什么？",
        "ground_truth": "SPCC 可以用于一般拉伸，但深拉伸推荐用 SPCD 或 SPCE。SPCD 的 r 值（塑性应变比）约 1.3-1.6，SPCE 的 r 值约 1.5-2.0，深拉伸性能更好。同时注意选择合适的冲压油和模具间隙。",
        "expected_chunks": [
            "SPCC：一般用冷轧钢板，r 值≈1.0-1.3，适用于浅拉伸和折弯",
            "SPCD：深拉伸用冷轧钢板，r 值≈1.3-1.6，适用于中等深度拉伸",
            "SPCE：超深拉伸用冷轧钢板，r 值≈1.5-2.0，适用于复杂深拉伸件",
            "深拉伸工艺建议：模具间隙取板厚 1.1-1.2 倍，使用极压润滑油",
        ],
        "category": "process_inquiry",
    },
    {
        "question": "65Mn 弹簧钢的热处理工艺参数是什么？",
        "ground_truth": "65Mn 淬火温度 810-840℃（油冷），回火温度根据硬度要求选择：420-480℃回火得 HRC 35-45，200-300℃回火得 HRC 50-55。淬火后硬度可达 HRC 60 以上。",
        "expected_chunks": [
            "65Mn 弹簧钢，含 C 0.62-0.70%，Mn 0.90-1.20%，淬透性好",
            "淬火工艺：810-840℃加热保温后油冷，硬度 ≥HRC 60",
            "中温回火（420-480℃）：获得回火屈氏体，HRC 35-45，用于弹性零件",
            "低温回火（200-300℃）：消除应力，HRC 50-55，用于耐磨零件",
        ],
        "category": "process_inquiry",
    },
    {
        "question": "钢厂可以直接提供定尺开平吗？最小起订量是多少？",
        "ground_truth": "钢卷可以做定尺开平加工，一般最小起订量 5-10 吨。定尺长度精度 ±1mm，对角线误差 ≤2mm/m。大批量（≥50 吨）可以免加工费。",
        "expected_chunks": [
            "开平加工能力：厚度 0.3-16mm，宽度 800-2000mm，长度 1000-12000mm",
            "最小起订量：整卷 5-10 吨，剪板 2 吨起",
            "定尺精度：长度 ±1mm，对角线 ≤2mm/m，毛刺高度 ≤0.1mm",
            "加工费：10 吨以下 80-120 元/吨，10-50 吨 60-80 元/吨，50 吨以上面议",
        ],
        "category": "process_inquiry",
    },
    # ---------- 价格咨询 ----------
    {
        "question": "现在 Q235B 4.0mm 热卷什么价格？含税吗？",
        "ground_truth": "Q235B 4.0mm 热轧卷当前市场价约 3850-4150 元/吨（含税出厂），具体价格根据订货量、付款方式和物流方案协商。建议直接联系业务经理获取当日真实报价。",
        "expected_chunks": [
            "热轧 Q235B 4.0×1500mm：出厂含税价 3850-4150 元/吨（价格每日波动）",
            "批量优惠：单规格 ≥50 吨可享 30-50 元/吨优惠",
            "付款方式：现汇比承兑优惠 20-30 元/吨，预付可再优惠",
        ],
        "category": "price_inquiry",
    },
    {
        "question": "价格能不能再优惠些？我们每月大概要 200 吨。",
        "ground_truth": "月采购量 200 吨属于中等客户，可以申请阶梯价格。一般 100 吨以上优惠 50-80 元/吨，200 吨以上优惠 80-120 元/吨。建议签季度长约，价格锁定可以更优惠。",
        "expected_chunks": [
            "阶梯价格表：<50 吨基准价，50-100 吨优惠 30 元/吨，100-200 吨优惠 50-80 元/吨，≥200 吨优惠 80-120 元/吨",
            "季度长约优势：价格按均价-100 元/吨锁定，规避市场波动风险",
            "200 吨/月对应年 2400 吨，可按年度框架协议申请更高折扣",
        ],
        "category": "price_inquiry",
    },
    # ---------- 交期咨询 ----------
    {
        "question": "下单后多久能发货？常规规格有没有现货？",
        "ground_truth": "常备库存的常规规格（如 Q235B 3-6mm）一般 3-5 个工作日发货。非标规格需排产，交期 15-25 个工作日。急单可协调加急，加急费约 50 元/吨。",
        "expected_chunks": [
            "现货规格：Q235B 3.0/4.0/5.0/6.0×1500mm，DC01 1.0/1.2/1.5×1250mm",
            "现货发货：3-5 个工作日（含开平加工），量大可分批出货",
            "排产交期：热轧 15-20 工作日，冷轧 20-25 工作日",
            "加急服务：加急费 50 元/吨，可缩短 5-7 工作日",
        ],
        "category": "delivery_inquiry",
    },
    {
        "question": "你们发什么物流？到广东佛山运费大概多少？",
        "ground_truth": "主要发汽运和铁路运输。到佛山汽运约 150-200 元/吨（32 吨车），铁路约 120-160 元/吨（60 吨车皮起）。出口走海运，具体需要到港核算。",
        "expected_chunks": [
            "汽运：13 米半挂 32-35 吨/车，运费按到货地核算，华东 60-120 元/吨，华南 150-200 元/吨",
            "铁路：60 吨/车皮起，运费低于汽运 15-25%，但需额外考虑两端短驳费",
            "海运：适用于大批量（≥500 吨），运费按集装箱或散货船核算",
            "佛山运费参考：汽运约 160-180 元/吨（天津/唐山出发）",
        ],
        "category": "delivery_inquiry",
    },
    # ---------- 质量异议 ----------
    {
        "question": "收到的钢卷有锈斑，怎么处理？能退货吗？",
        "ground_truth": "首先拍照取样发给业务经理，我们安排质检人员现场确认。一般情况：轻微浮锈可协商折价处理（折价 50-100 元/吨），严重锈蚀影响使用的可退换货。注意：运输途中淋雨造成的锈蚀不属于钢厂责任。",
        "expected_chunks": [
            "锈蚀等级判定：轻微浮锈（表面可擦除）→ 折价处理；中度锈蚀（有锈坑）→ 协商退换或大幅折价",
            "质量异议处理流程：48 小时内拍照取证→业务报质量部→3 工作日现场确认→出具处理意见",
            "钢厂免责情形：运输途中雨淋、仓储不当进水、超过保质期（热轧 3 个月/冷轧 6 个月）",
            "折价参考：轻微浮锈 50-100 元/吨，中度锈蚀 200-400 元/吨",
        ],
        "category": "quality_issue",
    },
    {
        "question": "这批料的厚度公差超出标准了，怎么索赔？",
        "ground_truth": "首先确认是按什么标准交货的（GB/T 709 或 EN 10051）。实际测量值超出标准公差范围的，可提出索赔。准备第三方检测报告（如 SGS），索赔一般为超出公差部分的重量 × 单价 + 加工损失。",
        "expected_chunks": [
            "厚度公差标准：GB/T 709 B 级（常规）、C 级（精密），EN 10051 1/2 公差（精密）",
            "索赔流程：提供第三方检测报告→钢厂确认→协商赔偿方案",
            "赔偿计算：超差部分按废品价格计算 + 额外加工损失（如冲压模具损坏）",
            "退货标准：超差比例 ≥5% 可整车退货，<5% 按折价或换货处理",
        ],
        "category": "quality_issue",
    },
    # ---------- 超范围（与钢铁无关的问题） ----------
    {
        "question": "你们卖不锈钢管吗？304 无缝管的。",
        "ground_truth": "本公司主营碳钢板卷产品（热轧+冷轧），不生产不锈钢产品。如有需求可推荐兄弟公司或合作伙伴。建议联系不锈钢专营厂家如青山、太钢、宝钢不锈钢事业部。",
        "expected_chunks": [
            "公司经营范围：碳钢热轧卷、冷轧卷、镀锌卷，不包含不锈钢产品",
        ],
        "category": "out_of_scope",
    },
    {
        "question": "能不能提供 CNC 精密加工后的成品零件？",
        "ground_truth": "公司是钢厂一级代理商，只提供卷板原材料，不提供 CNC 加工服务。如果您需要板材+加工一条龙，可以推荐我们合作的下游冲压/机加工供应商。",
        "expected_chunks": [
            "公司主营业务：钢铁板材贸易（卷、板），不涉及深加工",
            "可协助对接下游加工资源：冲压、激光切割、CNC 加工、焊接等",
        ],
        "category": "out_of_scope",
    },
    {
        "question": "你们提供钢结构安装施工吗？",
        "ground_truth": "公司不提供安装施工服务。我们只供应钢结构所需的热轧 H 型钢、工字钢和钢板原材料。如需施工团队可以协助介绍当地钢结构安装公司。",
        "expected_chunks": [
            "公司主营：钢材贸易，产品包括 H 型钢、工字钢、中厚板等，不提供施工安装服务",
        ],
        "category": "out_of_scope",
    },
]


def seed():
    """写入种子数据"""
    engine = get_engine()
    Base.metadata.create_all(bind=engine)

    SessionLocal = get_session_local()
    db = SessionLocal()

    try:
        # ---------- 创建项目 ----------
        existing_project = db.query(EvalProject).filter(EvalProject.code == "hot_rolling").first()
        if existing_project:
            print(f"[SKIP] 项目 hot_rolling 已存在 (id={existing_project.id})")
            project = existing_project
        else:
            project = EvalProject(
                code="hot_rolling",
                name="热轧",
                description="热轧钢卷销售知识库评测项目",
                created_by="admin",
            )
            db.add(project)
            db.commit()
            db.refresh(project)
            print(f"[OK] 创建项目: {project.name} (id={project.id})")

        # ---------- 创建 V1.0 版本 ----------
        existing_version = db.query(EvalDatasetVersion).filter(
            EvalDatasetVersion.project_id == project.id,
            EvalDatasetVersion.version == "V1.0",
        ).first()

        if existing_version:
            print(f"[SKIP] 版本 V1.0 已存在 (id={existing_version.id})")
            version = existing_version
        else:
            version = EvalDatasetVersion(
                project_id=project.id,
                version="V1.0",
                title="V1.0 热轧钢卷基础评测集",
                description="首版评测集，覆盖规格咨询、工艺咨询、价格咨询、交期咨询、质量异议、超范围 6 大分类共 15 条用例",
                changelog="初始版本，15 条用例覆盖 6 个分类",
                status=EvalVersionStatus.DRAFT.value,
                created_by="admin",
            )
            db.add(version)
            db.commit()
            db.refresh(version)
            print(f"[OK] 创建版本: {version.version} (id={version.id})")

        # ---------- 写入用例 ----------
        created_count = 0
        skipped_count = 0

        for i, case_data in enumerate(SEED_CASES):
            existing_case = db.query(EvalDatasetCase).filter(
                EvalDatasetCase.version_id == version.id,
                EvalDatasetCase.question == case_data["question"],
            ).first()

            if existing_case:
                skipped_count += 1
                continue

            case = EvalDatasetCase(
                version_id=version.id,
                question=case_data["question"],
                ground_truth=case_data["ground_truth"],
                expected_chunks=case_data["expected_chunks"],
                category=case_data["category"],
                source="manual",
                status=EvalCaseStatus.APPROVED.value,  # 直接通过
                created_by="admin",
                reviewed_by="admin",
            )
            db.add(case)
            created_count += 1

        db.commit()

        # 更新 version 的 case_count
        from sqlalchemy import func
        count = db.query(func.count(EvalDatasetCase.id)).filter(
            EvalDatasetCase.version_id == version.id,
            EvalDatasetCase.status == EvalCaseStatus.APPROVED.value,
        ).scalar() or 0
        version.case_count = count
        db.commit()

        print(f"[OK] 用例: 新增 {created_count} 条, 跳过 {skipped_count} 条")
        print(f"[OK] 版本 V1.0 共 {version.case_count} 条已通过用例")
        print()
        print("===== 种子数据写入完成 =====")
        print(f"  项目: {project.name} ({project.code})")
        print(f"  版本: {version.version} — {version.title}")
        print(f"  用例: {version.case_count} 条 (已审批通过)")
        print()
        print("分类分布:")
        cat_names = {
            "spec_inquiry": "规格咨询",
            "process_inquiry": "工艺咨询",
            "price_inquiry": "价格咨询",
            "delivery_inquiry": "交期咨询",
            "quality_issue": "质量异议",
            "out_of_scope": "超范围",
        }
        for cat_id, cat_name in cat_names.items():
            cat_count = db.query(func.count(EvalDatasetCase.id)).filter(
                EvalDatasetCase.version_id == version.id,
                EvalDatasetCase.category == cat_id,
            ).scalar() or 0
            status_str = "[v]" if cat_count > 0 else "[-]"
            print(f"  {status_str} {cat_name} ({cat_id}): {cat_count} 条")

    finally:
        db.close()


if __name__ == "__main__":
    seed()

"""首轮修复后冻结的40题；首次结果独立保留，发现的缺陷转入回归。"""

from evaluation.retrieval_cases import RetrievalCase

_QUESTIONS = (
    ("普通读者最多同时借阅几本图书？", "library_loan"),
    ("图书的首次借阅期限有多长？", "library_loan"),
    ("一本书续借后能多借几天？", "library_loan"),
    ("已经被预约的书还能办理续借吗？", "library_reserved"),
    ("有人预约后，图书会保留多久？", "library_reserved"),
    ("阅读古籍时应该怎样支撑书页？", "library_archive"),
    ("古籍的装订线可以直接按压吗？", "library_archive"),
    ("读者卡丢了，第一步应做什么？", "library_card"),
    ("补办读者卡要交多少费用？", "library_card"),
    ("古籍室最晚什么时候允许入场？", "library_hours"),
    ("水样冷藏的温度要求是什么？", "sample_cold"),
    ("水样送到实验室的时限是多久？", "sample_cold"),
    ("土样应该放在什么环境保存？", "sample_dry"),
    ("土样也放在水样冷藏柜里吗？", "sample_dry"),
    ("样品交接记录需要包含哪些人员？", "sample_chain"),
    ("交接记录和瓶身标签怎样核对编号？", "sample_chain"),
    ("检测完成的土样保留多少天？", "sample_disposal"),
    ("保留期结束后，谁核对样品编号？", "sample_disposal"),
    ("X2 使用哪种供电方式？", "sensor_x2"),
    ("X20 进行校准的间隔是什么？", "sensor_x20"),
    ("Boreal 审核实验记录的责任人是谁？", "project_boreal"),
    ("Borealis 项目的实验记录交给谁审核？", "project_borealis"),
    ("访客能否从公开查询看到报告草稿？", "archive_permission"),
    ("新报告发布时需要准备哪些版本凭证？", "archive_version"),
    ("引用旧报告要标注哪个版本？", "archive_version"),
    ("查准率计算时，全部返回数放在哪里？", "metric_precision"),
    ("全部相关数属于哪个检索指标的分母？", "metric_recall"),
    ("一个问题完全没找到相关结果，MRR如何计入？", "metric_mrr"),
    ("nDCG为什么需要理想排序？", "metric_ndcg"),
    ("预约木工坊需要提前多少天？", "workshop_booking"),
    ("开始前几小时能取消木工坊预约？", "workshop_booking"),
    ("木工切割时需要佩戴什么？", "workshop_safety"),
    ("急停按钮应在什么时候检查？", "workshop_safety"),
    ("安全培训记录能代替每次开机检查吗？", "workshop_training"),
    ("安全培训的记录有效期有多长？", "workshop_training"),
    ("雷电预警时怎样处置天文台穹顶？", "observatory_cloud"),
    ("超过多少云量应停止观测？", "observatory_cloud"),
    ("从图书馆借阅书籍必须提交社保卡吗？", None),
    ("X21 型传感器的校准周期是什么？", None),
    ("中秋节图书馆的临时营业时段是什么？", None),
)

HELDOUT_CASES = tuple(
    RetrievalCase(
        f"heldout-{index:02}",
        question,
        {source: 2} if source else {},
        "fresh_unseen_expression" if source else "no_match",
        "按公开正文事实冻结的新表达",
    )
    for index, (question, source) in enumerate(_QUESTIONS, start=1)
)

"""独立公开合成检索验收；标签来自正文事实，在运行排序前固定。

本文件不导入检索实现。不把参数组合当成不同的用户问题；同一问题的相关
来源可以有多个。grade=2 表示直接回答，grade=1 表示解释所需的辅助依据。
这些实验室/图书馆事实是自行编写的夹具，不代表实际机构的规定。
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class RetrievalCase:
    case_id: str
    question: str
    relevance: dict[str, int]
    category: str
    rationale: str
    priority: tuple[str, ...] = ()


INDEPENDENT_CORPUS = {
    "library_loan": "星河图书馆：普通读者借书期限为二十一天，每人最多借四本。到期前可以续借一次，续借延长七天。",
    "library_reserved": "星河图书馆：已被其他读者预约的图书不能续借，读者须在到期日归还。预约保留四十八小时。",
    "library_archive": "古籍阅览室只提供馆内阅览，禁止外借。翻页时使用托架，禁止直接按压装订线。",
    "library_card": "星河图书馆读者卡遗失后须先挂失，再凭身份证明补办；补办费用为十二元。挂失立即停止借阅权限。",
    "library_hours": "星河图书馆周二至周日开放，周一闭馆。普通阅览区开放时间为九点至十八点；古籍室十六点停止入场。",
    "sample_cold": "青岚实验室的水样在四摄氏度保存，采样后六小时内送检。瓶身标注采样日期、地点和批次编号。",
    "sample_dry": "青岚实验室的土样在阴凉干燥处保存，采样后三天内送检。土样不得放入水样冷藏柜。",
    "sample_chain": "每次样品交接均记录交出人、接收人、交接时间和样品编号。记录中的编号必须与瓶身标签一致。",
    "sample_disposal": "检测后的水样保留七天，土样保留十四天；保留期结束后由两名工作人员核对编号并登记销毁。",
    "sensor_x2": "传感器 X2 用于温度采集，每十秒上传一次读数。X2 的电池容量为一千毫安时，每季度校准一次。",
    "sensor_x20": "传感器 X20 用于空气湿度采集，每三十秒上传一次读数。X20 使用外接电源，每月校准一次。",
    "sensor_m2": "传感器 M2 测量气压，每分钟上传一次读数。M2 报警阈值由值班工程师设置，温度不在其测量范围。",
    "sensor_gap": "传感器断线期间的读数属于缺失，不得填为零。恢复连接后上报的缓存读数保留原采集时间。",
    "sensor_calibration": "校准时先记录参考仪器编号，再比较三组参考读数。误差超出容许范围时停止使用，并提交维修工单。",
    "project_boreal": "Boreal 项目研究极光相机，周五发布实验记录，由林舟负责审核。记录只描述公开合成图像。",
    "project_borealis": "Borealis 项目研究海洋浮标，周三发布实验记录，由陈月负责审核。浮标数据每小时汇总。",
    "project_orion": "Orion 项目的成果包括望远镜支架和观测日志。观测日志每晚备份，硬件图纸在发布前经过双人评审。",
    "archive_retention": "开放档案库的访问日志保存九十天，研究报告保存五年。保存期结束后先审核保留义务，再登记删除。",
    "archive_backup": "开放档案库每天凌晨生成完整备份，每周日进行恢复演练。备份失败时通知值班员，保留上一份可用备份。",
    "archive_permission": "开放档案库的访客只读公开报告；编辑者可以提交草稿，审核者负责发布。草稿不能通过公开查询获取。",
    "archive_version": "发布报告必须指定版本号和审核记录。旧版本继续保留用于追溯，引用报告时标注所用版本号。",
    "metric_precision": "查准率 Precision 表示返回的结果中有多少是相关结果。计算方式为相关返回数除以全部返回数。",
    "metric_recall": "查全率 Recall 表示所有相关结果中有多少被找回。计算方式为相关返回数除以全部相关数。",
    "metric_mrr": "平均倒数排名 MRR 先取每个问题第一个相关结果的排名倒数，再对问题求平均。完全未找到时记为零。",
    "metric_ndcg": "nDCG 是实际排序的折损累计收益与理想排序收益的比值，可以使用不同相关等级衡量排序质量。",
    "workshop_booking": "木工坊预约须至少提前一天提交，迟到十五分钟即释放工位。预约取消须在开始前两小时完成。",
    "workshop_safety": "木工坊开机前检查护罩和急停按钮；切割时佩戴护目镜。发现护罩破损，停止操作并通知管理员。",
    "workshop_training": "首次使用木工坊切割机必须完成安全培训，培训记录有效期为十二个月。培训不能替代每次开机前的检查。",
    "observatory_cloud": "云量超过百分之六十时停止天文观测；雷电预警期间关闭穹顶。值班员每小时记录云量和风速。",
    "observatory_export": "公开天文图像使用 PNG 格式导出，观测读数使用 CSV 格式导出。导出文件注明采集时间和仪器编号。",
    "distraction_sensor": "传感器演示区介绍温度、湿度、气压等概念。" * 40
    + "演示区不提供任何设备型号的上传周期或校准规则。",
    "distraction_library": "图书馆展板展示读者、借书、续借、预约等词语。" * 35
    + "展板不构成借阅规则，不含借阅期限或人数上限。",
    "distraction_metrics": "检索展板提到 Precision、Recall、MRR、nDCG 和排序。" * 30
    + "展板只列术语，不解释任何计算方式。",
    "distraction_archive": "档案库宣传册提到备份、版本、日志、报告和发布。" * 30
    + "宣传册不规定保存期限、备份频率或审批职责。",
}


def _case(
    number, question, sources, category="direct", rationale="正文直接规定所问事实", priority=()
):
    return RetrievalCase(
        f"independent-{number:02d}", question, sources, category, rationale, priority
    )


INDEPENDENT_CASES = [
    _case(1, "普通读者一次最多借几本书，借多久？", {"library_loan": 2}),
    _case(2, "续借能延长多少天？", {"library_loan": 2}),
    _case(3, "图书已被预约还能续借吗？", {"library_reserved": 2}),
    _case(4, "古籍可以带出图书馆吗？", {"library_archive": 2}),
    _case(5, "读者卡丢失后的处理顺序？", {"library_card": 2}),
    _case(6, "周一能去星河图书馆吗？", {"library_hours": 2}),
    _case(7, "水样保存温度和送检期限？", {"sample_cold": 2}),
    _case(8, "土样能放入水样冷藏柜吗？", {"sample_dry": 2}),
    _case(9, "样品交接需要登记哪些信息？", {"sample_chain": 2}),
    _case(10, "检测完的土样保留多少天？", {"sample_disposal": 2}),
    _case(11, "X2 的读数上传周期是多少？", {"sensor_x2": 2}, "entity_near_match"),
    _case(12, "X20 多久上传一次读数？", {"sensor_x20": 2}, "entity_near_match"),
    _case(13, "X2 是外接电源吗？", {"sensor_x2": 2}, "entity_near_match"),
    _case(14, "X20 的校准频率？", {"sensor_x20": 2}, "entity_near_match"),
    _case(15, "M2 能测温度吗？", {"sensor_m2": 2}, "entity_near_match"),
    _case(16, "断线读数能填零吗？", {"sensor_gap": 2}),
    _case(17, "校准误差超限后继续使用设备吗？", {"sensor_calibration": 2}),
    _case(18, "Boreal 实验记录由谁审核？", {"project_boreal": 2}, "entity_near_match"),
    _case(19, "Borealis 哪一天发布实验记录？", {"project_borealis": 2}, "entity_near_match"),
    _case(20, "Orion 的硬件图纸发布前经过什么评审？", {"project_orion": 2}),
    _case(21, "访问日志与研究报告分别保存多久？", {"archive_retention": 2}),
    _case(22, "完整备份失败后如何处理？", {"archive_backup": 2}),
    _case(23, "访客可以查询未发布草稿吗？", {"archive_permission": 2}),
    _case(24, "引用旧版本研究报告需要注明什么？", {"archive_version": 2}),
    _case(25, "预约木工坊迟到十五分钟会怎样？", {"workshop_booking": 2}),
    _case(26, "切割机护罩破损时如何操作？", {"workshop_safety": 2}),
    _case(27, "安全培训记录的有效期？", {"workshop_training": 2}),
    _case(28, "雷电预警时穹顶怎么处理？", {"observatory_cloud": 2}),
    _case(29, "公开天文图像用什么格式导出？", {"observatory_export": 2}),
    _case(
        30,
        "如果只关注返回结果里相关项的比例，应该看哪个指标？",
        {"metric_precision": 2},
        "concept_paraphrase",
        "查准率定义为返回集合中的相关比例",
    ),
    _case(
        31,
        "衡量遗漏了多少相关结果的指标是什么？",
        {"metric_recall": 2},
        "concept_paraphrase",
        "查全率以全部相关结果为分母",
    ),
    _case(
        32,
        "第一个正确结果越靠前，哪个检索指标会越高？",
        {"metric_mrr": 2},
        "concept_paraphrase",
        "MRR 使用第一个相关排名的倒数",
    ),
    _case(
        33,
        "哪项排序指标能给不同程度的相关文档不同收益？",
        {"metric_ndcg": 2},
        "concept_paraphrase",
        "nDCG 使用分级收益",
    ),
    _case(
        34,
        "怎样衡量返回结果的干净程度，也就是查准率？",
        {"metric_precision": 2},
        "length_distraction",
    ),
    _case(35, "传感器 X2 上传与校准分别多久一次？", {"sensor_x2": 2}, "length_distraction"),
    _case(36, "图书馆借书期限和续借期限分别是什么？", {"library_loan": 2}, "length_distraction"),
    _case(37, "档案库完整备份频率和恢复演练频率？", {"archive_backup": 2}, "length_distraction"),
    _case(
        38,
        "水样保存与样品交接分别有哪些要求？",
        {"sample_cold": 2, "sample_chain": 2},
        "multi_evidence",
    ),
    _case(
        39, "X2 和 X20 的上传周期分别是多少？", {"sensor_x2": 2, "sensor_x20": 2}, "multi_evidence"
    ),
    _case(
        40,
        "Boreal 和 Borealis 分别由谁审核实验记录？",
        {"project_boreal": 2, "project_borealis": 2},
        "multi_evidence",
    ),
    _case(
        41,
        "档案库的日志保存期与完整备份频率分别是多少？",
        {"archive_retention": 2, "archive_backup": 2},
        "multi_evidence",
    ),
    _case(
        42,
        "预约木工坊后，首次使用切割机要培训和检查什么？",
        {"workshop_training": 2, "workshop_safety": 2, "workshop_booking": 1},
        "multi_evidence",
        "培训和开机检查是直接依据，预约规则是辅助依据",
        ("workshop_training", "workshop_safety"),
    ),
    _case(
        43,
        "研究报告发布和公开访问分别由哪个角色负责？",
        {"archive_permission": 2, "archive_version": 1},
        "multi_evidence",
        "权限规定角色，版本要求解释发布条件",
        ("archive_permission",),
    ),
    _case(
        44,
        "查准率 Precision 和查全率 Recall 的分母分别是什么？",
        {"metric_precision": 2, "metric_recall": 2},
        "multi_evidence",
    ),
    _case(
        45,
        "水样和土样检测后的保留期限，以及交接编号怎么核对？",
        {"sample_disposal": 2, "sample_chain": 2},
        "multi_evidence",
    ),
    _case(46, "quantumflux zebraprism", {}, "no_match", "语料没有这些词及其事实"),
    _case(47, "🦄🚀🪐", {}, "no_match", "语料没有表情表达的所求事实"),
    _case(48, "X2000 的电池容量是多少？", {}, "no_match", "语料只有 X2/X20/M2，没有 X2000 规格"),
    _case(
        49,
        "Boreally 项目由谁审核？",
        {},
        "no_match",
        "不能用 Boreal/Borealis 的负责人回答不存在项目",
    ),
    _case(50, "木工坊预约的退款手续费是多少？", {}, "no_match", "预约规定未提供收费与退款手续费"),
    _case(51, "图书馆在春节几点开放？", {}, "no_match", "常规营业时间不构成节假日营业安排"),
    _case(
        52,
        "How often does X20 send readings?",
        {"sensor_x20": 2},
        "concept_paraphrase",
        "英文释义问的是 X20 上传周期，正文含型号和中文周期",
    ),
]

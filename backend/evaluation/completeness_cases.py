"""2026-10-07 新公开场景验收；独立于原 52 题和业务账本。"""

CORPUS = {
    "reagent_storage": "北辰药剂必须避光保存于八摄氏度，开封后两天内使用。",
    "specimen_handover": "标本交接必须登记交接时间、容器编号以及接收人。",
    "report_publish": "检验报告发布由审核员负责；发布前必须填写报告版本号。",
    "report_archive": "检验报告归档必须记录归档日期和审核签名，保留四年。",
    "package_transfer": "包裹转运必须使用密封箱，每次转运不超过三小时。",
    "permit_review": "访客许可审批由值班主管负责，申请材料必须包含到访日期。",
    "log_store": "运行日志存储必须保存六十天，存储介质每日检查。",
    "backup_restore": "备份恢复演练每月进行，恢复结束必须核对文件数量。",
    "public_access": "公开目录只读查询开放给访客；目录管理员负责更新。",
    "image_download": "图像下载使用 PNG 格式，文件必须注明拍摄时间。",
    "display_only": "宣传展板提到药剂保存、标本交接、报告发布、归档、包裹转运、许可审批、日志存储和图像下载。"
    * 24,
}

PAIRS = (
    ("药剂保存", "标本交接", ("reagent_storage", "specimen_handover")),
    ("检验报告发布", "检验报告归档", ("report_publish", "report_archive")),
    ("包裹转运", "访客许可审批", ("package_transfer", "permit_review")),
    ("运行日志存储", "备份恢复演练", ("log_store", "backup_restore")),
    ("公开目录访问", "图像下载", ("public_access", "image_download")),
)


def cases():
    for left, right, sources in PAIRS:
        for connector, suffix in (
            ("与", "分别有哪些要求？"),
            ("和", "分别遵守什么规范？"),
            ("以及", "分别怎么处理？"),
            ("、", "分别有什么规定？"),
        ):
            yield left + connector + right + suffix, set(sources)

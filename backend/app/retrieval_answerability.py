"""抽取式回答前的局部事实约束；候选相关分数不代表问题一定可答。"""

from __future__ import annotations

import re

from app.retrieval import SearchResult


def question_facets(question: str) -> tuple[str, ...]:
    """拆分显式并列的检索主题；不增添正文之外的业务事实。"""
    topic = re.split(r"分别|各自", question, maxsplit=1)[0]
    parts = [item.strip(" ，,？?。") for item in re.split(r"以及|和|与|及|、", topic)]
    return tuple(parts) if 2 <= len(parts) <= 4 and all(len(item) >= 2 for item in parts) else ()


def facet_evidence_rank(facet: str, source: SearchResult) -> tuple:
    """优先同一句的主题和动作，避免相邻双字词造成虚假覆盖。"""
    actions = list(
        re.finditer(r"保存|存储|发布|交接|移交|运输|转运|借阅|访问|归档|审批|审核|下载|分母", facet)
    )
    if not actions:
        return (False, False, False, source.score)
    match = actions[-1]
    action = match.group()
    subject = re.sub(r"^(?:研究|有关|相关)", "", facet[: match.start()]).strip()
    if len(subject) > 4:
        subject = subject[-4:]
    variants = {
        "访问": ("访问", "查询", "只读", "阅读"),
        "保存": ("保存", "存放", "贮藏"),
        "交接": ("交接", "移交"),
        "发布": ("发布", "发行"),
    }.get(action, (action,))
    sentences = re.split(r"[。！？\n；]", source.text)
    matching = [
        sentence
        for sentence in sentences
        if subject and subject in sentence and any(term in sentence for term in variants)
    ]
    # 单纯罗列术语不应压过具有义务、职责、公式或操作信息的依据。
    factual = any(
        re.search(
            r"必须|需要|负责|表示|除以|标注|登记|须|可以|只读|[一二三四五六七八九十0-9]+(?:小时|分钟|天|度)",
            sentence,
        )
        for sentence in matching
    )
    return (factual, bool(matching), any(term in source.text for term in variants), source.score)


# 类别词不是具体对象编号。其余英文名和含数字型号须逐词出现在证据中。
GENERIC_ENGLISH = frozenset({"sop", "faq", "sku", "api", "rag", "top", "the", "what", "how", "is"})
SPECIAL_TIME = re.compile(r"春节|国庆(?:节)?|中秋(?:节)?|节假日|节日|周末|凌晨|夜间|工作日")
FEE_QUESTION = re.compile(r"手续费|费率|收费|费用|多少钱|价格")
FEE_EVIDENCE = re.compile(
    r"手续费|费率|收费|费用|价格|免费|不收|[元¥￥]|\b(?:CNY|USD|EUR|GBP)\b", re.I
)
PERMISSION_QUESTION = re.compile(
    r"^([\u4e00-\u9fff]{2,24}?)(可不可以|能不能|是否可以|是否允许|是否必须|是否需要|可以|能否|必须|需要|要不要)(.+)吗[？?]?$"
)
PERMISSION_EVIDENCE = re.compile(r"只能|仅能|只提供|仅提供|不允许|不能|禁止|不得|可以|允许|支持")
REQUIREMENT_EVIDENCE = re.compile(r"必须|需要|须|凭|出示|提交|提供|无需|不需|不得|禁止")
REQUIRED_OBJECT = re.compile(r"^(?:提交|提供|出示|携带|持有|上传|填写)([\u4e00-\u9fff]{2,12})$")


def _permission_supported(permission: re.Match[str], text: str) -> bool:
    subject, modal, action = permission.groups()
    if modal in {"必须", "需要", "要不要", "是否必须", "是否需要"}:
        required = REQUIRED_OBJECT.fullmatch(action)
        # 显式材料/证件必须在证据中出现；相似借阅资料不能证明证件义务。
        return bool(required and required.group(1) in text and REQUIREMENT_EVIDENCE.search(text))
    # “古籍的装订线”可能在两个句子中分别出现，不能要求正文也使用同一语序。
    subjects = [part for part in subject.split("的") if part]
    return bool(
        subjects and all(part in text for part in subjects) and PERMISSION_EVIDENCE.search(text)
    )


def select_answerable_evidence(question: str, sources: list[SearchResult]) -> list[SearchResult]:
    """拒绝型号/英文对象错配、特殊日期偷换和缺费用依据的候选。

    只检查可明确解析的约束，不宣称通用语义蕴含或完整幻觉检测。
    多证据保留所有支持片段；不能用“有相似词”替代所问限定条件。
    """
    anchors = {
        item.lower() for item in re.findall(r"(?<![a-zA-Z0-9_])[A-Z][a-zA-Z0-9_-]*", question)
    } - GENERIC_ENGLISH
    anchors.update(re.findall(r"[a-z]+[0-9][a-z0-9_-]*", question.lower()))
    special_times = set(SPECIAL_TIME.findall(question))
    permission = PERMISSION_QUESTION.search(re.sub(r"^(?:请问|我想知道)", "", question))
    all_tokens = set(
        re.findall(r"[a-z][a-z0-9_-]*", " ".join(source.text for source in sources).lower())
    )
    if not anchors.issubset(all_tokens):
        return []
    result = []
    for source in sources:
        evidence_tokens = set(re.findall(r"[a-z][a-z0-9_-]*", source.text.lower()))
        if anchors and not anchors.intersection(evidence_tokens):
            continue
        if special_times and not all(time in source.text for time in special_times):
            continue
        if FEE_QUESTION.search(question) and not FEE_EVIDENCE.search(source.text):
            continue
        if permission and not _permission_supported(permission, source.text):
            continue
        result.append(source)
    return result

# -*- coding: utf-8 -*-
"""洒脱 · 脱敏引擎

纯 Python 标准库实现,不依赖任何第三方包。
识别 → 替换为统一编号占位符(〔姓名1〕〔机构1〕…),并生成映射表,
映射表可用于事后还原。
"""

import re
from dataclasses import dataclass, field


# ---------------------------------------------------------------- 规则定义

@dataclass(frozen=True)
class Rule:
    entity_type: str          # 内部类型名
    label: str                # 占位符前缀,如「姓名」→ 〔姓名1〕
    pattern: "re.Pattern"
    confidence: float = 1.0


RULES = [
    # 身份证(18 位为主,兼容 15 位旧证)
    Rule("ID_CARD", "证件", re.compile(
        r"(?<!\d)(?:"
        r"\d{6}(?:18|19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx]"
        r"|\d{6}\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}"
        r")(?!\d)")),

    # 手机号(含中间打码的残号)
    Rule("PHONE", "电话", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    Rule("PHONE", "电话", re.compile(r"(?<!\d)1[3-9]\d[×xX＊*]{4}\d{4}(?!\d)"), 0.9),
    # 座机
    Rule("PHONE", "电话", re.compile(r"(?<!\d)0\d{2,3}-\d{7,8}(?!\d)"), 0.9),

    # 邮箱
    Rule("EMAIL", "邮箱", re.compile(
        r"(?<![A-Za-z0-9_.-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"
        r"(?![A-Za-z0-9_.-])")),

    # 银行卡号:13-19 位连续数字,要求附近有银行语境,避免误伤普通编号
    Rule("BANK_CARD", "银行卡", re.compile(
        r"(?:(?:卡号|账号|账户|银行卡|存折|卡)\s*[:：]?\s*)(?<!\d)(\d{13,19})(?!\d)"), 0.9),

    # 统一社会信用代码
    Rule("USCC", "信用代码", re.compile(
        r"(?<![0-9A-Z])9[0-9A-Z]{17}(?![0-9A-Z])"
        r"|(?<![0-9A-Z])[1-5Y][0-9A-Z]{17}(?![0-9A-Z])"), 0.9),

    # 案号:(2024)京01民终1234号 等
    Rule("CASE_NUMBER", "案号", re.compile(
        r"[（(]\s*\d{4}\s*[）)]\s*[一-龥]{1,6}\d{0,4}"
        r"[一-龥]{1,6}\d{1,8}\s*号"), 0.95),

    # 车牌号
    Rule("PLATE", "车牌", re.compile(
        r"(?<![一-龥A-Z0-9])"
        r"[一-龥][A-Z](?:[A-Z0-9]{5,6})"
        r"(?![一-龥A-Z0-9])"), 0.85),

    # IP 地址
    Rule("IP", "IP", re.compile(r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)"), 0.9),
]

# 机构名:以公司/律所/银行等后缀结尾的中文串(规则较宽,可在页面关闭)
ORG_SUFFIX = (
    "有限责任公司|股份有限公司|有限公司|集团公司|集团有限公司|集团|"
    "律师事务所|事务所|会计师事务所|"
    "合伙企业|分公司|支行|分行|银行|医院|学校|大学|研究院|研究所"
)
ORG_RULE = Rule("ORG", "机构", re.compile(
    r"[一-龥（）()]{2,30}?(?:" + ORG_SUFFIX + r")"), 0.8)

# 机构命中后按主体黑名单过滤(「甲方银行」这类是称谓+行业词,不是机构名)
ORG_SUFFIX_RE = re.compile(r"(?:" + ORG_SUFFIX + r")$")
ORG_BODY_BLOCKLIST = {
    "甲方", "乙方", "丙方", "丁方", "己方", "对方", "各方",
    "国有", "商业", "政策", "人民", "城市", "农村",
}

# 地址:省/市/区 + 路/街/道 + 号/楼栋/室(可多段,规则较宽,默认关闭)
ADDR_RULE = Rule("ADDRESS", "地址", re.compile(
    r"[一-龥]{2,8}(?:省|自治区|市|区|县)"
    r"[一-龥]{0,20}?(?:路|街|道|巷|大道|胡同)"
    r"[一-龥\d]{0,20}?(?:号|室|栋|楼|单元|层)"
    r"(?:[一-龥\d]{0,10}?(?:号|室|栋|楼|单元|层))*"), 0.7)

# 金额(默认关闭)
MONEY_RULE = Rule("MONEY", "金额", re.compile(
    r"(?:人民币|RMB|¥|￥|US\$|\$)?\s*"
    r"[0-9]+(?:,[0-9]{3})*(?:\.[0-9]{1,6})?\s*"
    r"(?:万元|亿元|元|万美元|亿美元|美元|欧元|港元)"
    r"|[（(]\s*[零壹贰叁肆伍陆柒捌玖拾佰仟万亿圆元角分整正]+\s*[）)]"), 0.8)

# 日期(默认关闭)
DATE_RULE = Rule("DATE", "日期", re.compile(
    r"\d{4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*日|\d{4}[-/.]\d{1,2}[-/.]\d{1,2}"), 0.8)

# 人名启发式:称谓前的 2-3 字(默认开启,可在页面关闭)
PERSON_HINT_RULE = Rule("PERSON", "姓名", re.compile(
    r"[一-龥]{2,3}(?=(?:先生|女士|律师|老师|经理|总监|董事长|法官|检察官|总))"), 0.7)


TYPE_LABELS = {
    "ID_CARD": "证件", "PHONE": "电话", "EMAIL": "邮箱",
    "BANK_CARD": "银行卡", "USCC": "信用代码", "CASE_NUMBER": "案号",
    "PLATE": "车牌", "IP": "IP", "ORG": "机构", "ADDRESS": "地址",
    "MONEY": "金额", "DATE": "日期", "PERSON": "姓名", "CUSTOM": "自定义",
}

# 页面上的开关 → 规则
TOGGLE_RULES = {
    "org": [ORG_RULE],
    "address": [ADDR_RULE],
    "money": [MONEY_RULE],
    "date": [DATE_RULE],
    "person_hint": [PERSON_HINT_RULE],
}

# 识别优先级:先确定的强规则先占位,避免重叠冲突
BASE_ORDER = ["ID_CARD", "BANK_CARD", "USCC", "PHONE", "EMAIL",
              "CASE_NUMBER", "PLATE", "IP"]


# ---------------------------------------------------------------- 引擎

@dataclass
class Hit:
    start: int
    end: int
    text: str
    entity_type: str
    confidence: float = 1.0


def _collect_hits(text, enabled_types, custom_words):
    """收集所有候选命中,custom_words: [{word, label}]"""
    hits = []

    # 自定义词表优先(用户明确指定,优先级最高)
    for item in custom_words:
        word = (item.get("word") or "").strip()
        if not word:
            continue
        label = (item.get("label") or "自定义").strip() or "自定义"
        for m in re.finditer(re.escape(word), text):
            hits.append(Hit(m.start(), m.end(), m.group(), "CUSTOM:" + label, 1.0))

    active = list(RULES)
    for key, rules in TOGGLE_RULES.items():
        if enabled_types.get(key, key in ("org", "person_hint")):
            active.extend(rules)

    for rule in active:
        if rule.entity_type in BASE_ORDER and \
                not enabled_types.get(rule.entity_type.lower(), True):
            continue
        for m in rule.pattern.finditer(text):
            # 银行卡规则的捕获组只含卡号本身,不带「卡号:」等语境前缀
            if rule.entity_type == "BANK_CARD" and m.groups():
                s, e = m.span(1)
            else:
                s, e = m.start(), m.end()
            # 机构误伤过滤:「甲方银行」这类称谓+行业词不算机构名
            if rule.entity_type == "ORG":
                body = ORG_SUFFIX_RE.sub("", text[s:e])
                if body in ORG_BODY_BLOCKLIST or len(body) < 2:
                    continue
            hits.append(Hit(s, e, text[s:e], rule.entity_type, rule.confidence))
    return hits


def _resolve_overlaps(hits):
    """去重叠:按(起点升序、长度降序、置信度降序)排序,贪心保留"""
    hits.sort(key=lambda h: (h.start, -(h.end - h.start), -h.confidence))
    kept, last_end = [], -1
    for h in hits:
        if h.start >= last_end:
            kept.append(h)
            last_end = h.end
    return kept


def redact(text, enabled_types=None, custom_words=None):
    """返回 {redacted, entities, mapping}

    mapping: {占位符: 原文},entities: [{token, original, type, label, count}]
    """
    enabled_types = enabled_types or {}
    custom_words = custom_words or []

    hits = _resolve_overlaps(_collect_hits(text, enabled_types, custom_words))

    # 同一原文 → 同一占位符
    value_to_token = {}
    counters = {}
    mapping = {}
    entity_index = {}

    def token_for(hit):
        raw_label = hit.entity_type.split(":", 1)[-1] \
            if hit.entity_type.startswith("CUSTOM:") \
            else TYPE_LABELS.get(hit.entity_type, "敏感")
        if hit.text in value_to_token:
            return value_to_token[hit.text]
        counters[raw_label] = counters.get(raw_label, 0) + 1
        token = "〔%s%d〕" % (raw_label, counters[raw_label])
        value_to_token[hit.text] = token
        mapping[token] = hit.text
        base_type = hit.entity_type.split(":", 1)[0]
        entity_index[token] = {
            "token": token, "original": hit.text,
            "type": base_type, "label": raw_label, "count": 0,
        }
        return token

    out, last = [], 0
    for h in hits:
        token = token_for(h)
        entity_index[token]["count"] += 1
        out.append(text[last:h.start])
        out.append(token)
        last = h.end
    out.append(text[last:])

    return {
        "redacted": "".join(out),
        "entities": sorted(entity_index.values(),
                           key=lambda e: (e["label"], e["token"])),
        "mapping": mapping,
    }


def restore(text, mapping):
    """用映射表把占位符换回原值(先换长的,避免前缀冲突)"""
    for token in sorted(mapping, key=len, reverse=True):
        text = text.replace(token, mapping[token])
    return text

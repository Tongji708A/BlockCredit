# -*- coding: utf-8 -*-
"""
示范验证场景数据（确定性生成）

场景：某重大基础设施工程供应链，12 家参与主体（总承包、专业分包、
材料/设备供应、监理、勘察设计、物流、劳务），2025-03-03 至
2025-06-20 共 16 周的履约行为存证流水。

- 事件按主体"行为画像"分阶段随机生成（固定随机种子，可复现）；
- 其中 S04（商品混凝土供应商）设置为恶化案例：逾期→质量整改→
  安全隐患→合同违约，用于演示动态降级与红色预警闭环；
- 每周一将全网信用评级快照摘要锚定上链（研究内容三：评级结果
  可回溯、可验真）；
- 网络拓扑采用 2 阶单纯形分形（Sierpinski 剖分）：12 个主体节点 +
  3 个骨干中继 + 1 个平台核心节点（研究内容一的可视化出口）。
"""
import hashlib
import random
from datetime import datetime, timedelta

from .blockchain import SpatioTemporalChain, canonical, evidence_content_hash
from .credit import CreditEngine, EVENT_TYPES
from .identity import DIDRegistry
from .risk import RiskEngine

NOW = datetime(2025, 6, 20, 12, 0, 0)
START = datetime(2025, 3, 3, 8, 0, 0)          # 第 0 周周一
RNG = random.Random(20250601)

SUBJECTS = [
    {"id": "S01", "name": "沪泰建设集团",     "role": "工程总承包",  "region": "上海·杨浦"},
    {"id": "S02", "name": "同舟工程监理咨询", "role": "监理咨询",    "region": "上海·四平路"},
    {"id": "S03", "name": "明州钢结构制造",   "role": "材料供应·钢构", "region": "浙江·宁波"},
    {"id": "S04", "name": "长三角商砼供应",   "role": "材料供应·混凝土", "region": "江苏·昆山"},
    {"id": "S05", "name": "华虹电气设备",     "role": "设备供应·电气", "region": "上海·嘉定"},
    {"id": "S06", "name": "宏远机电安装",     "role": "专业分包·机电", "region": "上海·浦东"},
    {"id": "S07", "name": "启元智能幕墙",     "role": "专业分包·幕墙", "region": "江苏·苏州"},
    {"id": "S08", "name": "澄江岩土勘察设计院", "role": "勘察设计",  "region": "上海·徐汇"},
    {"id": "S09", "name": "北固物流运输",     "role": "物流服务",    "region": "江苏·南通"},
    {"id": "S10", "name": "曙光劳务服务",     "role": "劳务分包",    "region": "安徽·合肥"},
    {"id": "S11", "name": "绿洲环保建材",     "role": "材料供应·环保", "region": "浙江·湖州"},
    {"id": "S12", "name": "沧浪智慧安防",     "role": "设备供应·安防", "region": "上海·闵行"},
]

# 行为画像：主体 -> [(起始周, 结束周, {事件类型: 权重}, (周事件数下限, 上限))]
PROFILES = {
    "S01": [(0, 15, {"delivery_ontime": 4, "quality_pass": 3,
                     "coop_positive": 2, "payment_ontime": 2,
                     "cert_valid": 1}, (2, 3))],
    "S02": [(0, 15, {"quality_pass": 4, "coop_positive": 3,
                     "cert_valid": 1}, (0, 2))],
    "S03": [(0, 15, {"delivery_ontime": 4, "quality_pass": 2,
                     "delivery_late": 1, "payment_ontime": 1}, (1, 2))],
    # 恶化案例：前期正常 → 中期逾期/整改 → 近期重大负面
    "S04": [(0, 5,  {"delivery_ontime": 3, "quality_pass": 2,
                     "payment_ontime": 1}, (1, 2)),
            (6, 10, {"delivery_late": 4, "quality_rework": 3,
                     "payment_delay": 2, "delivery_ontime": 1}, (1, 3)),
            (11, 15, {"delivery_late": 3, "quality_rework": 3,
                      "complaint": 2, "payment_delay": 2}, (2, 3))],
    "S05": [(0, 15, {"delivery_ontime": 4, "quality_pass": 2,
                     "coop_positive": 1, "payment_ontime": 1}, (1, 2))],
    # 质量短板案例：5 月起质量整改聚集（触发维度短板/负面聚集预警）
    "S06": [(0, 9,  {"delivery_ontime": 3, "quality_pass": 2,
                     "payment_delay": 1}, (1, 2)),
            (10, 15, {"quality_rework": 4, "delivery_ontime": 1,
                      "payment_delay": 1}, (1, 3))],
    # 改善案例：投诉整改后协同向好
    "S07": [(0, 7,  {"delivery_late": 2, "complaint": 1,
                     "delivery_ontime": 2}, (1, 2)),
            (8, 15, {"delivery_ontime": 4, "coop_positive": 3,
                     "quality_pass": 2}, (1, 2))],
    "S08": [(0, 15, {"quality_pass": 3, "coop_positive": 2,
                     "delivery_ontime": 2, "cert_valid": 1}, (0, 2))],
    "S09": [(0, 15, {"delivery_ontime": 3, "delivery_late": 2,
                     "coop_positive": 1}, (1, 2))],
    "S10": [(0, 8,  {"complaint": 2, "cert_issue": 1,
                     "delivery_ontime": 2, "payment_delay": 1}, (1, 2)),
            (9, 15, {"delivery_ontime": 3, "coop_positive": 2,
                     "quality_pass": 1}, (1, 2))],
    "S11": [(0, 15, {"delivery_ontime": 3, "quality_pass": 2,
                     "payment_ontime": 1, "cert_valid": 1}, (0, 2))],
    "S12": [(0, 15, {"delivery_ontime": 3, "quality_pass": 2,
                     "coop_positive": 1}, (0, 1))],
}

# 恶化案例的关键事件（精确日期钉死，保证演示叙事）
PINNED_EVENTS = [
    ("S04", "safety_incident", datetime(2025, 5, 28, 14, 20),
     "搅拌站骨料仓作业区发现重大安全隐患，监理下发停工整改单"),
    ("S04", "contract_breach", datetime(2025, 6, 5, 10, 30),
     "C60 混凝土第 11 批次强度检测不合格且逾期未整改，构成合同违约"),
]

CONTENT_TEMPLATES = {
    "delivery_ontime": "第{n}批{item}按合同节点交付，验收合格",
    "delivery_late":   "第{n}批{item}逾期 {d} 天交付，影响工序衔接",
    "quality_pass":    "{item}进场抽检合格（检验批 {n}）",
    "quality_rework":  "{item}检验批 {n} 不符合设计要求，下发整改通知",
    "safety_incident": "现场安全巡查发现重大隐患，责令停工整改",
    "contract_breach": "未按合同约定履行主要义务，构成违约",
    "payment_ontime":  "工程进度款第 {n} 期结算支付及时",
    "payment_delay":   "分包/材料款第 {n} 期支付拖延 {d} 天",
    "coop_positive":   "跨标段协同配合良好，获监理例会通报表扬",
    "complaint":       "收到关于{item}的投诉/纠纷登记",
    "cert_valid":      "企业资质与安全生产许可年检通过",
    "cert_issue":      "特种作业人员持证抽查发现瑕疵，限期整改",
}
ITEMS = ["钢构件", "商品混凝土", "机电设备", "幕墙单元", "环保建材",
         "安防设备", "劳务作业", "运输批次", "深化图纸", "监理资料"]


def _gen_events(registry_records):
    events = []
    counter = {}
    for subject in SUBJECTS:
        sid = subject["id"]
        for start_w, end_w, weights, per_week in PROFILES[sid]:
            types, wts = zip(*weights.items())
            for week in range(start_w, end_w + 1):
                for _ in range(RNG.randint(*per_week)):
                    etype = RNG.choices(types, weights=wts, k=1)[0]
                    day = RNG.randint(0, 6)
                    occurred = (START + timedelta(weeks=week, days=day,
                                                  hours=RNG.randint(0, 9),
                                                  minutes=RNG.choice(
                                                      (0, 10, 20, 30, 40, 50))))
                    if occurred >= NOW - timedelta(hours=18):
                        continue
                    counter[sid] = counter.get(sid, 0) + 1
                    events.append(_make_evidence(
                        subject, etype, occurred, counter[sid],
                        registry_records))
    for sid, etype, occurred, content in PINNED_EVENTS:
        subject = next(s for s in SUBJECTS if s["id"] == sid)
        counter[sid] = counter.get(sid, 0) + 1
        events.append(_make_evidence(subject, etype, occurred, counter[sid],
                                     registry_records, content=content))
    events.sort(key=lambda e: e["occurred_at"])
    for i, ev in enumerate(events, 1):
        ev["evidence_id"] = "EV-2025-%04d" % i
        ev["content_hash"] = evidence_content_hash(ev)
    return events


def _make_evidence(subject, etype, occurred, seq, registry_records,
                   content=None):
    if content is None:
        content = CONTENT_TEMPLATES[etype].format(
            n=RNG.randint(1, 40), item=RNG.choice(ITEMS),
            d=RNG.randint(2, 12))
    return {
        "evidence_id": "",                       # 排序后统一编号
        "type": etype, "type_name": EVENT_TYPES[etype][0],
        "subject_id": subject["id"], "subject_name": subject["name"],
        "content": content,
        "attrs": {"contract_no": f"HT-2025-{subject['id']}",
                  "project": "示范性重大工程（一期）"},
        "occurred_at": occurred.strftime("%Y-%m-%dT%H:%M:%S"),
        "region": subject["region"],
        "submitter_did": registry_records[subject["id"]]["did"],
    }


def _snapshot_evidences(credit_engine, platform_did):
    """每周一 08:30 将全网评级快照摘要锚定上链。"""
    snapshots = []
    monday = START + timedelta(weeks=1)
    seq = 1
    while monday <= NOW:
        at = monday.replace(hour=8, minute=30)
        scores = {sid: credit_engine.score_at(sid, at)["score"]
                  for sid in credit_engine.subjects}
        digest = hashlib.sha256(canonical(scores)).hexdigest()
        avg = round(sum(scores.values()) / len(scores), 1)
        ev = {
            "evidence_id": "EV-SNAP-%02d" % seq,
            "type": "credit_snapshot", "type_name": "信用快照锚定",
            "subject_id": "-", "subject_name": "平台核心节点",
            "content": f"全网 {len(scores)} 家信用主体评级快照锚定，"
                       f"均分 {avg}，摘要 {digest[:16]}…",
            "attrs": {"digest": digest, "avg_score": avg},
            "occurred_at": at.strftime("%Y-%m-%dT%H:%M:%S"),
            "region": "平台域",
            "submitter_did": platform_did,
        }
        ev["content_hash"] = evidence_content_hash(ev)
        snapshots.append(ev)
        monday += timedelta(weeks=1)
        seq += 1
    return snapshots


def _fractal_topology(subjects, ratings):
    """2 阶 Sierpinski 单纯形剖分：15 个格点 + 平台核心节点。"""
    a, b, c = (50.0, 8.0), (5.0, 88.0), (95.0, 88.0)
    triangles, addr_of = [], {}

    def mid(p, q):
        return (round((p[0] + q[0]) / 2, 2), round((p[1] + q[1]) / 2, 2))

    def gasket(p, q, r, depth, addr):
        if depth == 0:
            triangles.append(((p, q, r), addr))
            for v in (p, q, r):
                addr_of.setdefault(v, addr)
            return
        pq, qr, rp = mid(p, q), mid(q, r), mid(r, p)
        gasket(p, pq, rp, depth - 1, addr + ".0")
        gasket(pq, q, qr, depth - 1, addr + ".1")
        gasket(rp, qr, r, depth - 1, addr + ".2")

    gasket(a, b, c, 2, "Δ2")
    vertices = sorted(addr_of, key=lambda v: (v[1], v[0]))
    relays = {mid(a, b), mid(b, c), mid(c, a)}
    subject_slots = [v for v in vertices if v not in relays]

    nodes, links = [], []
    slot_of = {}
    for subject, v in zip(subjects, subject_slots):
        rating = ratings[subject["id"]]
        slot_of[subject["id"]] = v
        nodes.append({"name": subject["name"], "x": v[0], "y": v[1],
                      "subject_id": subject["id"], "rating": rating,
                      "simplex_addr": addr_of[v],
                      "kind": "subject"})
    for i, v in enumerate(sorted(relays)):
        nodes.append({"name": f"骨干中继 R{i+1}", "x": v[0], "y": v[1],
                      "kind": "relay", "simplex_addr": addr_of[v]})
    core = (50.0, 64.0)
    nodes.append({"name": "平台核心节点", "x": core[0], "y": core[1],
                  "kind": "core", "simplex_addr": "Δ0"})

    seen = set()
    for (p, q, r), _ in triangles:
        for e in ((p, q), (q, r), (r, p)):
            key = tuple(sorted(e))
            if key not in seen:
                seen.add(key)
                links.append({"source": _node_index(nodes, e[0]),
                              "target": _node_index(nodes, e[1])})
    core_idx = len(nodes) - 1
    for v in sorted(relays):
        links.append({"source": core_idx, "target": _node_index(nodes, v)})
    return {"nodes": nodes, "links": links,
            "simplex_addr_of": {sid: addr_of[v]
                                for sid, v in slot_of.items()}}


def _node_index(nodes, pos):
    for i, n in enumerate(nodes):
        if (n["x"], n["y"]) == pos:
            return i
    raise KeyError(pos)


def build_world():
    registry = DIDRegistry()
    platform = registry.create_did("信用基础设施平台核心节点", "平台核心",
                                   "上海·同济", "2025-03-03T09:00:00")
    records = {}
    for i, s in enumerate(SUBJECTS):
        records[s["id"]] = registry.create_did(
            s["name"], s["role"], s["region"],
            (START + timedelta(hours=1, minutes=7 * i)
             ).strftime("%Y-%m-%dT%H:%M:%S"))
        s["did"] = records[s["id"]]["did"]

    events = _gen_events(records)
    credit = CreditEngine(SUBJECTS, events, NOW)
    snapshots = _snapshot_evidences(credit, platform["did"])
    all_evidences = sorted(events + snapshots,
                           key=lambda e: e["occurred_at"])

    chain = SpatioTemporalChain(platform["did"])
    ratings = {s["id"]: credit.score_at(s["id"], NOW)["rating"]
               for s in SUBJECTS}
    topology = _fractal_topology(SUBJECTS, ratings)

    by_day = {}
    for ev in all_evidences:
        by_day.setdefault(ev["occurred_at"][:10], []).append(ev)
    for day in sorted(by_day):
        evs = by_day[day]
        first = next((e for e in evs if e["subject_id"] != "-"), evs[0])
        domain = {
            "region": first["region"],
            "simplex_addr": topology["simplex_addr_of"].get(
                first["subject_id"], "Δ0"),
        }
        seal_time = max(e["occurred_at"] for e in evs)
        seal = (datetime.fromisoformat(seal_time) + timedelta(minutes=2))
        chain.add_block(evs, domain, seal.strftime("%Y-%m-%dT%H:%M:%S"))

    risk = RiskEngine(credit, events, NOW)
    alerts = risk.evaluate()

    return {
        "registry": registry, "platform": platform, "records": records,
        "subjects": SUBJECTS, "events": events, "evidences": all_evidences,
        "chain": chain, "credit": credit, "risk": risk, "alerts": alerts,
        "topology": topology, "now": NOW,
    }

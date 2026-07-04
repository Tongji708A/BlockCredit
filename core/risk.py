# -*- coding: utf-8 -*-
"""
风险预警引擎

对应任务书研究内容四"结合动态信用评级和项目特征信息设计风险预警
机制"。规则集（可扩展）：

  R1 综合信用分 < 55                     → 红色（重大风险）
  R2 30 日内综合信用分下降 ≥ 8 分         → 橙色（趋势恶化）
  R3 存在单一维度得分 < 45               → 黄色（维度短板）
  R4 近 30 日负面存证 ≥ 3 条             → 橙色（行为聚集）
  R5 60 日内发生合同违约或安全隐患事件    → 红色（重大事件）

预警按主体聚合，附处置建议与处置状态，形成"存证 → 评级 → 预警 →
处置"的管理闭环。
"""
from datetime import datetime, timedelta

from .credit import DIMENSIONS, EVENT_TYPES

RULES = [
    {"id": "R1", "name": "信用分红线", "level": "红色",
     "desc": "综合信用分低于 55 分"},
    {"id": "R2", "name": "趋势恶化", "level": "橙色",
     "desc": "30 日内综合信用分下降不少于 8 分"},
    {"id": "R3", "name": "维度短板", "level": "黄色",
     "desc": "任一评价维度得分低于 45 分"},
    {"id": "R4", "name": "负面行为聚集", "level": "橙色",
     "desc": "近 30 日负面存证不少于 3 条"},
    {"id": "R5", "name": "重大负面事件", "level": "红色",
     "desc": "60 日内发生合同违约或安全隐患事件"},
]

_LEVEL_ORDER = {"红色": 0, "橙色": 1, "黄色": 2}
_DIM_NAMES = {key: name for key, name, _ in DIMENSIONS}

SUGGESTIONS = {
    "R1": "暂停新增合同授予，启动履约保证金复核，约谈主体负责人",
    "R2": "列入重点监测名单，加密巡查与抽检频次，要求提交整改计划",
    "R3": "针对短板维度下发专项整改通知，限期复评",
    "R4": "开展专项检查，核实负面事件根因并留存整改存证",
    "R5": "启动合同风险处置预案，评估替代供应方案并保全证据链",
}


class RiskEngine:
    def __init__(self, credit_engine, evidences, now: datetime):
        self.credit = credit_engine
        self.evidences = evidences
        self.now = now

    def evaluate(self) -> list:
        alerts = []
        seq = 1
        for sid, subject in self.credit.subjects.items():
            cur = self.credit.score_at(sid, self.now)
            delta = self.credit.delta_30d(sid)
            neg_30d, major_60d = [], []
            for ev in self.evidences:
                if ev.get("subject_id") != sid:
                    continue
                polarity = EVENT_TYPES.get(ev["type"], (None, 0, {}))[1]
                t = datetime.fromisoformat(ev["occurred_at"])
                if polarity < 0 and self.now - t <= timedelta(days=30):
                    neg_30d.append(ev)
                if ev["type"] in ("contract_breach", "safety_incident") \
                        and self.now - t <= timedelta(days=60):
                    major_60d.append(ev)

            hits = []
            if cur["score"] < 55:
                hits.append(("R1", f"当前综合信用分 {cur['score']}，低于 55 分红线"))
            if delta <= -8:
                hits.append(("R2", f"30 日信用分变化 {delta} 分，恶化趋势明显"))
            weak = [(k, v) for k, v in cur["dims"].items() if v < 45]
            if weak:
                weak_txt = "、".join(
                    f"{_DIM_NAMES[k]} {v}" for k, v in weak)
                hits.append(("R3", f"维度短板：{weak_txt}"))
            if len(neg_30d) >= 3:
                hits.append(("R4", f"近 30 日负面存证 {len(neg_30d)} 条"))
            if major_60d:
                names = "、".join(
                    EVENT_TYPES[e["type"]][0] for e in major_60d[:2])
                hits.append(("R5",
                             f"60 日内重大负面事件 {len(major_60d)} 起（{names}）"))

            for rule_id, detail in hits:
                rule = next(r for r in RULES if r["id"] == rule_id)
                trigger_at = max(
                    (datetime.fromisoformat(e["occurred_at"])
                     for e in (neg_30d + major_60d)),
                    default=self.now - timedelta(days=2))
                alerts.append({
                    "alert_id": f"AL-2025-{seq:03d}",
                    "level": rule["level"], "rule_id": rule_id,
                    "rule_name": rule["name"],
                    "subject_id": sid, "subject_name": subject["name"],
                    "detail": detail,
                    "score": cur["score"], "rating": cur["rating"],
                    "triggered_at": trigger_at.strftime("%Y-%m-%d %H:%M"),
                    "suggestion": SUGGESTIONS[rule_id],
                    "status": "待处置",
                })
                seq += 1

        alerts.sort(key=lambda a: (_LEVEL_ORDER[a["level"]],
                                   -a["score"] * 0))
        # 处置状态：红色→处置中，最早的黄色→已闭环，其余待处置（演示口径）
        for a in alerts:
            if a["level"] == "红色":
                a["status"] = "处置中"
        yellows = [a for a in alerts if a["level"] == "黄色"]
        for a in yellows[len(yellows) // 2:]:
            a["status"] = "已闭环"
        return alerts

    def stats(self, alerts) -> dict:
        by_level = {"红色": 0, "橙色": 0, "黄色": 0}
        for a in alerts:
            by_level[a["level"]] += 1
        closed = sum(1 for a in alerts if a["status"] == "已闭环")
        handling = sum(1 for a in alerts if a["status"] == "处置中")
        return {
            "total": len(alerts), "by_level": by_level,
            "closed": closed, "handling": handling,
            "closure_rate": round(closed / len(alerts) * 100, 1)
            if alerts else 100.0,
        }

# -*- coding: utf-8 -*-
"""
动态信用评级引擎

对应任务书研究内容三"多维度综合评估项目参与者信用，实现动态信用
评价和管理"。模型要点：

- 六维评价指标：履约表现 / 质量安全 / 进度效率 / 资金资信 /
  合规资质 / 协作信誉，权重合计 1.0；
- 事件驱动 + 时间衰减：每条链上存证按事件类型对相应维度施加增减分，
  影响随时间指数衰减（半衰期 60 天），实现"近期行为权重更高"的
  动态特性；
- 维度基准分 70（中性），逐维裁剪至 [0,100]，综合分为加权和；
- 评级映射：AAA ≥92，AA ≥85，A ≥75，BBB ≥65，BB ≥55，B ≥45，
  其余 CCC。评级快照定期锚定上链（见 seed.py）。
"""
import math
from datetime import datetime, timedelta

DIMENSIONS = [
    ("performance",   "履约表现", 0.25),
    ("quality",       "质量安全", 0.20),
    ("schedule",      "进度效率", 0.15),
    ("finance",       "资金资信", 0.15),
    ("compliance",    "合规资质", 0.15),
    ("collaboration", "协作信誉", 0.10),
]

# 事件类型：名称、极性、维度影响
EVENT_TYPES = {
    "delivery_ontime": ("按期交付",     +1, {"performance": 4,  "schedule": 3}),
    "delivery_late":   ("逾期交付",     -1, {"performance": -6, "schedule": -5}),
    "quality_pass":    ("质量抽检合格", +1, {"quality": 3}),
    "quality_rework":  ("质量整改通知", -1, {"quality": -7, "schedule": -2}),
    "safety_incident": ("安全隐患事件", -1, {"quality": -10, "compliance": -6}),
    "contract_breach": ("合同违约",     -1, {"performance": -12, "finance": -8}),
    "payment_ontime":  ("结算支付及时", +1, {"finance": 4}),
    "payment_delay":   ("付款拖延",     -1, {"finance": -5, "collaboration": -2}),
    "coop_positive":   ("协同配合良好", +1, {"collaboration": 3}),
    "complaint":       ("投诉与纠纷",   -1, {"collaboration": -6}),
    "cert_valid":      ("资质年检通过", +1, {"compliance": 3}),
    "cert_issue":      ("资质瑕疵整改", -1, {"compliance": -8}),
    "credit_snapshot": ("信用快照锚定",  0, {}),
    "genesis":         ("创世区块",      0, {}),
}

BASE_SCORE = 70.0
HALF_LIFE_DAYS = 60.0
_LAMBDA = math.log(2) / HALF_LIFE_DAYS

GRADES = [(92, "AAA"), (85, "AA"), (75, "A"), (65, "BBB"),
          (55, "BB"), (45, "B"), (-1, "CCC")]


def rating_of(score: float) -> str:
    for threshold, grade in GRADES:
        if score >= threshold:
            return grade
    return "CCC"


class CreditEngine:
    def __init__(self, subjects, evidences, now: datetime):
        self.subjects = {s["id"]: s for s in subjects}
        self.now = now
        # 主体 -> [(时间, {维度: 影响}), ...]
        self._events = {s["id"]: [] for s in subjects}
        for ev in evidences:
            sid = ev.get("subject_id")
            impacts = EVENT_TYPES.get(ev["type"], (None, 0, {}))[2]
            if sid in self._events and impacts:
                t = datetime.fromisoformat(ev["occurred_at"])
                self._events[sid].append((t, impacts))
        for lst in self._events.values():
            lst.sort(key=lambda x: x[0])

    def dims_at(self, subject_id: str, at: datetime) -> dict:
        scores = {key: BASE_SCORE for key, _, _ in DIMENSIONS}
        for t, impacts in self._events.get(subject_id, ()):
            if t > at:
                break
            decay = math.exp(-_LAMBDA * (at - t).total_seconds() / 86400.0)
            for dim, delta in impacts.items():
                scores[dim] += delta * decay
        return {k: max(0.0, min(100.0, v)) for k, v in scores.items()}

    def composite(self, dims: dict) -> float:
        return sum(dims[key] * w for key, _, w in DIMENSIONS)

    def score_at(self, subject_id: str, at: datetime) -> dict:
        dims = self.dims_at(subject_id, at)
        score = round(self.composite(dims), 1)
        return {"dims": {k: round(v, 1) for k, v in dims.items()},
                "score": score, "rating": rating_of(score)}

    def series(self, subject_id: str, days: int = 105, step: int = 3):
        """近 days 天信用分序列，用于趋势曲线。"""
        points = []
        start = self.now - timedelta(days=days)
        t = start
        while t <= self.now:
            dims = self.dims_at(subject_id, t)
            points.append({"date": t.strftime("%m-%d"),
                           "score": round(self.composite(dims), 1)})
            t += timedelta(days=step)
        if points and points[-1]["date"] != self.now.strftime("%m-%d"):
            dims = self.dims_at(subject_id, self.now)
            points.append({"date": self.now.strftime("%m-%d"),
                           "score": round(self.composite(dims), 1)})
        return points

    def delta_30d(self, subject_id: str) -> float:
        cur = self.composite(self.dims_at(subject_id, self.now))
        prev = self.composite(
            self.dims_at(subject_id, self.now - timedelta(days=30)))
        return round(cur - prev, 1)

    def snapshot(self) -> list:
        """全部主体当前信用快照，按综合分降序。"""
        rows = []
        for sid, subject in self.subjects.items():
            cur = self.score_at(sid, self.now)
            rows.append({
                "id": sid, "name": subject["name"], "role": subject["role"],
                "region": subject["region"], "did": subject.get("did", ""),
                "score": cur["score"], "rating": cur["rating"],
                "dims": cur["dims"], "delta_30d": self.delta_30d(sid),
                "spark": [p["score"] for p in
                          self.series(sid, days=90, step=6)],
            })
        rows.sort(key=lambda r: -r["score"])
        for i, r in enumerate(rows, 1):
            r["rank"] = i
        return rows

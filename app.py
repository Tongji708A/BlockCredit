# -*- coding: utf-8 -*-
"""
时空区块链存证与信用管理基础设施平台 —— 原型系统 v1.0

同济大学 2024 年度学科交叉联合攻关项目（2024-6-YB-03 / 22120240564）
"基于高维分形拓扑的时空区块链存证与信用管理基础设施构建与应用研究"
工程与应用实践交付物。

启动：python app.py   （默认 http://127.0.0.1:8765）
"""
import os
from collections import Counter
from datetime import datetime, timedelta

from flask import Flask, jsonify, request, send_from_directory

from core.credit import DIMENSIONS, EVENT_TYPES, rating_of
from core.risk import RULES
from core.seed import build_world

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
app = Flask(__name__, static_folder=os.path.join(BASE_DIR, "static"),
            static_url_path="/static")
world = build_world()


def _chain_meta():
    chain = world["chain"]
    stamps = [datetime.fromisoformat(b.timestamp) for b in chain.blocks]
    gaps = [(b - a).total_seconds() / 3600
            for a, b in zip(stamps, stamps[1:])]
    return {
        "height": chain.height,
        "evidences": sum(len(b.evidences) for b in chain.blocks),
        "avg_interval_h": round(sum(gaps) / len(gaps), 1) if gaps else 0,
        "latest_hash": chain.blocks[-1].hash,
    }


@app.route("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.route("/api/overview")
def api_overview():
    chain = world["chain"]
    credit = world["credit"]
    alerts = world["alerts"]
    snap = credit.snapshot()
    meta = _chain_meta()

    rating_dist = Counter(r["rating"] for r in snap)
    daily = {}
    start_day = (world["now"] - timedelta(days=29)).date()
    for b in chain.blocks:
        d = datetime.fromisoformat(b.timestamp).date()
        if d >= start_day:
            rec = daily.setdefault(d.strftime("%m-%d"),
                                   {"evidences": 0, "blocks": 0})
            rec["evidences"] += len(b.evidences)
            rec["blocks"] += 1
    days = [(start_day + timedelta(days=i)).strftime("%m-%d")
            for i in range(30)]
    activity = {
        "days": days,
        "evidences": [daily.get(d, {}).get("evidences", 0) for d in days],
        "blocks": [daily.get(d, {}).get("blocks", 0) for d in days],
    }
    active_alerts = [a for a in alerts if a["status"] != "已闭环"]
    return jsonify({
        "now": world["now"].strftime("%Y-%m-%d %H:%M"),
        "kpis": {
            "height": meta["height"],
            "evidences": meta["evidences"],
            "subjects": len(world["subjects"]),
            "nodes": len(world["topology"]["nodes"]),
            "identities": len(world["registry"].records),
            "active_alerts": len(active_alerts),
            "avg_score": round(sum(r["score"] for r in snap) / len(snap), 1),
            "chain_ok": chain.verify_chain()["ok"],
            "avg_interval_h": meta["avg_interval_h"],
        },
        "topology": world["topology"],
        "rating_dist": [{"name": g, "value": n}
                        for g, n in sorted(rating_dist.items())],
        "activity": activity,
        "latest_blocks": [b.to_dict() for b in chain.blocks[-6:]][::-1],
        "alerts": active_alerts[:6],
        "top_subjects": snap[:5],
    })


@app.route("/api/chain")
def api_chain():
    limit = int(request.args.get("limit", 60))
    blocks = [b.to_dict() for b in world["chain"].blocks[::-1][:limit]]
    return jsonify({"meta": _chain_meta(), "blocks": blocks})


@app.route("/api/chain/verify")
def api_chain_verify():
    return jsonify(world["chain"].verify_chain())


@app.route("/api/block/<int:height>")
def api_block(height):
    chain = world["chain"]
    if height < 0 or height > chain.height:
        return jsonify({"error": "区块不存在"}), 404
    return jsonify(chain.blocks[height].to_dict(with_evidences=True))


@app.route("/api/identities")
def api_identities():
    registry = world["registry"]
    return jsonify({
        "platform_did": world["platform"]["did"],
        "records": [registry.records[d] for d in registry.order],
    })


@app.route("/api/auth/demo", methods=["POST"])
def api_auth_demo():
    payload = request.get_json(force=True) or {}
    sid = payload.get("subject_id", "S01")
    subject = next((s for s in world["subjects"] if s["id"] == sid), None)
    if subject is None:
        return jsonify({"error": "主体不存在"}), 404
    result = world["registry"].mutual_auth(
        world["platform"]["did"], subject["did"],
        at=world["now"].strftime("%Y-%m-%dT%H:%M:%S"))
    return jsonify(result)


@app.route("/api/evidence")
def api_evidence():
    limit = int(request.args.get("limit", 80))
    chain = world["chain"]
    rows = []
    for b in chain.blocks[::-1]:
        for ev in b.evidences[::-1]:
            rows.append({**{k: ev[k] for k in
                            ("evidence_id", "type", "type_name",
                             "subject_name", "content", "occurred_at",
                             "region", "content_hash")},
                         "block_height": b.height})
            if len(rows) >= limit:
                break
        if len(rows) >= limit:
            break
    return jsonify({"total": sum(len(b.evidences) for b in chain.blocks),
                    "rows": rows,
                    "types": [{"key": k, "name": v[0]}
                              for k, v in EVENT_TYPES.items()
                              if k not in ("genesis", "credit_snapshot")]})


@app.route("/api/evidence/verify", methods=["POST"])
def api_evidence_verify():
    payload = request.get_json(force=True) or {}
    return jsonify(world["chain"].verify_evidence(
        payload.get("evidence_id", "").strip()))


@app.route("/api/evidence/submit", methods=["POST"])
def api_evidence_submit():
    payload = request.get_json(force=True) or {}
    sid = payload.get("subject_id")
    etype = payload.get("type")
    content = (payload.get("content") or "").strip()
    subject = next((s for s in world["subjects"] if s["id"] == sid), None)
    if subject is None or etype not in EVENT_TYPES or not content:
        return jsonify({"error": "参数不完整"}), 400
    chain = world["chain"]
    seq = sum(len(b.evidences) for b in chain.blocks)
    ev = {
        "evidence_id": "EV-2025-%04d" % (seq + 1),
        "type": etype, "type_name": EVENT_TYPES[etype][0],
        "subject_id": sid, "subject_name": subject["name"],
        "content": content,
        "attrs": {"contract_no": f"HT-2025-{sid}",
                  "project": "示范性重大工程（一期）"},
        "occurred_at": datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),
        "region": subject["region"],
        "submitter_did": subject["did"],
    }
    block = chain.add_block(
        [ev],
        {"region": subject["region"],
         "simplex_addr": world["topology"]["simplex_addr_of"].get(sid, "Δ0")},
        datetime.now().strftime("%Y-%m-%dT%H:%M:%S"))
    return jsonify({"ok": True, "evidence": ev,
                    "block": block.to_dict()})


@app.route("/api/credit")
def api_credit():
    credit = world["credit"]
    return jsonify({
        "dimensions": [{"key": k, "name": n, "weight": w}
                       for k, n, w in DIMENSIONS],
        "subjects": credit.snapshot(),
    })


@app.route("/api/credit/<sid>")
def api_credit_detail(sid):
    credit = world["credit"]
    if sid not in credit.subjects:
        return jsonify({"error": "主体不存在"}), 404
    subject = credit.subjects[sid]
    cur = credit.score_at(sid, world["now"])
    events = [e for e in world["events"] if e["subject_id"] == sid]
    events.sort(key=lambda e: e["occurred_at"], reverse=True)
    return jsonify({
        "subject": {k: subject[k] for k in
                    ("id", "name", "role", "region", "did")},
        "score": cur["score"], "rating": cur["rating"],
        "dims": cur["dims"],
        "delta_30d": credit.delta_30d(sid),
        "series": credit.series(sid),
        "events": [{**{k: e[k] for k in
                       ("evidence_id", "type_name", "content",
                        "occurred_at")},
                    "polarity": EVENT_TYPES[e["type"]][1]}
                   for e in events[:12]],
    })


@app.route("/api/risk")
def api_risk():
    alerts = world["alerts"]
    stats = world["risk"].stats(alerts)
    weekly = {}
    for a in alerts:
        week = datetime.strptime(a["triggered_at"],
                                 "%Y-%m-%d %H:%M").strftime("%m-%d 周")
        wk = datetime.strptime(a["triggered_at"], "%Y-%m-%d %H:%M")
        monday = (wk - timedelta(days=wk.weekday())).strftime("%m-%d")
        weekly.setdefault(monday, Counter())[a["level"]] += 1
    weeks = sorted(weekly)
    trend = {
        "weeks": weeks,
        "红色": [weekly[w].get("红色", 0) for w in weeks],
        "橙色": [weekly[w].get("橙色", 0) for w in weeks],
        "黄色": [weekly[w].get("黄色", 0) for w in weeks],
    }
    return jsonify({"stats": stats, "alerts": alerts,
                    "rules": RULES, "trend": trend})


if __name__ == "__main__":
    print("STBC Credit Infrastructure prototype -> http://127.0.0.1:8765")
    app.run(host="127.0.0.1", port=8765, debug=False)

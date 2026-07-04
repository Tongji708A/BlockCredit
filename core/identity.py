# -*- coding: utf-8 -*-
"""
分布式身份（DID）注册与双向鉴权

对应任务书研究内容一"分布式身份双向鉴权的可信数据流动建模与控制"：
- 每个信用主体持有 Ed25519 密钥对，注册形成 did:stbc:… 标识；
- 主体与平台之间执行"挑战—应答"双向鉴权协议（五步），双方各自
  验证对方对随机挑战的签名后方可建立数据交换会话；
- 会话密钥由双方挑战值派生，用于后续数据可控流通授权。
"""
import hashlib
import secrets
from datetime import datetime

from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey, Ed25519PublicKey,
)
from cryptography.hazmat.primitives import serialization
from cryptography.exceptions import InvalidSignature


def _pub_hex(private_key: Ed25519PrivateKey) -> str:
    return private_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()


class DIDRegistry:
    def __init__(self, rng=None):
        self._keys = {}     # did -> Ed25519PrivateKey
        self.records = {}   # did -> 公开 DID 文档摘要
        self.order = []
        self._rng = rng

    def create_did(self, name, role, region, created_at) -> dict:
        private_key = Ed25519PrivateKey.generate()
        pub = _pub_hex(private_key)
        did = "did:stbc:" + hashlib.sha256(bytes.fromhex(pub)).hexdigest()[:16]
        record = {
            "did": did, "name": name, "role": role, "region": region,
            "public_key": pub, "created_at": created_at,
            "doc_hash": hashlib.sha256(
                (did + pub + name).encode("utf-8")).hexdigest(),
            "status": "有效",
        }
        self._keys[did] = private_key
        self.records[did] = record
        self.order.append(did)
        return record

    def sign(self, did: str, message: bytes) -> str:
        return self._keys[did].sign(message).hex()

    def verify(self, did: str, message: bytes, signature_hex: str) -> bool:
        record = self.records.get(did)
        if record is None:
            return False
        pub = Ed25519PublicKey.from_public_bytes(
            bytes.fromhex(record["public_key"]))
        try:
            pub.verify(bytes.fromhex(signature_hex), message)
            return True
        except InvalidSignature:
            return False

    def mutual_auth(self, platform_did: str, subject_did: str,
                    at: str | None = None) -> dict:
        """主体 ⇄ 平台 双向鉴权（挑战—应答），返回逐步执行记录。"""
        ts = at or datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        subject = self.records[subject_did]
        steps = []

        nonce_a = secrets.token_bytes(16)          # 主体挑战
        steps.append({
            "step": 1, "actor": subject["name"], "direction": "主体 → 平台",
            "action": "发起接入请求，携带 DID 与随机挑战 N_A",
            "payload": f"N_A = {nonce_a.hex()}", "ok": True,
        })

        nonce_b = secrets.token_bytes(16)          # 平台挑战
        msg_a = nonce_a + ts.encode() + subject_did.encode()
        sig_platform = self.sign(platform_did, msg_a)
        steps.append({
            "step": 2, "actor": "平台核心节点", "direction": "平台 → 主体",
            "action": "以平台私钥签名 N_A‖ts‖DID_主体 应答，并下发平台挑战 N_B",
            "payload": f"Sig_P = {sig_platform[:32]}… ; N_B = {nonce_b.hex()}",
            "ok": True,
        })

        ok_platform = self.verify(platform_did, msg_a, sig_platform)
        steps.append({
            "step": 3, "actor": subject["name"], "direction": "主体侧验证",
            "action": "以平台公钥验证 Sig_P —— 平台身份真实性确认",
            "payload": "Ed25519.Verify(PK_平台, Sig_P) = " +
                       ("通过" if ok_platform else "失败"),
            "ok": ok_platform,
        })

        msg_b = nonce_b + ts.encode() + platform_did.encode()
        sig_subject = self.sign(subject_did, msg_b)
        steps.append({
            "step": 4, "actor": subject["name"], "direction": "主体 → 平台",
            "action": "以主体私钥签名 N_B‖ts‖DID_平台 应答",
            "payload": f"Sig_S = {sig_subject[:32]}…", "ok": True,
        })

        ok_subject = self.verify(subject_did, msg_b, sig_subject)
        steps.append({
            "step": 5, "actor": "平台核心节点", "direction": "平台侧验证",
            "action": "以主体公钥验证 Sig_S —— 主体身份真实性确认",
            "payload": "Ed25519.Verify(PK_主体, Sig_S) = " +
                       ("通过" if ok_subject else "失败"),
            "ok": ok_subject,
        })

        success = ok_platform and ok_subject
        session_key = hashlib.sha256(nonce_a + nonce_b).hexdigest()
        steps.append({
            "step": 6, "actor": "双方", "direction": "会话建立",
            "action": "双向鉴权通过，派生会话密钥 K = SHA-256(N_A‖N_B)，"
                      "在授权数据域内开放可信数据流动"
                      if success else "鉴权失败，拒绝建立会话",
            "payload": f"K 指纹 = {session_key[:24]}…", "ok": success,
        })
        return {
            "ok": success, "at": ts,
            "subject": {k: subject[k] for k in
                        ("did", "name", "role", "region")},
            "platform_did": platform_did,
            "session_key_fp": session_key[:24],
            "steps": steps,
        }

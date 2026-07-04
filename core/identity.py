# -*- coding: utf-8 -*-
"""DID registry facade backed by PROute Chain SM2 identities."""

from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import datetime
from typing import Any


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROUTE_ROOT = os.path.abspath(os.path.join(PROJECT_ROOT, "..", "PROute-Chain"))
SDK_ROOT = os.path.join(PROUTE_ROOT, "sdk")
DEFAULT_CLI = os.path.join(PROUTE_ROOT, "core", "target", "release", "pchain_cli.exe")
DEFAULT_RPC = "http://127.0.0.1:8881"

_NO_PROXY = "127.0.0.1,localhost"
os.environ["NO_PROXY"] = ",".join(
    part for part in [os.environ.get("NO_PROXY"), _NO_PROXY] if part
)
os.environ["no_proxy"] = ",".join(
    part for part in [os.environ.get("no_proxy"), _NO_PROXY] if part
)

if SDK_ROOT not in sys.path:
    sys.path.insert(0, SDK_ROOT)

from proute_chain import Client, Identity  # noqa: E402
from proute_chain import auth as proute_auth  # noqa: E402


_IDENTITIES_BY_DID: dict[str, Identity] = {}


def identity_for_did(did: str) -> Identity | None:
    return _IDENTITIES_BY_DID.get(did)


def _client() -> Client:
    return Client(
        os.environ.get("PROUTE_RPC_URL", DEFAULT_RPC),
        cli_path=os.environ.get("PROUTE_CLI_PATH", DEFAULT_CLI),
    )


def _challenge_message(challenge: Any) -> bytes:
    if isinstance(challenge, bytes):
        return challenge
    if isinstance(challenge, str):
        return challenge.encode("utf-8")
    return json.dumps(
        challenge, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


class DIDRegistry:
    def __init__(self, rng=None):
        self.client = _client()
        self._keys: dict[str, Identity] = {}
        self.records = {}
        self.order = []
        self._rng = rng

    def create_did(self, name, role, region, created_at) -> dict:
        identity = self.client.generate_identity()
        did = proute_auth.make_did(identity)
        record = {
            "did": did,
            "name": name,
            "role": role,
            "region": region,
            "public_key": identity.public_key,
            "address": identity.address,
            "algorithm": identity.algorithm or "SM2/SM3",
            "created_at": created_at,
            "doc_hash": hashlib.sha256(
                (did + identity.public_key + name).encode("utf-8")
            ).hexdigest(),
            "status": "valid",
        }
        self._keys[did] = identity
        _IDENTITIES_BY_DID[did] = identity
        self.records[did] = record
        self.order.append(did)
        return record

    def sign(self, did: str, message: bytes) -> str:
        response = proute_auth.respond(
            self._keys[did],
            message,
            cli_path=self.client.cli_path,
            timeout=self.client.timeout,
        )
        return response["sig"]

    def verify(self, did: str, message: bytes, signature_hex: str) -> bool:
        record = self.records.get(did)
        if record is None:
            return False
        return proute_auth.verify_response(
            record["public_key"],
            message,
            signature_hex,
            cli_path=self.client.cli_path,
            timeout=self.client.timeout,
        )

    def mutual_auth(self, platform_did: str, subject_did: str,
                    at: str | None = None) -> dict:
        ts = at or datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        platform_identity = self._keys[platform_did]
        subject_identity = self._keys[subject_did]
        subject = self.records[subject_did]

        subject_challenge = {
            "nonce": proute_auth.issue_challenge()["nonce"],
            "timestamp": ts,
            "audience": platform_did,
        }
        platform_response = proute_auth.respond(
            platform_identity,
            subject_challenge,
            cli_path=self.client.cli_path,
            timeout=self.client.timeout,
        )
        ok_platform = proute_auth.verify_response(
            self.records[platform_did]["public_key"],
            subject_challenge,
            platform_response["sig"],
            cli_path=self.client.cli_path,
            timeout=self.client.timeout,
        )

        platform_challenge = {
            "nonce": proute_auth.issue_challenge()["nonce"],
            "timestamp": ts,
            "audience": subject_did,
        }
        subject_response = proute_auth.respond(
            subject_identity,
            platform_challenge,
            cli_path=self.client.cli_path,
            timeout=self.client.timeout,
        )
        ok_subject = proute_auth.verify_response(
            self.records[subject_did]["public_key"],
            platform_challenge,
            subject_response["sig"],
            cli_path=self.client.cli_path,
            timeout=self.client.timeout,
        )

        session_key = hashlib.sha256(
            _challenge_message(subject_challenge)
            + _challenge_message(platform_challenge)
        ).hexdigest()
        success = ok_platform and ok_subject

        steps = [
            {
                "step": 1,
                "actor": subject["name"],
                "direction": "subject -> platform",
                "action": "issue challenge with DID and nonce",
                "payload": "N_A = {}".format(subject_challenge["nonce"]),
                "ok": True,
            },
            {
                "step": 2,
                "actor": self.records[platform_did]["name"],
                "direction": "platform -> subject",
                "action": "SM2 sign subject challenge and issue platform challenge",
                "payload": "Sig_P = {}...; N_B = {}".format(
                    platform_response["sig"][:32], platform_challenge["nonce"]
                ),
                "ok": True,
            },
            {
                "step": 3,
                "actor": subject["name"],
                "direction": "subject verifies platform",
                "action": "pchain_cli verify-sig over platform response",
                "payload": "SM2.Verify(PK_platform, Sig_P) = {}".format(
                    "pass" if ok_platform else "fail"
                ),
                "ok": ok_platform,
            },
            {
                "step": 4,
                "actor": subject["name"],
                "direction": "subject -> platform",
                "action": "SM2 sign platform challenge",
                "payload": "Sig_S = {}...".format(subject_response["sig"][:32]),
                "ok": True,
            },
            {
                "step": 5,
                "actor": self.records[platform_did]["name"],
                "direction": "platform verifies subject",
                "action": "pchain_cli verify-sig over subject response",
                "payload": "SM2.Verify(PK_subject, Sig_S) = {}".format(
                    "pass" if ok_subject else "fail"
                ),
                "ok": ok_subject,
            },
            {
                "step": 6,
                "actor": "both",
                "direction": "session established",
                "action": "derive session fingerprint from both challenges"
                if success else "reject session",
                "payload": "K fingerprint = {}...".format(session_key[:24]),
                "ok": success,
            },
        ]
        return {
            "ok": success,
            "at": ts,
            "subject": {k: subject[k] for k in ("did", "name", "role", "region")},
            "platform_did": platform_did,
            "session_key_fp": session_key[:24],
            "steps": steps,
        }

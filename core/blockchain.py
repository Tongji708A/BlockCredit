# -*- coding: utf-8 -*-
"""BlockCredit blockchain facade backed by PROute Chain.

The public surface stays compatible with the original in-process ledger:
SpatioTemporalChain.blocks/height/add_block/verify_chain/find_evidence/
verify_evidence and Block.to_dict/header/hash/evidences/timestamp.

Only commitment roots and neutral domain metadata are submitted to PROute
Chain. Full evidence records and Merkle membership proofs remain local.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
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

from proute_chain import Client, Identity, MerkleTree as ProuteMerkleTree  # noqa: E402
from proute_chain import data_commit_batch_meta  # noqa: E402
from proute_chain.errors import ProuteChainError  # noqa: E402

try:  # Avoid a hard import cycle when this module is used standalone.
    from .identity import identity_for_did
except Exception:  # noqa: BLE001
    identity_for_did = None


def canonical(obj) -> bytes:
    """Deterministic JSON bytes used for local evidence content hashes."""
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def evidence_content_hash(evidence: dict) -> str:
    """Hash all evidence fields except content_hash."""
    body = {k: v for k, v in evidence.items() if k != "content_hash"}
    return sha256_hex(canonical(body))


class MerkleTree:
    """Compatibility wrapper over the PROute SDK SM3 Merkle tree."""

    def __init__(self, leaves):
        self.leaves = list(leaves) or [""]
        self._tree = ProuteMerkleTree.build([self._leaf_bytes(v) for v in self.leaves])

    @staticmethod
    def _leaf_bytes(value: Any) -> bytes:
        if isinstance(value, bytes):
            return value
        return str(value).encode("utf-8")

    @property
    def root(self) -> str:
        return self._tree.root

    def proof(self, index: int):
        return self._tree.proof(index)

    @staticmethod
    def verify(leaf: str, proof, root: str) -> bool:
        return ProuteMerkleTree.verify(str(leaf).encode("utf-8"), proof, root)


class Block:
    def __init__(
        self,
        height,
        timestamp,
        spatial_domain,
        evidences,
        prev_hash,
        sealer,
        *,
        node_hash=None,
        tx_hash=None,
        chain_timestamp=None,
        batch_meta="",
    ):
        self.height = int(height)
        self.timestamp = timestamp
        self.spatial_domain = spatial_domain
        self.evidences = evidences
        self.merkle = MerkleTree([e.get("content_hash", "") for e in evidences])
        self.merkle_root = self.merkle.root
        self.prev_hash = prev_hash
        self.sealer = sealer
        self.tx_hash = tx_hash
        self.chain_timestamp = chain_timestamp
        self.batch_meta = batch_meta
        self.hash = node_hash or self.compute_hash()

    def header(self) -> dict:
        return {
            "height": self.height,
            "timestamp": self.timestamp,
            "spatial_domain": self.spatial_domain,
            "merkle_root": self.merkle_root,
            "prev_hash": self.prev_hash,
            "sealer": self.sealer,
            "tx_count": len(self.evidences),
        }

    def compute_hash(self) -> str:
        return sha256_hex(canonical(self.header()))

    def to_dict(self, with_evidences=False) -> dict:
        d = dict(self.header())
        d["hash"] = self.hash
        if self.tx_hash:
            d["tx_hash"] = self.tx_hash
        if self.chain_timestamp is not None:
            d["chain_timestamp"] = self.chain_timestamp
        if with_evidences:
            d["evidences"] = self.evidences
        return d


class SpatioTemporalChain:
    def __init__(self, sealer_did: str):
        self.sealer_did = sealer_did
        self.client = _client()
        self.identity = _resolve_identity(sealer_did, self.client)
        self.blocks: list[Block] = []
        self._ev_index: dict[str, tuple[int, int]] = {}

        genesis_domain = {"region": "genesis", "simplex_addr": "sx1:0"}
        genesis_ev = [{
            "evidence_id": "EV-GENESIS",
            "type": "genesis",
            "type_name": "genesis",
            "subject_id": "-",
            "subject_name": "BlockCredit",
            "content": "BlockCredit local genesis evidence",
            "occurred_at": "2025-03-03T09:00:00",
            "region": "genesis",
            "submitter_did": sealer_did,
        }]
        genesis_ev[0]["content_hash"] = evidence_content_hash(genesis_ev[0])
        self._mirror_existing_node_blocks(genesis_domain, genesis_ev)

    @property
    def height(self) -> int:
        return self.blocks[-1].height

    def add_block(self, evidences, spatial_domain, timestamp) -> Block:
        for e in evidences:
            e.setdefault("content_hash", evidence_content_hash(e))

        tree = MerkleTree([e["content_hash"] for e in evidences])
        batch_meta = _batch_meta(spatial_domain, timestamp, len(evidences))
        result = self.client.data_commit(
            self.identity,
            source="local-batch",
            merkle_root=tree.root,
            batch_meta=batch_meta,
        )
        node_block = self.client.get_block(result["block_height"])
        block = Block(
            node_block["height"],
            timestamp,
            spatial_domain,
            evidences,
            node_block["prev_hash"],
            self.sealer_did,
            node_hash=node_block["hash"],
            tx_hash=result["tx_hash"],
            chain_timestamp=node_block.get("timestamp"),
            batch_meta=batch_meta,
        )
        self.blocks.append(block)
        block_index = len(self.blocks) - 1
        for i, e in enumerate(evidences):
            self._ev_index[e["evidence_id"]] = (block_index, i)
        return block

    def find_evidence(self, evidence_id: str):
        loc = self._ev_index.get(evidence_id)
        if loc is None:
            return None
        block = self.blocks[loc[0]]
        return block, loc[1], block.evidences[loc[1]]

    def verify_evidence(self, evidence_id: str) -> dict:
        found = self.find_evidence(evidence_id)
        if found is None:
            return {"ok": False, "reason": "evidence not found", "evidence_id": evidence_id}

        block, idx, ev = found
        recomputed = evidence_content_hash(ev)
        hash_ok = recomputed == ev["content_hash"]
        proof = block.merkle.proof(idx)
        merkle_ok = MerkleTree.verify(ev["content_hash"], proof, block.merkle_root)
        node = self._verify_commitment(block)
        node_ok = node.get("ok", False)
        link_ok = self._link_ok(block)

        return {
            "ok": hash_ok and merkle_ok and node_ok and link_ok,
            "evidence": ev,
            "block": block.to_dict(),
            "checks": [
                {"item": "evidence content hash", "ok": hash_ok,
                 "detail": "SHA-256 recomputed {}".format(recomputed[:16])},
                {"item": "local Merkle membership", "ok": merkle_ok,
                 "detail": "proof depth {}, root {}".format(len(proof), block.merkle_root[:16])},
                {"item": "PROute /verify commitment", "ok": node_ok,
                 "detail": node.get("detail", "")},
                {"item": "PROute block link", "ok": link_ok,
                 "detail": "prev_hash matches previous mirrored block"},
            ],
            "merkle_proof": [
                {"sibling": item["hash"], "side": item["side"]} for item in proof
            ],
        }

    def verify_chain(self) -> dict:
        problems = []
        evidence_count = 0
        for index, block in enumerate(self.blocks):
            evidence_count += len(block.evidences)
            local_root = MerkleTree([e["content_hash"] for e in block.evidences]).root
            if local_root != block.merkle_root:
                problems.append("#{} local Merkle root mismatch".format(block.height))
            for ev in block.evidences:
                if evidence_content_hash(ev) != ev.get("content_hash"):
                    problems.append("{} content hash mismatch".format(ev.get("evidence_id")))
            if index > 0 and block.prev_hash != self.blocks[index - 1].hash:
                problems.append("#{} node prev_hash mismatch".format(block.height))
            if block.tx_hash:
                node = self._verify_commitment(block)
                if not node.get("ok", False):
                    problems.append("#{} PROute /verify failed: {}".format(
                        block.height, node.get("detail", "")
                    ))
        return {
            "ok": not problems,
            "blocks_checked": len(self.blocks),
            "evidences_checked": evidence_count,
            "problems": problems,
        }

    def _mirror_existing_node_blocks(self, genesis_domain, genesis_ev) -> None:
        try:
            status = self.client.status()
            latest = int(status["height"])
            node_genesis = self.client.get_block(0)
        except ProuteChainError as exc:
            raise RuntimeError(
                "PROute Chain node is not reachable. Start it with scripts/start_chain.sh "
                "or set PROUTE_RPC_URL/PROUTE_CLI_PATH."
            ) from exc

        genesis = Block(
            0,
            "2025-03-03T09:00:00",
            genesis_domain,
            genesis_ev,
            node_genesis["prev_hash"],
            self.sealer_did,
            node_hash=node_genesis["hash"],
            chain_timestamp=node_genesis.get("timestamp"),
        )
        self.blocks.append(genesis)
        self._ev_index["EV-GENESIS"] = (0, 0)

        for height in range(1, latest + 1):
            node_block = self.client.get_block(height)
            placeholder = Block(
                node_block["height"],
                _iso_from_ms(node_block.get("timestamp")),
                {"region": "existing-node", "simplex_addr": "sx1:0"},
                [],
                node_block["prev_hash"],
                self.sealer_did,
                node_hash=node_block["hash"],
                chain_timestamp=node_block.get("timestamp"),
            )
            self.blocks.append(placeholder)

    def _verify_commitment(self, block: Block) -> dict:
        try:
            result = self.client.verify(block.merkle_root)
        except ProuteChainError as exc:
            return {"ok": False, "detail": str(exc)}
        ok = bool(result.get("exists"))
        if ok and result.get("height") not in (None, block.height):
            ok = False
        if ok and result.get("block_hash") not in (None, block.hash):
            ok = False
        detail = "exists={}, height={}, block_hash={}".format(
            result.get("exists"), result.get("height"), str(result.get("block_hash", ""))[:16]
        )
        return {"ok": ok, "detail": detail, "raw": result}

    def _link_ok(self, block: Block) -> bool:
        try:
            index = self.blocks.index(block)
        except ValueError:
            return False
        return index == 0 or block.prev_hash == self.blocks[index - 1].hash


def _client() -> Client:
    return Client(
        os.environ.get("PROUTE_RPC_URL", DEFAULT_RPC),
        cli_path=os.environ.get("PROUTE_CLI_PATH", DEFAULT_CLI),
    )


def _resolve_identity(sealer_did: str, client: Client) -> Identity:
    if identity_for_did is not None:
        identity = identity_for_did(sealer_did)
        if identity is not None:
            return identity
    return client.generate_identity()


def _batch_meta(spatial_domain: dict, timestamp: str, evidence_count: int) -> str:
    normalized = _normalize_spatial_domain(spatial_domain)
    meta = data_commit_batch_meta(
        normalized["region"],
        normalized["simplex_addr"],
        timestamp=_timestamp_ms(timestamp),
        extra={
            "original_spatial_domain": spatial_domain,
            "evidence_count": evidence_count,
        },
    )
    # Keep the CLI stdout and the HTTP payload byte-stable on Windows consoles.
    return json.dumps(json.loads(meta), ensure_ascii=True, sort_keys=True, separators=(",", ":"))


def _normalize_spatial_domain(spatial_domain: dict) -> dict:
    region = str(spatial_domain.get("region", "unknown"))
    raw_addr = str(spatial_domain.get("simplex_addr", "sx1:0"))
    if re.match(r"^sx[1-9][0-9]*:[0-9]+(?:\.[0-9]+)*$", raw_addr):
        return {"region": region, "simplex_addr": raw_addr}

    digits = [int(x) for x in re.findall(r"\d+", raw_addr)]
    if len(digits) >= 2 and 1 <= digits[0] <= 9:
        dimensions = digits[0]
        path = digits[1:]
    else:
        dimensions = 2
        path = digits or [0]
    path = [max(0, min(dimensions, p)) for p in path]
    return {"region": region, "simplex_addr": "sx{}:{}".format(
        dimensions, ".".join(str(p) for p in path)
    )}


def _timestamp_ms(timestamp: str) -> int:
    try:
        dt = datetime.fromisoformat(timestamp)
    except ValueError:
        return int(datetime.now(tz=timezone.utc).timestamp() * 1000)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


def _iso_from_ms(value) -> str:
    if value is None:
        return datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
    return datetime.fromtimestamp(int(value) / 1000.0).strftime("%Y-%m-%dT%H:%M:%S")

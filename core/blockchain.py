# -*- coding: utf-8 -*-
"""
时空区块链账本（Spatio-Temporal Blockchain Ledger）

在传统哈希链之上叠加空间维度：每个区块除时间戳外，携带空间域标签
（行政/网络区域 + N-Simplex 分形递归地址），对应任务书研究内容一、三中
"具备微观到宏观空间尺度与时间特性耦合的区块链数据结构"。

- 区块体：存证记录列表，以 Merkle 树聚合，支持存在性证明；
- 区块头：高度、时间戳、空间域、Merkle 根、前块哈希、封块节点 DID；
- 联盟链封块模式（授权节点封块），不引入工作量证明。
"""
import hashlib
import json


def canonical(obj) -> bytes:
    """确定性序列化：键排序、无空白，保证哈希可复现。"""
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def evidence_content_hash(evidence: dict) -> str:
    """存证内容哈希：对除 content_hash 外的全部字段求 SHA-256。"""
    body = {k: v for k, v in evidence.items() if k != "content_hash"}
    return sha256_hex(canonical(body))


class MerkleTree:
    """存证 Merkle 树：叶子为存证内容哈希，支持成员存在性证明。"""

    def __init__(self, leaves):
        self.leaves = list(leaves) or [sha256_hex(b"EMPTY")]
        self.levels = [self.leaves]
        cur = self.leaves
        while len(cur) > 1:
            nxt = []
            for i in range(0, len(cur), 2):
                left = cur[i]
                right = cur[i + 1] if i + 1 < len(cur) else cur[i]
                nxt.append(sha256_hex((left + right).encode("ascii")))
            self.levels.append(nxt)
            cur = nxt

    @property
    def root(self) -> str:
        return self.levels[-1][0]

    def proof(self, index: int):
        """返回自叶到根的兄弟哈希路径 [(sibling_hex, 'L'|'R'), ...]。"""
        path = []
        for level in self.levels[:-1]:
            sibling = index ^ 1
            if sibling >= len(level):
                sibling = index
            side = "R" if sibling > index or sibling == index else "L"
            path.append((level[sibling], side))
            index //= 2
        return path

    @staticmethod
    def verify(leaf: str, proof, root: str) -> bool:
        cur = leaf
        for sibling, side in proof:
            pair = (cur + sibling) if side == "R" else (sibling + cur)
            cur = sha256_hex(pair.encode("ascii"))
        return cur == root


class Block:
    def __init__(self, height, timestamp, spatial_domain, evidences,
                 prev_hash, sealer):
        self.height = height
        self.timestamp = timestamp            # ISO 8601 字符串
        self.spatial_domain = spatial_domain  # {"region":…, "simplex_addr":…}
        self.evidences = evidences            # 存证记录列表
        self.merkle = MerkleTree([e["content_hash"] for e in evidences])
        self.merkle_root = self.merkle.root
        self.prev_hash = prev_hash
        self.sealer = sealer                  # 封块节点 DID
        self.hash = self.compute_hash()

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
        if with_evidences:
            d["evidences"] = self.evidences
        return d


class SpatioTemporalChain:
    def __init__(self, sealer_did: str):
        self.sealer_did = sealer_did
        genesis_domain = {"region": "创世域", "simplex_addr": "Δ0"}
        genesis_ev = [{
            "evidence_id": "EV-GENESIS",
            "type": "genesis", "type_name": "创世区块",
            "subject_id": "-", "subject_name": "信用管理基础设施平台",
            "content": "时空区块链存证与信用管理基础设施 创世区块",
            "occurred_at": "2025-03-03T09:00:00", "region": "创世域",
            "submitter_did": sealer_did,
        }]
        genesis_ev[0]["content_hash"] = evidence_content_hash(genesis_ev[0])
        self.blocks = [Block(0, "2025-03-03T09:00:00", genesis_domain,
                             genesis_ev, "0" * 64, sealer_did)]
        self._ev_index = {"EV-GENESIS": (0, 0)}

    @property
    def height(self) -> int:
        return self.blocks[-1].height

    def add_block(self, evidences, spatial_domain, timestamp) -> Block:
        for e in evidences:
            e.setdefault("content_hash", evidence_content_hash(e))
        block = Block(self.height + 1, timestamp, spatial_domain,
                      evidences, self.blocks[-1].hash, self.sealer_did)
        self.blocks.append(block)
        for i, e in enumerate(evidences):
            self._ev_index[e["evidence_id"]] = (block.height, i)
        return block

    def find_evidence(self, evidence_id: str):
        loc = self._ev_index.get(evidence_id)
        if loc is None:
            return None
        block = self.blocks[loc[0]]
        return block, loc[1], block.evidences[loc[1]]

    def verify_evidence(self, evidence_id: str) -> dict:
        """存证验真：重算内容哈希 → Merkle 存在性证明 → 区块头哈希复核。"""
        found = self.find_evidence(evidence_id)
        if found is None:
            return {"ok": False, "reason": "存证不存在", "evidence_id": evidence_id}
        block, idx, ev = found
        recomputed = evidence_content_hash(ev)
        hash_ok = recomputed == ev["content_hash"]
        proof = block.merkle.proof(idx)
        merkle_ok = MerkleTree.verify(ev["content_hash"], proof,
                                      block.merkle_root)
        header_ok = block.compute_hash() == block.hash
        link_ok = (block.height == 0 or
                   block.prev_hash == self.blocks[block.height - 1].hash)
        return {
            "ok": hash_ok and merkle_ok and header_ok and link_ok,
            "evidence": ev,
            "block": block.to_dict(),
            "checks": [
                {"item": "存证内容哈希复核", "ok": hash_ok,
                 "detail": f"SHA-256 重算 {recomputed[:16]}…"},
                {"item": "Merkle 存在性证明", "ok": merkle_ok,
                 "detail": f"路径深度 {len(proof)}，根 {block.merkle_root[:16]}…"},
                {"item": "区块头哈希复核", "ok": header_ok,
                 "detail": f"区块 #{block.height} 头哈希 {block.hash[:16]}…"},
                {"item": "链上前向链接", "ok": link_ok,
                 "detail": f"prev_hash 与 #{max(block.height - 1, 0)} 一致"},
            ],
            "merkle_proof": [{"sibling": s, "side": d} for s, d in proof],
        }

    def verify_chain(self) -> dict:
        """全链完整性校验：逐块复算头哈希、Merkle 根与前向链接。"""
        problems = []
        for i, b in enumerate(self.blocks):
            if b.compute_hash() != b.hash:
                problems.append(f"#{b.height} 头哈希不一致")
            if MerkleTree([e["content_hash"] for e in b.evidences]).root \
                    != b.merkle_root:
                problems.append(f"#{b.height} Merkle 根不一致")
            if i > 0 and b.prev_hash != self.blocks[i - 1].hash:
                problems.append(f"#{b.height} 前向链接断裂")
        return {
            "ok": not problems,
            "blocks_checked": len(self.blocks),
            "evidences_checked": sum(len(b.evidences) for b in self.blocks),
            "problems": problems,
        }

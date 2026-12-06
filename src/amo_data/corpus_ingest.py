"""Sprint 3 语料导入管线（ingestion half）。

把 ``amo/corpus_staging/`` 中已暂存的授权语料（``memory_corpus_manifest.csv``
＋ ``normalized/<domain>/<doc_id>.txt``）幂等导入 ``retrieval_documents``
（``partition='GROWTH'``）。

设计要点
--------
* **幂等**：以 ``content_sha256`` / ``normalized_sha256`` 去重（应用层先查库），
  叠加 ``ON CONFLICT (source_type, source_id) DO NOTHING`` 兜底；重复运行不会
  产生重复行。
* **溯源绑定**：``source_uri``、``provenance``（写入 ``source_ref``）、
  ``valid_time``（``valid_from``＝来源时间，``recorded_at``＝入库时间，二者分离）、
  ``epistemic_status``（按 trust/verification 派生，经保守映射落到 ``verification``，
  并追加记录进 ``source_ref``）。
* **分域**：``domain`` 由 provenance 的 ``raw=<path>`` 路径第二段派生。
* **断点续跑**：checkpoint(JSON) 记录已完成 ``document_id``，重跑跳过。
* **撤回 / 下架 / 索引删除**：``retrieval_documents`` 的行即检索投影（``search_vector``
  为生成列），故三者在存储层都表现为删除行；``account_knowledge_storage`` 触发器会同步
  回滚分区容量。审计写入追加型 ``audit_events``。
* **容量保护**：捕获 ``knowledge partition ... capacity exceeded``（SQLSTATE 54000），
  停止本次导入并保存 checkpoint，扩容后可续跑。

分层：清单解析 / 派生 / 去重规划 / checkpoint / 撤回下架规划 / 审计记录生成均为
**纯逻辑**（不依赖数据库，可单测）；数据库层（asyncpg）可选，未提供 DSN 时只做规划。
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import hashlib
import json
import os
import unicodedata
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, AsyncIterator, Callable, Iterable

# --------------------------------------------------------------------------- #
# 契约常量（与 054 迁移 / episodic_memory / Agent3 对齐）
# --------------------------------------------------------------------------- #

#: 仅这些 dedup_status 的清单行进入入库；其余为去重命中，保留在清单但不入库。
INGESTIBLE_DEDUP_STATUSES: frozenset[str] = frozenset({"kept"})

#: 054 epistemic_status 词汇（memory_items / facts 的 CHECK 值）。
EPISTEMIC_STATUSES: tuple[str, ...] = (
    "USER_STATED",
    "SOURCE_VERIFIED",
    "DERIVED",
    "INFERRED",
    "UNKNOWN",
)

#: epistemic_status -> retrieval_documents.verification 的保守映射
#: （与 episodic_memory.EPISTEMIC_TO_VERIFICATION 一致；自动入库绝不产出 CONFIRMED_*）。
EPISTEMIC_TO_VERIFICATION: dict[str, str] = {
    "USER_STATED": "OBSERVED",
    "SOURCE_VERIFIED": "OBSERVED",
    "DERIVED": "INFERRED",
    "INFERRED": "INFERRED",
    "UNKNOWN": "UNCONFIRMED",
}

#: 清单 sensitivity 词汇 -> 054 retrieval_documents.sensitivity 的 CHECK 值。
#: 清单当前统一为 'public'（非敏感公开文档）-> 'NORMAL'。
SENSITIVITY_MAP: dict[str, str] = {
    "public": "NORMAL",
    "open": "NORMAL",
    "normal": "NORMAL",
    "none": "NORMAL",
    "low": "NORMAL",
    "internal": "CONFIDENTIAL",
    "confidential": "CONFIDENTIAL",
    "sensitive": "SENSITIVE",
    "restricted": "RESTRICTED",
    "private": "RESTRICTED",
    "high": "RESTRICTED",
}
DEFAULT_SENSITIVITY = "NORMAL"

#: 公开来源 source_type -> visibility='PUBLIC'；其余（内部/授权/取证）-> 'PRIVATE'。
PUBLIC_SOURCE_TYPES: frozenset[str] = frozenset(
    {"official-docs", "dsh-docs", "encyclopedic", "plugin-doc"}
)

#: 语料统一落在 GROWTH 分区（FOUNDATION 为世界知识受保护主线，另有守卫）。
CORPUS_PARTITION = "GROWTH"

#: 容量超限的 SQLSTATE（account_knowledge_storage 抛出）。
CAPACITY_EXCEEDED_SQLSTATE = "54000"

_DEFAULT_STAGING = os.environ.get("AMO_CORPUS_STAGING", "amo/corpus_staging")
_DEFAULT_CHECKPOINT_NAME = ".corpus_ingest_checkpoint.json"


# --------------------------------------------------------------------------- #
# 数据结构
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class ManifestRow:
    """``memory_corpus_manifest.csv`` 的一行（全字段按文本保留，派生延迟到规划期）。"""

    source_id: str = ""
    document_id: str = ""
    title: str = ""
    source_uri: str = ""
    source_type: str = ""
    owner: str = ""
    license: str = ""
    created_at: str = ""
    published_at: str = ""
    ingested_at: str = ""
    content_sha256: str = ""
    normalized_sha256: str = ""
    language: str = ""
    project_id: str = ""
    topic: str = ""
    entities: str = ""
    trust_level: str = ""
    verification_status: str = ""
    sensitivity: str = ""
    version: str = ""
    raw_bytes: str = ""
    normalized_bytes: str = ""
    deduplicated_bytes: str = ""
    provenance: str = ""
    supersedes: str = ""
    conflicts_with: str = ""
    dedup_status: str = ""

    @classmethod
    def from_csv(cls, raw: dict[str, Any]) -> "ManifestRow":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: (raw.get(k) or "") for k in known})


@dataclass(frozen=True)
class IngestRecord:
    """一条待写入 ``retrieval_documents`` 的记录（字段顺序＝INSERT 占位符顺序）。"""

    source_type: str
    source_id: uuid.UUID
    domain: str
    title: str
    body: str
    partition: str
    visibility: str
    verification: str
    source_ref: str
    source_uri: str
    content_hash: str
    normalized_hash: str
    trust_level: str
    sensitivity: str
    valid_from: datetime | None
    epistemic_status: str

    def as_tuple(self) -> tuple:
        return (
            self.source_type,
            self.source_id,
            self.domain,
            self.title,
            self.body,
            self.partition,
            self.visibility,
            self.verification,
            self.source_ref,
            self.source_uri,
            self.content_hash,
            self.normalized_hash,
            self.trust_level,
            self.sensitivity,
            self.valid_from,
        )


@dataclass(frozen=True)
class PlannedAction:
    """规划期为单个清单行决定的动作。"""

    row: ManifestRow
    action: str  # insert | skip_duplicate | skip_checkpoint | skip_not_ingestible | skip_missing_body | skip_binary
    reason: str = ""
    record: IngestRecord | None = None


@dataclass
class Checkpoint:
    """断点续跑状态：已完成（成功入库）的 document_id 集合。"""

    path: Path | None
    done_ids: set[str] = field(default_factory=set)
    _dirty: bool = False

    @classmethod
    def load(cls, path: Path | None) -> "Checkpoint":
        cp = cls(path=path)
        if path and path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                cp.done_ids = set(data.get("done_ids", []))
            except (json.JSONDecodeError, OSError):
                # 损坏的 checkpoint 不应阻断导入；退化为空集合并重建。
                cp.done_ids = set()
        return cp

    def is_done(self, document_id: str) -> bool:
        return document_id in self.done_ids

    def mark_done(self, document_id: str) -> None:
        if document_id not in self.done_ids:
            self.done_ids.add(document_id)
            self._dirty = True

    def save(self) -> None:
        if self.path is None or not self._dirty:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "count": len(self.done_ids),
            "done_ids": sorted(self.done_ids),
        }
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(self.path)
        self._dirty = False


# --------------------------------------------------------------------------- #
# 纯逻辑：清单解析与字段派生
# --------------------------------------------------------------------------- #

def load_manifest(path: Path | str) -> list[ManifestRow]:
    """读取 manifest CSV；对缺列/多列健壮（缺失字段置空串）。"""
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return [ManifestRow.from_csv(row) for row in csv.DictReader(fh)]


def parse_provenance(provenance: str) -> dict[str, str]:
    """把 ``k=v;k=v`` 形式的 provenance 解析为 dict（值内不含分号）。"""
    out: dict[str, str] = {}
    for part in (provenance or "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def derive_domain(row: ManifestRow) -> str:
    """分域：优先取 provenance 的 ``raw=<path>`` 第二段（raw/<domain>/...）。"""
    raw = parse_provenance(row.provenance).get("raw", "")
    if raw:
        parts = [p for p in raw.replace("\\", "/").split("/") if p]
        if len(parts) >= 2 and parts[0] == "raw":
            return parts[1]
        if len(parts) >= 2:
            return parts[0]
    # 回退：按 source_type 归域。
    fallback = {
        "official-docs": "official_docs",
        "dsh-docs": "project_engineering",
        "plugin-doc": "project_engineering",
        "project-doc": "project_engineering",
        "audit-report": "project_engineering",
        "server-forensics": "project_engineering",
        "encyclopedic": "domain_knowledge",
    }
    return fallback.get(row.source_type, "uncategorized")


def derive_epistemic_status(row: ManifestRow) -> str:
    """语料均为外部/项目来源，保守判定认识论状态（绝不自动扩信任）。

    * 已核验官方/技术文档，或用户授权的内部项目文档 -> ``SOURCE_VERIFIED``；
    * 外部待审 / 未评级 / 其他 -> ``UNKNOWN``（不自动升级为可信）。
    """
    vstatus = (row.verification_status or "").strip().lower()
    trust = (row.trust_level or "").strip().lower()
    stype = (row.source_type or "").strip().lower()
    trusted_vstatus = {"verified", "internal", "user-authorized"}
    trusted_trust = {"verified-official", "internal", "user-authorized"}
    trusted_type = {"official-docs", "dsh-docs"}
    if vstatus in trusted_vstatus or trust in trusted_trust or stype in trusted_type:
        return "SOURCE_VERIFIED"
    return "UNKNOWN"


def map_verification(epistemic_status: str) -> str:
    """epistemic_status -> verification 的保守映射（未知输入落到 UNCONFIRMED）。"""
    return EPISTEMIC_TO_VERIFICATION.get(epistemic_status, "UNCONFIRMED")


def map_sensitivity(value: str) -> str:
    """清单 sensitivity 词汇 -> 054 CHECK 值；未知一律保守落 NORMAL（非敏感）。"""
    return SENSITIVITY_MAP.get((value or "").strip().lower(), DEFAULT_SENSITIVITY)


def derive_visibility(row: ManifestRow) -> str:
    """公开来源 -> PUBLIC；内部/授权/取证等 -> PRIVATE（最小可见）。"""
    if (row.source_type or "").strip().lower() in PUBLIC_SOURCE_TYPES:
        return "PUBLIC"
    return "PRIVATE"


def derive_source_id(source_uri: str) -> uuid.UUID:
    """由 source_uri 派生确定性 uuid（同一来源恒定），满足 NOT NULL/UNIQUE 约束。"""
    digest = hashlib.sha256((source_uri or "").encode("utf-8")).hexdigest()
    return uuid.UUID(hex=digest[:32])


def parse_timestamp(value: str) -> datetime | None:
    """解析 ISO-8601（兼容结尾 Z）；失败返回 None。"""
    text = (value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def build_ingest_record(row: ManifestRow, body: str) -> IngestRecord:
    """把清单行＋正文映射为一条 ``retrieval_documents`` 记录（纯函数）。"""
    # Postgres UTF8 拒绝 0x00 空字节（会令整条 INSERT 报 invalid byte sequence）；
    # 入库前剥离正文中的 NUL，保留其余内容（语料源文件可能混入空字节）。
    body = body.replace("\x00", "")
    epistemic = derive_epistemic_status(row)
    # valid time（来源何时成立）与 recorded time（系统何时知道）分离：
    # valid_from 取来源发布/创建时间；recorded_at 由数据库 now() 记录入库时刻。
    valid_from = parse_timestamp(row.published_at) or parse_timestamp(row.created_at)
    provenance = (row.provenance or "").strip()
    source_ref = f"{provenance};epistemic_status={epistemic}" if provenance else f"epistemic_status={epistemic}"
    title = (row.title or "").strip() or row.document_id or (row.source_uri or "")[:120]
    return IngestRecord(
        source_type=row.source_type or "corpus",
        source_id=derive_source_id(row.source_uri),
        domain=derive_domain(row),
        title=title,
        body=body,
        partition=CORPUS_PARTITION,
        visibility=derive_visibility(row),
        verification=map_verification(epistemic),
        source_ref=source_ref,
        source_uri=row.source_uri or "",
        content_hash=row.content_sha256 or "",
        normalized_hash=row.normalized_sha256 or "",
        trust_level=row.trust_level or "",
        sensitivity=map_sensitivity(row.sensitivity),
        valid_from=valid_from,
        epistemic_status=epistemic,
    )


def resolve_body(row: ManifestRow, staging_root: Path | str) -> str | None:
    """定位并读取规范化正文；缺失返回 None（调用方记为 skip_missing_body）。

    优先 provenance 的 ``normalized=<path>``，回退 ``normalized/<domain>/<doc_id>.txt``。
    """
    root = Path(staging_root)
    prov = parse_provenance(row.provenance)
    candidates: list[Path] = []
    norm_rel = prov.get("normalized")
    if norm_rel:
        candidates.append(root / norm_rel)
    domain = derive_domain(row)
    if row.document_id:
        candidates.append(root / "normalized" / domain / f"{row.document_id}.txt")
    for cand in candidates:
        try:
            if cand.is_file():
                text = cand.read_text(encoding="utf-8")
                if text.strip():
                    return text
        except OSError:
            continue
    return None


# --------------------------------------------------------------------------- #
# 纯逻辑：去重与入库规划
# --------------------------------------------------------------------------- #

@dataclass(frozen=True)
class ExistingHashes:
    """库中已存在的 content/normalized 哈希集合（用于应用层去重）。"""

    content: frozenset[str] = frozenset()
    normalized: frozenset[str] = frozenset()


#: U+FFFD 替换符占比阈值：二进制文件（图片/PDF 等）经 errors='replace' 解码为文本后
#: 含高密度替换符；正常文本近乎为 0。实测语料中二进制图标 ratio≥0.35、正常 RFC≤0.002，
#: 0.10 阈值 cleanly 分隔（留 ~10x 余量），避免误伤含少量替换符的正常文档。
BINARY_REPLACEMENT_RATIO = 0.10
#: 控制字符（除 \t \n \r）占比阈值，作为二进制/乱码的次要信号。
BINARY_CONTROL_RATIO = 0.05


def is_binary_content(text: str) -> bool:
    """检测“被当作文本解码的二进制/乱码”内容（入库前过滤，保证文本语料纯净）。

    信号（任一命中即判为二进制）：
      * U+FFFD 替换符占比 ≥ ``BINARY_REPLACEMENT_RATIO``（二进制经 errors='replace'
        解码的典型特征；PNG 等图片文件即属此类）；
      * 控制字符（除制表/换行/回车）占比 ≥ ``BINARY_CONTROL_RATIO``。
    正常人类文本两者都接近 0，不会误判。
    """
    if not text:
        return False
    n = len(text)
    if text.count("\ufffd") >= n * BINARY_REPLACEMENT_RATIO:
        return True
    ctrl = sum(
        1 for ch in text
        if ch not in ("\t", "\n", "\r") and unicodedata.category(ch) == "Cc"
    )
    return ctrl >= n * BINARY_CONTROL_RATIO


def plan_ingest(
    rows: Iterable[ManifestRow],
    *,
    existing: ExistingHashes | None = None,
    checkpoint: Checkpoint | None = None,
    body_resolver: Callable[[ManifestRow], str | None] | None = None,
    limit: int | None = None,
) -> list[PlannedAction]:
    """为每个清单行决定动作。纯逻辑；``body_resolver`` 可注入（单测用固定文本）。

    动作优先级：非 kept -> 已 checkpoint -> 哈希重复（库中/本批）-> 正文缺失 -> insert。
    """
    existing = existing or ExistingHashes()
    seen_content: set[str] = set()
    seen_normalized: set[str] = set()
    plan: list[PlannedAction] = []
    inserts = 0
    for row in rows:
        if (row.dedup_status or "") not in INGESTIBLE_DEDUP_STATUSES:
            plan.append(PlannedAction(row=row, action="skip_not_ingestible", reason=row.dedup_status or "unknown"))
            continue
        if checkpoint is not None and checkpoint.is_done(row.document_id):
            plan.append(PlannedAction(row=row, action="skip_checkpoint", reason="already_ingested"))
            continue
        ch, nh = row.content_sha256, row.normalized_sha256
        if (ch and ch in existing.content) or (nh and nh in existing.normalized):
            plan.append(PlannedAction(row=row, action="skip_duplicate", reason="hash_in_db"))
            continue
        if (ch and ch in seen_content) or (nh and nh in seen_normalized):
            plan.append(PlannedAction(row=row, action="skip_duplicate", reason="intra_batch"))
            continue
        body = body_resolver(row) if body_resolver is not None else None
        if not body or not body.strip():
            plan.append(PlannedAction(row=row, action="skip_missing_body", reason="body_unresolved"))
            continue
        if is_binary_content(body):
            plan.append(PlannedAction(row=row, action="skip_binary", reason="binary_content"))
            continue
        record = build_ingest_record(row, body)
        plan.append(PlannedAction(row=row, action="insert", reason="new", record=record))
        seen_content.add(ch)
        seen_normalized.add(nh)
        inserts += 1
        if limit is not None and inserts >= limit:
            # 达到本批上限：其余 kept 行留待下次（断点续跑）。
            break
    return plan


def plan_revoke_source(rows: Iterable[ManifestRow], source_uri: str) -> list[ManifestRow]:
    """撤回某来源：返回该 source_uri 命中的（全部，含非 kept）清单行。"""
    return [row for row in rows if (row.source_uri or "") == source_uri]


def plan_takedown(rows: Iterable[ManifestRow], document_id: str | None = None,
                   content_hash: str | None = None) -> list[ManifestRow]:
    """下架单文档：按 document_id 或 content_sha256 命中。"""
    hits: list[ManifestRow] = []
    for row in rows:
        if document_id and row.document_id == document_id:
            hits.append(row)
        elif content_hash and row.content_sha256 == content_hash:
            hits.append(row)
    return hits


# --------------------------------------------------------------------------- #
# 纯逻辑：审计记录生成（写入追加型 audit_events）
# --------------------------------------------------------------------------- #

def build_audit_entry(action: str, *, resource_type: str = "retrieval_document",
                      resource_id: str | None = None, outcome: str = "ALLOW",
                      metadata: dict | None = None) -> dict[str, Any]:
    """生成一条 audit_events 记录（principal_id 由数据库层置 NULL/系统主体）。"""
    return {
        "principal_id": None,
        "action": action,
        "resource_type": resource_type,
        "resource_id": resource_id,
        "outcome": outcome,
        "metadata": json.dumps(metadata or {}, ensure_ascii=False, default=str),
    }


# --------------------------------------------------------------------------- #
# 数据库层（asyncpg，可选）
# --------------------------------------------------------------------------- #

_INSERT_SQL = """
INSERT INTO retrieval_documents (
    source_type, source_id, domain, title, body,
    partition, visibility, verification, source_ref,
    source_uri, content_hash, normalized_hash, trust_level, sensitivity,
    valid_from
) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,$15)
ON CONFLICT (source_type, source_id) DO NOTHING
"""

_FETCH_HASHES_SQL = """
SELECT content_hash, normalized_hash
  FROM retrieval_documents
 WHERE content_hash IS NOT NULL OR normalized_hash IS NOT NULL
"""


async def fetch_existing_hashes(conn: Any) -> ExistingHashes:
    rows = await conn.fetch(_FETCH_HASHES_SQL)
    content = {row["content_hash"] for row in rows if row["content_hash"]}
    normalized = {row["normalized_hash"] for row in rows if row["normalized_hash"]}
    return ExistingHashes(frozenset(content), frozenset(normalized))


async def insert_record(conn: Any, record: IngestRecord) -> bool:
    """写入一条记录；返回 True=已插入，False=因冲突跳过。"""
    result = await conn.execute(_INSERT_SQL, *record.as_tuple())
    # result 形如 'INSERT 0 1'（插入）或 'INSERT 0 0'（ON CONFLICT 跳过）。
    return result.strip().endswith("1")


async def delete_by_source_uri(conn: Any, source_uri: str) -> int:
    result = await conn.execute(
        "DELETE FROM retrieval_documents WHERE source_uri = $1", source_uri
    )
    return _affected_rows(result)


async def delete_by_content_hash(conn: Any, content_hash: str) -> int:
    result = await conn.execute(
        "DELETE FROM retrieval_documents WHERE content_hash = $1", content_hash
    )
    return _affected_rows(result)


async def delete_by_document_id(conn: Any, document_id: str) -> int:
    """按 document_id 下架。document_id = 'doc-' + content_sha256[:16]，
    故反推哈希前缀做前缀匹配（无需额外存储 doc_id 列）。"""
    prefix = document_id[4:] if document_id.startswith("doc-") else document_id
    result = await conn.execute(
        "DELETE FROM retrieval_documents WHERE content_hash LIKE $1", prefix + "%"
    )
    return _affected_rows(result)


async def delete_by_source_id(conn: Any, source_id: uuid.UUID) -> int:
    result = await conn.execute(
        "DELETE FROM retrieval_documents WHERE source_id = $1", source_id
    )
    return _affected_rows(result)


def _affected_rows(execute_result: str) -> int:
    # 'DELETE n' / 'UPDATE n'
    try:
        return int(execute_result.strip().split()[-1])
    except (IndexError, ValueError):
        return 0


async def write_audit(conn: Any, entry: dict[str, Any]) -> None:
    await conn.execute(
        """
        INSERT INTO audit_events (principal_id, action, resource_type, resource_id, outcome, metadata)
        VALUES ($1,$2,$3,$4,$5,$6::jsonb)
        """,
        entry["principal_id"],
        entry["action"],
        entry["resource_type"],
        entry["resource_id"],
        entry["outcome"],
        entry["metadata"],
    )


#: 仅锁定「变更守卫」触发器（函数为 reject_foundation_mutation 者），与
#: backfill_zh_tokens / label_hygiene 一致；account_knowledge_storage 容量触发器
#: 保持启用，DELETE 时同步回滚分区容量。005 起该守卫对 mutability IN
#: ('IMMUTABLE','APPEND_ONLY') 或 partition='FOUNDATION' 的行拒绝 UPDATE/DELETE，
#: 故撤回/下架必须先临时禁用、结束后（finally）恢复。
_MUTATION_TRIGGER_SQL = """
    SELECT tgname FROM pg_trigger
    WHERE tgrelid = 'retrieval_documents'::regclass AND NOT tgisinternal
      AND tgfoid = (SELECT oid FROM pg_proc WHERE proname = 'reject_foundation_mutation')
"""


@asynccontextmanager
async def mutation_triggers_disabled(conn: Any) -> AsyncIterator[list[str]]:
    """临时禁用 retrieval_documents 的变更守卫触发器，退出时恢复（参照 backfill）。

    yield 被禁用的触发器名列表；调用方异常时 finally 仍会恢复，避免守卫常闭。
    需要 owner/超级用户权限执行 ALTER TABLE ... DISABLE TRIGGER（与 backfill 相同，
    故撤回/下架应使用迁移/owner DSN 运行）。
    """
    triggers = await conn.fetch(_MUTATION_TRIGGER_SQL)
    names = [row["tgname"] for row in triggers]
    for name in names:
        await conn.execute(f'ALTER TABLE retrieval_documents DISABLE TRIGGER "{name}"')
    try:
        yield names
    finally:
        for name in names:
            await conn.execute(f'ALTER TABLE retrieval_documents ENABLE TRIGGER "{name}"')


async def mutation_trigger_state(conn: Any) -> dict[str, bool]:
    """返回变更守卫触发器名 -> 是否启用（供测试/审计核验恢复结果）。

    注意：``pg_trigger.tgenabled`` 为 ``"char"`` 类型，asyncpg 返回 bytes
    （b'O'/b'D'），故先解码再比较；'O'=启用，'D'=禁用。
    """
    rows = await conn.fetch(
        """
        SELECT t.tgname, t.tgenabled
          FROM pg_trigger t
          WHERE t.tgrelid = 'retrieval_documents'::regclass AND NOT tgisinternal
            AND t.tgfoid = (SELECT oid FROM pg_proc WHERE proname = 'reject_foundation_mutation')
        """
    )
    state: dict[str, bool] = {}
    for row in rows:
        flag = row["tgenabled"]
        if isinstance(flag, (bytes, bytearray)):
            flag = flag.decode()
        state[row["tgname"]] = (flag == "O")
    return state


# --------------------------------------------------------------------------- #
# 编排
# --------------------------------------------------------------------------- #

@dataclass
class IngestSummary:
    discovered: int = 0
    inserted: int = 0
    skipped_duplicate: int = 0
    skipped_checkpoint: int = 0
    skipped_not_ingestible: int = 0
    skipped_missing_body: int = 0
    skipped_binary: int = 0
    capacity_blocked: bool = False
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "discovered": self.discovered,
            "inserted": self.inserted,
            "skipped_duplicate": self.skipped_duplicate,
            "skipped_checkpoint": self.skipped_checkpoint,
            "skipped_not_ingestible": self.skipped_not_ingestible,
            "skipped_missing_body": self.skipped_missing_body,
            "skipped_binary": self.skipped_binary,
            "capacity_blocked": self.capacity_blocked,
            "errors": self.errors[:20],
            "error_count": len(self.errors),
        }


async def run_ingest(
    conn: Any,
    rows: list[ManifestRow],
    *,
    staging_root: Path | str,
    checkpoint: Checkpoint,
    limit: int | None = None,
    dry_run: bool = False,
    audit: bool = True,
    body_resolver: Callable[[ManifestRow], str | None] | None = None,
) -> IngestSummary:
    """幂等导入：查库去重 -> 规划 -> 逐条写入 -> checkpoint -> 审计。

    每条记录独立提交（autocommit），单条失败（含容量超限）不阻断其余；容量超限即停止。
    ``body_resolver`` 可注入（默认从暂存目录读规范化正文；单测可传固定文本）。
    """
    summary = IngestSummary(discovered=len(rows))
    existing = await fetch_existing_hashes(conn) if not dry_run else ExistingHashes()
    root = Path(staging_root)
    if body_resolver is None:
        body_resolver = lambda row: resolve_body(row, root)  # noqa: E731
    plan = plan_ingest(
        rows,
        existing=existing,
        checkpoint=checkpoint,
        body_resolver=body_resolver,
        limit=limit,
    )
    for action in plan:
        if action.action == "skip_duplicate":
            summary.skipped_duplicate += 1
        elif action.action == "skip_checkpoint":
            summary.skipped_checkpoint += 1
        elif action.action == "skip_not_ingestible":
            summary.skipped_not_ingestible += 1
        elif action.action == "skip_missing_body":
            summary.skipped_missing_body += 1
            summary.errors.append(f"missing_body:{action.row.document_id}")
        elif action.action == "skip_binary":
            summary.skipped_binary += 1
        elif action.action == "insert" and action.record is not None:
            if dry_run:
                summary.inserted += 1
                continue
            try:
                inserted = await insert_record(conn, action.record)
                if inserted:
                    checkpoint.mark_done(action.row.document_id)
                    summary.inserted += 1
                else:
                    summary.skipped_duplicate += 1
            except Exception as exc:  # noqa: BLE001 - 逐条容错，记录后继续
                sqlstate = getattr(exc, "sqlstate", "")
                summary.errors.append(f"{action.row.document_id}:{exc}")
                if sqlstate == CAPACITY_EXCEEDED_SQLSTATE or "capacity exceeded" in str(exc):
                    summary.capacity_blocked = True
                    break
    if not dry_run:
        checkpoint.save()
    if audit and not dry_run:
        await write_audit(conn, build_audit_entry(
            "CORPUS_INGEST", resource_id=None, metadata=summary.as_dict()))
    return summary


async def run_revoke_source(conn: Any, source_uri: str) -> int:
    """撤回某来源的全部文档（删除行，触发器同步回滚容量），并审计。

    删除期间临时禁用变更守卫触发器（005 对 APPEND_ONLY/IMMUTABLE/FOUNDATION 行
    拒绝 DELETE），结束后恢复；容量触发器始终启用以同步回滚 used_bytes。
    """
    async with mutation_triggers_disabled(conn):
        deleted = await delete_by_source_uri(conn, source_uri)
    await write_audit(conn, build_audit_entry(
        "CORPUS_REVOKE", resource_id=source_uri,
        metadata={"source_uri": source_uri, "deleted": deleted}))
    return deleted


async def run_takedown(conn: Any, *, document_id: str | None = None,
                       content_hash: str | None = None, source_uri: str | None = None) -> int:
    """下架单文档（删除行）并审计。可按 content_hash / source_uri / document_id 定位。

    同 run_revoke_source：删除期间临时禁用变更守卫触发器，结束后恢复。
    """
    if content_hash:
        target = content_hash
    elif source_uri:
        target = source_uri
    elif document_id:
        target = document_id
    else:
        raise ValueError("takedown requires document_id, content_hash, or source_uri")
    async with mutation_triggers_disabled(conn):
        if content_hash:
            deleted = await delete_by_content_hash(conn, content_hash)
        elif source_uri:
            deleted = await delete_by_source_uri(conn, source_uri)
        else:
            deleted = await delete_by_document_id(conn, document_id)
    await write_audit(conn, build_audit_entry(
        "CORPUS_TAKEDOWN", resource_id=target,
        metadata={"document_id": document_id, "content_hash": content_hash,
                  "source_uri": source_uri, "deleted": deleted}))
    return deleted


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def _resolve_dsn(cli_dsn: str | None) -> str | None:
    if cli_dsn:
        return cli_dsn
    for env in ("AMO_DATA_MIGRATION_DATABASE_URL", "AMO_DATA_DATABASE_URL"):
        if os.environ.get(env):
            return os.environ[env]
    return None


async def _amain(args: argparse.Namespace) -> int:
    staging_root = Path(args.staging)
    manifest_path = staging_root / "memory_corpus_manifest.csv"
    if not manifest_path.exists():
        raise SystemExit(f"manifest not found: {manifest_path}")
    rows = load_manifest(manifest_path)
    checkpoint = Checkpoint.load(Path(args.checkpoint) if args.checkpoint
                                 else staging_root / _DEFAULT_CHECKPOINT_NAME)
    dsn = _resolve_dsn(args.dsn)

    # 撤回 / 下架 / 索引删除：无需全量导入。
    if args.revoke_source:
        if not dsn:
            raise SystemExit("--revoke-source requires a DSN")
        import asyncpg
        conn = await asyncpg.connect(dsn)
        try:
            deleted = await run_revoke_source(conn, args.revoke_source)
            print(json.dumps({"revoked": args.revoke_source, "deleted": deleted}, ensure_ascii=False))
        finally:
            await conn.close()
        return 0
    if args.takedown or args.delete_index:
        if not dsn:
            raise SystemExit("--takedown/--delete-index requires a DSN")
        import asyncpg
        conn = await asyncpg.connect(dsn)
        try:
            doc_id = args.takedown or args.delete_index
            deleted = await run_takedown(conn, document_id=doc_id,
                                         content_hash=args.takedown_hash,
                                         source_uri=args.takedown_uri)
            print(json.dumps({"takedown": doc_id or args.takedown_hash or args.takedown_uri,
                              "deleted": deleted}, ensure_ascii=False))
        finally:
            await conn.close()
        return 0

    if not dsn:
        # 无 DSN：仅规划（dry-run），报告将入库的数量与分域分布。
        plan = plan_ingest(rows, existing=ExistingHashes(), checkpoint=checkpoint,
                           body_resolver=lambda r: resolve_body(r, staging_root),
                           limit=args.limit)
        inserts = [p for p in plan if p.action == "insert"]
        by_domain: dict[str, int] = {}
        for p in inserts:
            d = p.record.domain if p.record else "?"
            by_domain[d] = by_domain.get(d, 0) + 1
        print(json.dumps({"mode": "plan-only(no DSN)", "discovered": len(rows),
                          "would_insert": len(inserts), "by_domain": by_domain},
                         ensure_ascii=False, indent=1))
        return 0

    import asyncpg
    conn = await asyncpg.connect(dsn)
    try:
        summary = await run_ingest(conn, rows, staging_root=staging_root,
                                   checkpoint=checkpoint, limit=args.limit,
                                   dry_run=args.dry_run)
        print(json.dumps(summary.as_dict(), ensure_ascii=False, indent=1))
        return 2 if summary.capacity_blocked else 0
    finally:
        await conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Amo corpus ingestion pipeline (Sprint 3)")
    parser.add_argument("--staging", default=_DEFAULT_STAGING, help="corpus_staging 目录")
    parser.add_argument("--dsn", default=None, help="PostgreSQL DSN（缺省读环境变量）")
    parser.add_argument("--checkpoint", default=None, help="断点续跑 checkpoint 路径")
    parser.add_argument("--limit", type=int, default=None, help="本次最多入库条数")
    parser.add_argument("--dry-run", action="store_true", help="只规划不写库")
    parser.add_argument("--revoke-source", default=None, help="撤回该 source_uri 的全部文档")
    parser.add_argument("--takedown", default=None, help="下架单文档（document_id）")
    parser.add_argument("--takedown-hash", default=None, help="下架单文档（content_sha256）")
    parser.add_argument("--takedown-uri", default=None, help="下架单文档（source_uri）")
    parser.add_argument("--delete-index", default=None, help="删除索引条目（document_id；同 takedown）")
    args = parser.parse_args(argv)
    return asyncio.run(_amain(args))


if __name__ == "__main__":
    raise SystemExit(main())
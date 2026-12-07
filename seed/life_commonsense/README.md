# 生活常识语料（life_commonsense）

给"她"补生活常识的结构化语料：**每条都带"为什么/为什么不能/原理"**（知其然且知其所以然）。
每条一个 markdown 文件（<1800字符→入库后恰好1个chunk），`manifest.json` 是入库元数据的唯一事实源
（含 `reason`、`principle` 字段，写入 `knowledge_source_registry.metadata`，可用 `metadata->>'reason'` 查询）。

## 分类（domain 统一为 `life_commonsense`）

| category | 中文 | 条数 |
|---|---|---|
| kitchen_cooking | 厨房/烹饪 | 5 |
| health_hygiene | 健康/卫生 | 5 |
| household_life | 家务/生活 | 4 |
| safety_emergency | 安全/应急 | 4 |
| social_commonsense | 人际/社会常识 | 3 |

合计 **21 条**：21 个 knowledge_documents + 21 个 knowledge_document_chunks + 21 个 knowledge_source_registry。

## 条目结构

每个 `items/*.md` 固定四段：【规则/做法】【为什么】【为什么不能】【原理】——
检索命中时 LLM 可同时给出"怎么做"和"为什么"。

## 入库（幂等）

`generate_load_sql.py` 用平台自己的 `amo_data.local_document_ingest`
（extract_document/chunk_document/tokenize_local_text，jieba 分词）生成与 API
`POST /v1/knowledge/local-documents` 完全一致的行，外加 registry metadata 里的
`reason/principle/item_id/category/tags` 结构化字段（API 路径写不了自定义 metadata，
registry 又是 append-only，故用生成 SQL 一次写入；重复执行自动跳过已存在 sha256）。

```bash
# 1) 在 API 容器内生成 SQL（容器内有 amo_data 包与 jieba）
docker cp seed/life_commonsense amo-data-platform-api-1:/tmp/life_commonsense
docker exec amo-data-platform-api-1 python /tmp/life_commonsense/generate_load_sql.py \
  > /tmp/load_life_commonsense.sql
# 2) 执行（幂等 DO 块）
docker exec -i amo-data-platform-postgres-1 psql -U amo_data -d amo_data -v ON_ERROR_STOP=1 \
  < /tmp/load_life_commonsense.sql
# 3) 检索验证
curl -H "Authorization: Bearer <kb_life_commonsense token>" \
  'http://127.0.0.1:8090/v1/knowledge/local-search?q=土豆发芽&domain=life_commonsense'
```

前置：principal `kb_life_commonsense` 与其 api_credentials（scope：
`data:read`、`data:read:private`、`data:read:domain:life_commonsense`、
`data:write:knowledge`、`data:write:domain:life_commonsense`）；
Amo Terminal 的凭据已追加 `data:read:domain:life_commonsense` 读域权限。

## 事实口径

内容为现实世界通识（科学共识口径），非人物虚构设定：registry 记
`reality_mode=REAL_WORLD_SOURCE`、`verification=UNCONFIRMED`、`reliability=EDITORIAL`、
`freshness=NEEDS_REVIEW`（与本地导入默认一致，待人工复核后升级）。

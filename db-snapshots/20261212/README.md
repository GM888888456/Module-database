# 数据库快照 2026-12-12

原 PG 部署（/data/amo-data-platform + amo_data_pg 卷）已从宿主机消失（无目录/卷/容器），
PG dump 无处可导。本快照为当前存活的唯一记忆数据：SQLite 重建版
（amo-data-platform-api-1，:8090，按客户端契约同构实现）。

- data_v4.db —— AstrBot 主库（会话/人设/统计）
- memory.db —— 记忆库（990 记忆 + 事件摄取口）
- relationship.db —— 关系库
- amo_forever.db —— 终端 kv（同意账本等）
- schema.sql —— 四库建表汇总

若日后找回 PG dump，按本目录惯例另置子目录并保留本快照作时间线对照。

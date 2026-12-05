# Amo 共享数据平台 · 生产部署（2026-12-05 接管）

位置：`/data/amo-data-platform`（compose 项目 `amo-data-platform`）

## 组件

| 服务 | 镜像 | 说明 |
|---|---|---|
| postgres | `pgvector/pgvector:pg16` | 必须用 pgvector：迁移 026 起依赖 `vector` 扩展 |
| migrate | `amo-cognitive-data:20261205` | `python -m amo_data.migrate`，逐迁移事务 + SHA-256 账本 |
| api | 同上 | `uvicorn amo_data.main:app`，只绑定 `127.0.0.1:8090` |
| scheduler | 同上 | `python -m amo_data.scheduler_main` |

网络 `amo_data_internal` 为 internal bridge（不出网）；数据卷 `amo_data_pg` 固定命名。

## 已执行状态（2026-12-05）

- 迁移：`mainline/db-2026-12-05` 的 **001–051 全部应用**（`schema_migrations`=51，public 表 65+）。
- api/scheduler：运行中，`/openapi.json` 43 条路由。
- 凭据：`.env`（0600，不入库、不打印）。owner=`amo_data`，runtime=`amo_data_runtime`（最小权限）。

## 运行人生记忆库 bootstrap

bootstrap 需要 `amo_data_bootstrap` 角色成员（owner），且必须在**仓库工作树**内执行
（镜像不含 seed/，Dockerfile 只 COPY src+migrations）：

```sh
cd /data/amo-data-platform/repo   # 或本地仓库任意 worktree
export AMO_DATA_MIGRATION_DATABASE_URL="postgresql://amo_data:<owner密码>@127.0.0.1:5432/amo_data"
python3 -m amo_data.bootstrap_life_history
```

依赖：`pip install -e ".[dev]" -e sdk/python`（Python ≥3.11）。
幂等：重复执行不产生重复记录（CI 已验证重跑 0 新增）。

## 备份与回滚

- 备份：`docker exec amo-data-platform-postgres-1 pg_dump -U amo_data -Fc amo_data > backup-$(date +%F).dump`
- 回滚：迁移无 down；回滚 = 恢复备份 + 回退代码分支。当前生产只应用过 mainline 一条链，
  回退分支即回退 schema。
- 严禁：手工 `psql -f` 跑迁移（017 起依赖角色，半截执行会破坏账本语义）；只允许 `python -m amo_data.migrate`。

## 已知缺陷与修复记录

- `src/amo_data/migrate.py` 迁移目录发现：镜像内 `parents[2]/migrations` 解析错误导致
  **静默 0 迁移**；已修复为 env/源码树/`/app/migrations`/cwd 多级回退 + 空目录报错
  （`tests/test_migrate_discovery.py`）。

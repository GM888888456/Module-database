# Amo 共享数据平台 · 生产部署

位置：`/data/amo-data-platform`（compose 项目 `amo-data-platform`）

## 组件

| 服务 | 镜像 | 说明 |
|---|---|---|
| postgres | `pgvector/pgvector:pg16` | 必须用 pgvector：迁移 026 起依赖 `vector` 扩展 |
| migrate | `amo-cognitive-data:<tag>` | `python -m amo_data.migrate && python -m amo_data.grant_runtime`，逐迁移事务 + SHA-256 账本，迁移后立即补运行角色权限 |
| api | 同上 | `uvicorn amo_data.main:app`，只绑定 `127.0.0.1:8090` |
| scheduler | 同上 | `python -m amo_data.scheduler_main` |

网络 `amo_data_internal` 为 internal bridge（不出网）；数据卷 `amo_data_pg` 固定命名，避免 compose 项目名变化导致“换库”。

## 部署 / 升级步骤（必须按序执行）

```sh
cd /data/amo-data-platform

# 1) 先备份：迁移无 down，回滚 = 恢复备份 + 回退代码
mkdir -p backups
docker exec amo-data-platform-postgres-1 pg_dump -U amo_data -d amo_data -Fc \
  -f /tmp/pre-upgrade.dump
docker cp amo-data-platform-postgres-1:/tmp/pre-upgrade.dump \
  backups/amo_data_$(date +%Y%m%d_%H%M%S).dump

# 2) 同步目标 commit 到 repo/（内容与已推送分支一致）
# 3) 构建镜像并执行迁移+授权
docker compose build
docker compose run --rm migrate

# 4) 校验账本数量 = 迁移文件数
docker exec amo-data-platform-postgres-1 psql -U amo_data -d amo_data \
  -tAc "select count(*) from schema_migrations"

# 5) bootstrap（需要 amo_data_bootstrap 角色成员 + 仓库工作树；镜像不含 seed/）
docker run --rm --network amo-data-platform_amo_data_internal \
  -v /data/amo-data-platform/repo:/w -w /w \
  -e PYTHONPATH=/w/src \
  -e AMO_DATA_MIGRATION_DATABASE_URL="postgresql://amo_data:${POSTGRES_PASSWORD}@postgres:5432/amo_data" \
  amo-cognitive-data:<tag> python -m amo_data.bootstrap_life_history

# 6) 启动 API / scheduler 并做健康检查
docker compose up -d api scheduler
curl -fsS http://127.0.0.1:8090/health/ready
```

幂等：迁移重复执行 `applied_this_run=0`；bootstrap 重复执行各集合计数全为 0；`grant_runtime` 可重复执行。

## 已知缺陷与修复记录

- **镜像内迁移发现**：`pip install .` 后 `amo_data` 位于 site-packages，`Path(__file__).parents[2]/migrations` 指向 `<sys.prefix>/migrations`（不存在），`docker compose run migrate` 会**静默应用 0 个迁移并退出 0**。已改为 `AMO_DATA_MIGRATIONS_DIR` → 源码树 → `/app/migrations` → cwd 多级回退，并在找不到时直接报错（`tests/test_migrate_discovery.py`）。
- **运行角色权限**：迁移由 owner 执行，PostgreSQL 不会把新表/视图/序列自动授权给 runtime；数据卷早于 init 脚本初始化时 `pg_default_acl` 为空，API 访问 047+ 新对象会 `permission denied`。新增 `python -m amo_data.grant_runtime`，在每次迁移后补齐权限，并把 `schema_migrations` 收敛为 runtime 只读（`tests/test_grant_runtime_contract.py`）。
- **bootstrap 依赖工作树**：Dockerfile 只 COPY `src` 与 `migrations`，因此 bootstrap 必须在挂载的仓库工作树内以 `PYTHONPATH=src` 执行，不能直接跑镜像默认命令。

## 备份与回滚

- 备份：见上方步骤 1；`pg_dump -Fc` 备份可 `pg_restore --clean --if-exists` 恢复。
- 回滚：迁移无 down 脚本；回滚 = 恢复最近一次备份 + 回退镜像/代码到对应 commit。
- 严禁：手工 `psql -f` 跑迁移（017 起依赖角色，半截执行会破坏账本语义）；只允许 `python -m amo_data.migrate`。

## 当前状态

以 `seed/life_history/shen_xinmo_memory_workplan.json` 的 `database_validation` 为唯一证据账本，不在文档里手写推断状态。

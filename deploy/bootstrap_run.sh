#!/bin/sh
# 在仓库根目录执行人生记忆库 bootstrap（需要 amo_data_bootstrap 角色成员身份）。
# 幂等：重复执行不会产生重复记录（已验证重跑 0 新增）。
#
# 用法（源码树 + pip install -e .）：
#   AMO_DATA_MIGRATION_DATABASE_URL=postgresql://amo_data:<owner密码>@<host>:5432/amo_data \
#   ./deploy/bootstrap_run.sh
#
# 容器内执行（镜像安装后 ROOT 解析错误时的兜底）：
#   docker run --rm --network <net> -v <repo>:/w -w /w \
#     -e AMO_DATA_MIGRATION_DATABASE_URL=... amo-cognitive-data:<tag> \
#     python -c "from pathlib import Path; import asyncio; \
#       import amo_data.bootstrap_life_history as b; b.ROOT=Path('/w'); \
#       b.DEFAULT_SEED=b.ROOT/'seed/life_history/shen_xinmo.json'; asyncio.run(b.main())"
set -eu
cd "$(dirname "$0")/.."
# 1) 结构化生命史基础数据（11 条记忆 / 23 条事件 / 81 期 / 729 格等）
python3 -m amo_data.bootstrap_life_history
# 2) 用户授权的虚构人生经历数据集（家族/家乡/校园/公司/墨辞烟交织；见 seed/life_history/authorized_biography/SCHEMA.md）
python3 -m amo_data.bootstrap_authorized_biography

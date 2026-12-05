#!/bin/sh
# 在仓库根目录执行人生记忆库 bootstrap（需要 amo_data_bootstrap 角色成员身份）。
# 用法：
#   AMO_DATA_MIGRATION_DATABASE_URL=postgresql://amo_data:<owner密码>@<host>:5432/amo_data \
#   AMO_DATA_DATABASE_URL=... ./deploy/bootstrap_run.sh
# 幂等：重复执行不会产生重复记录。
set -eu
cd "$(dirname "$0")/.."
exec python3 -m amo_data.bootstrap_life_history

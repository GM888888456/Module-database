# 数据平台 WebUI 审计与整治路线（2026-12-12）

## 当前基线

- 仓库：`GM888888456/Module-database`，基线分支：`main`。
- WebUI 文件：`src/amo_data/webui.py`，当前 7,984 行、约 438,509 字节。
- 最新数据库迁移：`066_knowledge_cross_reference_graph.sql`。
- 当前最新 CI（2026-12-12，提交 `5ccd13b1be3df6983cef9787bc29207f4cb7c16b`）成功；Core-module 当前最新 CI 也成功。CI 成功不等于浏览器交互验收通过。

## 已确认的问题

1. `webui.py` 同时承载 PANELS 配置、MODULES 索引、整页 HTML、CSS、主 shell JavaScript，以及多段领域模块 JavaScript；文件过大，难以独立测试和代码审查。
2. HTML 内有多段独立 `<script>`，各领域模块重复实现请求、token 读取、错误处理、HTML 转义、状态缓存和 DOM 渲染约定；这些约定容易漂移。
3. 页面包含多个独立模块和复杂操作表单，当前 CI 主要执行 Python 编译、单元/数据库测试，没有浏览器端的导航、表单、移动端与 API 集成冒烟覆盖。
4. UI 的 Bearer token 由浏览器 localStorage 持久化。该做法需结合 XSS 面审计；任何不可信内容进入 `innerHTML` 都可能扩大 token 暴露风险。
5. `context_routes.py` 与旧 `routes.py` 都声明 `POST /v1/context/retrieve`。当前命中哪个实现依赖 `main.py` 的路由注册顺序，必须有自动化契约测试，不能靠注释维持。
6. 页面注释里仍有“随后追加模块”等历史阶段描述，与当前完整页面状态不一致，增加维护误导。
7. 2026-12-12 的 `db-snapshots/20261212/README.md` 声称包含四个 SQLite 数据库，但 Git 树中只有 README 和 schema.sql，未发现 data_v4.db、memory.db、relationship.db、amo_forever.db。该目录不能作为可恢复的数据备份。仓库的 Data safety 规则也明确禁止把实时数据库文件提交进 Git。

## 修复目标

- 保持 `/panel` URL、现有 API 操作、Bearer 鉴权、owner 默认值和高级 JSON body 功能不变。
- 将配置、HTML 模板、CSS、共享 JS、领域页面 JS 分离；部署包必须显式包含静态资源。
- 建立唯一 API client：统一 token/header、超时、JSON/文本响应、错误格式、请求取消和加载状态。
- 建立唯一 UI primitives：导航、页面头、KPI、表格、表单字段、确认框、toast、空态/错误态。
- 每个业务模块只保留领域数据与页面渲染，不再自建 API/token/通用 UI 基础设施。
- 为所有写操作标注风险级别，危险操作必须二次确认；只读操作与写操作视觉区分。
- 增加 API 路由冲突测试、静态资源打包测试和浏览器冒烟测试。

## 分阶段实施

1. 先冻结当前 `webui.py` 基线并建立资源/函数/事件清单；确认所有入口和路由行为。
2. 抽出纯配置与 API client，保持旧页面可运行；补齐单元测试。
3. 将 CSS 与 shell 拆为独立资源，并验证 wheel / 容器镜像都能找到静态文件。
4. 按模块逐个拆分页面脚本，先迁移只读页面，再迁移写操作页面。
5. 对每个模块执行 API 契约、权限、错误、缓存失效和移动端测试。
6. 完成后才移除旧内联实现；保留可回滚的兼容版本直到验收通过。

## 数据安全边界

- 不连接生产数据库，不执行迁移、清理、重置或写入。
- 不把真实 SQLite/PG 数据库文件提交到 Git。
- 快照说明必须准确区分“schema 导出”与“含数据备份”；数据备份应存放在受控、加密、可校验的备份介质。


## 本轮已完成（工作分支）

工作分支：`work/webui-recovery-20261212`；草稿 PR：#22。

- 已将原 `webui.py` 内联 HTML/CSS/六段业务 JavaScript 拆到 `src/amo_data/static/panel/`；原先约 7,984 行的 Python 模块现约 717 行，主要保留面板配置和路由。
- 保持原脚本顺序，首帧主题脚本和 `CONFIG` 引导仍在 HTML 中；业务脚本按原先独立 script scope 分别加载，避免合并脚本造成全局词法变量冲突。
- 新增静态资源 allowlist 路由，只允许读取明确列出的资源名；没有开放任意文件路径。
- 在 setuptools package-data 中声明 HTML/CSS/JS，避免源码运行正常但 wheel 部署丢资源。
- 新增资源存在、HTML 配置注入、脚本顺序、资源 MIME 和路径拒绝测试。
- 修正快照说明：当前 Git 目录只有 schema，没有四个 SQLite 数据库文件，不能作为数据恢复备份。

**验证状态：** GitHub Actions PR CI 已在代码提交 `da8f32531583e6c836c4da89a1a639bc5db3e749` 通过：依赖安装、PostgreSQL 迁移、Python 编译、单元测试和数据库集成测试全部成功。后续只有文档变更未触碰运行时代码。wheel 构建及八个静态资源打包检查已通过，PostgreSQL 迁移、编译、单元测试和数据库集成测试也在同一轮 CI 全部通过（run `48967461643`）。浏览器端布局/交互回归尚未执行。


## 数据平台文档状态修正

已在工作分支 README 顶部添加 2026-12-12 运维状态提示：历史“生产 PG 已到 058”记录不再视为当前部署状态；当前仓库 migration 文件最高为 066，但这不代表任何在线数据库已执行到 066；Git 快照仅含 schema，不含可恢复数据文件。恢复或迁移前必须独立核实真实宿主、容器、卷、数据库文件和校验和。


## 第二轮：共享 API 与移动端体验（2026-12-12）

- 新增 `panel-api.js` 作为唯一网络传输层：统一 Bearer token、JSON 解析、HTTP 错误、同源凭证、`no-store` 与超时中止。
- 医院、银行、公司、关系模块和主 shell 的健康检查、OpenAPI 索引、高级操作已改用共享 API Client；业务模块不再各自发起原生 `fetch`。
- 高级操作保留原始 HTTP 状态码和耗时展示；状态探测允许读取非 2xx 响应，不会把服务不可用误当成网络异常。
- 增加 iPhone 窄屏样式：输入框采用 16px 字号避免 Safari 聚焦自动放大，工具栏字段纵向铺满，导航触控高度提升。
- CI 新增 Node.js 语法检查；该门禁发现主 shell 原有两个 inline onclick 转义错误及 DELETE 确认拦截器正则转义错误，已修正。提交 `544f5060430db6e902db6a03335bc80510a0073d` 的 JavaScript 语法、wheel、迁移、Python 编译和数据库测试全部通过。
- 新增 Node 内置测试，覆盖认证头、同源策略、JSON body、HTTP 错误、诊断模式及超时 abort；Node API Client 行为测试已在 CI run `48968357400` 通过（认证头、请求体、HTTP 错误、诊断响应、超时中止）；新增移动端 CSS 断言正在最新 CI 中验证。

**当前边界：** 尚未执行真实浏览器/iPhone/iPad 视觉回归；不宣称已完成视觉验收。未触碰生产数据库或真实数据。


## 第三轮：领域样式独立化

- 将银行模块约 8.2 KB 的 `bk-*` 样式、公司模块约 5.6 KB 的 `cmy-*` 样式从 JavaScript 注入字符串中提取为独立 CSS 文件。
- 保留首次进入模块才加载样式的行为：`panel-03.js` / `panel-04.js` 只创建带唯一 ID 的 stylesheet link；业务 DOM、事件和 API 不变。
- 新增静态资源 allowlist、wheel 内容校验、资源路由测试和懒加载引用测试。
- 当前 WebUI 静态资源共 11 个：HTML、基础 CSS、共享 API Client、银行 CSS、公司 CSS、六段业务 JS。
- CI run `48968357400` 已通过共享 API Client 行为测试；最新 CI run `48968716120` 正在验证新增领域 CSS 的 wheel、语法及数据库测试。

- 最终领域样式拆分 CI run `48968716120` 已通过：11 个 wheel 静态资源完整、所有面板 JS 语法、共享 API Client 行为、PostgreSQL migrations、Python 编译、单元及数据库集成测试全部成功。

## Raw JSON validation fix (2026-12-12)

The extracted panel initially retained a legacy behavior where malformed advanced JSON was converted into a synthetic `{__raw_error: ...}` request body. That could send an unintended payload to a write endpoint. The work branch now throws a local validation error, displays “请求未发送”, and returns before invoking the shared API client. No request is made when the advanced JSON body is invalid.

## Additional review: console compatibility and migration naming

The platform exposes both `/ui` and `/panel`; the new panel links to `/ui` as the old module index. Keep `/ui` as a compatibility route while extracting and modernizing `/panel`; do not silently redirect or remove it as part of the static-asset refactor.

The migration runner uses each complete SQL filename as the `schema_migrations.version` key and sorts filenames lexicographically. Repeated three-digit prefixes (for example 059, 060, and 062) therefore do not automatically overwrite one another or disappear from the ledger. The remaining risk is dependency ordering and human ambiguity. Keep already-applied filenames and checksums immutable; document the full-filename identity rule and use unique monotonic prefixes for future migrations.


## Final code-review pass (2026-12-12)

- Latest database PR CI run `48972233407` completed successfully, including the raw-JSON regression test, wheel asset verification, migration application, Python compilation, unit tests, and database integration tests.
- Latest Core-module PR CI run `48972296342` completed successfully, including import smoke tests, dashboard JavaScript syntax checks, and the test suite.
- Reviewed the extracted asset-serving route: it resolves only names present in the explicit `_PANEL_ASSETS` allowlist and returns 404 for unknown names; it does not join arbitrary request paths into filesystem paths. The regression test covers a traversal-style name.
- Reviewed the shared API client: it reads the configured Bearer token, uses same-origin credentials, disables caching by default, normalizes JSON/text responses, and aborts timed-out requests.
- The new panel HTML keeps the old `/ui` link and preserves script load order. The Core-module terminal shell retains its intentional official-host bridge fallback difference; the duplicate shell files must not be blindly unified.
- No review threads or review submissions are currently attached to either PR.

**Remaining acceptance risks (not covered by CI):**
1. A real browser/iPhone/iPad visual and interaction pass is still required. CI verifies syntax, package contents, and selected CSS contracts, not actual rendered layout or touch behavior.
2. The Bearer token remains in `localStorage`. Treat all data inserted into `innerHTML` as untrusted and audit/escape it; a future hardening pass should consider a safer token/session strategy compatible with the host deployment.
3. The duplicate `POST /v1/context/retrieve` registration still needs an explicit route-contract test and a deliberate canonical-handler decision. Do not remove either implementation without checking callers and payload compatibility.
4. No production database, live service, or real backup was accessed. Repository snapshot metadata is not proof of a recoverable backup.

Both PRs remain draft and unmerged. These checks do not authorize deployment or production database changes.

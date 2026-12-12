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

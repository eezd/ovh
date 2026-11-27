# AGENTS.md

> 本文件仅补充当前项目的特有信息和约束，不重复上级通用规则。开始工作前先阅读适用的上级指引；当前会话适用 `/root/.pi/agent/AGENTS.md`。本文件基于工作区文件核实，不代表已执行完整测试、构建或部署，也不构成执行授权。未知信息统一标记为「待核实」。

## 项目定位

- **项目名称**：OVH 控制台（根目录 `README.md`）；前端包名为 `ovh-sniper-web`，Go 模块为 `github.com/ovh-buy/server`。
- **目标与边界**：管理 OVH 独立服务器、Eco 和 VPS 的库存监控、抢购队列、多账户、订单及已购服务生命周期，提供 Telegram / Webhook 通知与交互。实际库存、订单、支付及服务操作依赖 OVH；本地模拟或接口健康不代表真实购买成功。
- **技术栈与运行环境**：`server/go.mod` 声明 Go 1.26.0，使用 Gin、go-ovh、sqlx；SQLite 按 `cgo` 构建标签选择 `mattn/go-sqlite3` 或纯 Go `modernc.org/sqlite`。`web/package.json` 声明 React 18、TypeScript 5、Vite 7、TanStack Router / Query、Tailwind CSS 3、Radix UI、react-i18next。发布候选使用 Node.js 22、Go 1.26.0；根 Dockerfile 后端构建镜像声明为 `golang:1.27.3-alpine`，与发布候选应区分。镜像可用性及完整构建结果以实际运行记录为准。
- **交付形式**：Go / Web 源码；纯 API 二进制；通过 `ui` 标签嵌入前端的单二进制；Docker 镜像。手动发布流程构建 Linux / macOS / Windows × amd64 / arm64 六平台包及 Linux 双架构 OCI；交叉编译不等于各平台均已运行。
- **核心不变量**：
  - 账户、地区、代理与任务身份必须正确关联，不跨账户混用凭据、购物车或订单结果；EU / CA / US API 站点须与账户兼容。
  - 暂停、删除、完成任务不得因迟到库存信号被恢复；监控停止与队列状态的持久化语义须保留。
  - 自动付款遵循用户显式设置，不能硬编码开启；结账不得发送 `waiveRetractationPeriod`。相关契约见 `server/internal/purchase/checkout_payload_test.go`。
  - 不确定结账结果不得伪装为成功或盲目重试；重要订单结果与队列状态仍须可靠持久化。相关测试见 `server/internal/purchase/checkout_safety_test.go`。
  - 加密密钥须与原数据库匹配；不得通过重置密钥或空配置覆盖来掩盖读取失败。维护现有鉴权、凭据脱敏与数据保护行为。

## 项目结构与关键入口

| 位置 | 职责 | 备注 |
| --- | --- | --- |
| `server/main.go` | 启动、配置装载、状态初始化、Gin 路由、后台任务、关闭流程 | 启动会写入数据、初始化密钥、执行数据库迁移，并可能连接外部系统 |
| `server/internal/app/`、`server/internal/types/` | 聚合运行状态、任务与配置类型 | 与持久化和前端契约协同修改 |
| `server/internal/handlers/`、`server/internal/auth/` | HTTP 处理、用户名密码登录 / 会话及设备令牌鉴权、请求限制 | 路由以 `server/main.go` 为准；旧 `X-API-Key` 不再作为业务鉴权 |
| `server/internal/ovh/`、`server/internal/catalog/`、`server/internal/price/` | OVH 客户端、目录、库存与询价 | 涉及账户地区、代理和外部接口 |
| `server/internal/purchase/`、`server/internal/monitor/`、`server/internal/vps/` | 抢购、补货监控和 VPS 工作流 | VPS 购买与独服 / Eco 预装链路需区分 |
| `server/internal/db/`、`server/internal/config/`、`server/internal/storage/`、`server/internal/secret/` | SQLite、全局配置、文件路径、凭据加密 | `server/internal/db/schema.sql` 与 `server/internal/db/db.go` 共同参与建库和增量迁移 |
| `server/internal/telegram/`、`server/internal/notify/` | Telegram 交互及多通道通知 | 启动长轮询可能删除既有 Telegram webhook |
| `server/internal/updater/` | 二进制更新、替换、重启和回滚 | 容器内停用自更新 |
| `web/src/main.tsx`、`web/src/routes/` | React 入口、页面及文件路由 | Vite 插件生成路由树 |
| `web/src/components/`、`web/src/hooks/`、`web/src/lib/`、`web/src/i18n/` | 组件、查询逻辑、API 与工具、多语言 | `@` 别名指向 `web/src/` |
| `web/vite.config.ts`、`server/webembed_ui.go`、`server/webembed_noui.go` | 开发代理、前端输出与嵌入方式 | 不带 `ui` 标签时不嵌入前端 |
| `Dockerfile`、`docker-compose.yml` | 本地镜像构建与部署配置 | 配置存在不代表已部署 |
| `.forgejo/workflows/{release,sync-github}.yml`、`scripts/`、`deploy/Dockerfile.release*` | 可信 main 控制的手动发布、独立 GitHub/GHCR 原件同步及候选隔离 | 两入口共享静态并发；六平台包与预编译双架构镜像，不部署业务 |

- **主要数据流**：浏览器通过 `/api` 访问 Go 后端，经鉴权进入 handler / app 状态，调用 OVH 客户端查询或执行操作；监控信号可驱动抢购队列，订单与任务结果写入 SQLite，并经通知通道发送。设置主要存于 SQLite `kv`，多账户凭据存于 `ovh_accounts`；前端通过查询 hooks 展示状态。
- **环境与配置文件关系**：
  - 后端先由进程环境变量 `OVH_ENV_FILE` 决定配置文件，未指定时为启动工作目录下的 `.env`；使用 `godotenv.Load`，通常已有进程变量优先。`server/main.go` 会先清除指定变量的空值，具体名单以代码为准，不推断为所有空变量通用规则。
  - `server/.env.example` 是后端样例；根目录 `.env.example` 用于 Compose 插值，两者用途不同。业务设置由 `server/internal/config/config.go` 从 SQLite 装载，不应假定所有设置都可用环境变量覆盖。
  - Docker 指定 `DATA_DIR=/data`、`OVH_ENV_FILE=/data/.env`；Compose 将宿主 `./data` 挂载到 `/data`。根目录 Compose `.env` 与卷内 `/data/.env` 不是同一个文件。
  - 登录凭据由 SQLite `kv` 中的 `auth-admin`（bcrypt 密码哈希）与 `auth-sessions`（会话令牌哈希）保存，浏览器携带 `X-Auth-Token`。`API_SECRET_KEY` / 数据目录 `.api-secret` 仅用于首次创建账号；不输出初始化密钥。`ADMIN_USERNAME` / `ADMIN_PASSWORD` 可首次创建管理员，`ADMIN_PASSWORD_RESET=1` 会重置密码并使全部会话失效，不得擅自设置。`ENABLE_AUTH=false` 或旧 `ENABLE_API_KEY_AUTH=false` 会关闭登录校验，不用于真实环境排障。
  - 前端配置通过 Vite `loadEnv` 读取；`VITE_API_PROXY_TARGET` 可覆盖开发代理目标，默认指向 `http://localhost:19998`。
- **已有文档**：`README.md`、`README.en.md`、`server/README.md`、`docs/PERFORMANCE.md`、`docs/SNIPING-REDESIGN.md`、`docs/RELEASING.md`。设计记录不是当前实现或授权的替代品。`server/README.md` 中旧鉴权变量、环境凭据及目录描述与当前实现存在差异，须核对源码及配置样例，不能照抄执行。
- **外部依赖**：OVH 各地区 API；按配置启用的 Telegram Bot API 与自定义 Webhook；Forgejo Releases 自更新及 Registry 镜像分发；依赖安装需要 Go / npm 模块源，Actions 需要公共 checkout Action、容器和工具源。实际网络、代理、账户权限及服务可用性：待核实。
- **托管与发布边界**：唯一 `origin` 为 `https://git.134333.xyz/eezd/ovh.git`，公开仓库；用户明确要求时可从 `https://github.com/gokele/ovh` 临时 fetch 指定分支并合并，不添加长期 GitHub remote/helper，不自动同步上游。Forgejo 侧通过独立手动 `sync-github.yml` 分发至原 GitHub 目标 `eezd/ovh` 与 GHCR；不随发布自动同步。两入口仅网页手动、控制树固定可信 main SHA，共享静态并发 `ovh-delivery` 且不取消运行。同步前必须核实目标可见性、main/dev 及可达 TAG 的公开范围、权限与 GitHub Actions 关闭状态；已验收记录见 `MEMORY.md`，不能替代后续操作前检查。提交、推送、配置 Secret、正式发布、同步与部署分别授权。

## 开发与验证

本节只登记已经在项目中核实的命令或入口。命令出现在本文中，不等于已获授权执行；执行前仍须判断其副作用和影响范围。实际结果和阻塞记录于 `MEMORY.md`。

以下工作目录均相对于项目根目录。

| 目的 | 已确认的命令或入口 | 环境要求 / 副作用 |
| --- | --- | --- |
| 安装依赖 | `web/`：`npm ci`；`server/`：`go mod download`（Docker 构建使用） | 需要匹配工具链与网络；写入依赖目录或缓存，`npm ci` 会重建依赖目录；不是只读检查 |
| 本地启动 | `server/`：`go run .`；`web/`：`npm run dev` | 后端会建目录、密钥、数据库并迁移，可能恢复后台监控和 Telegram 交互；前端默认非仅回环监听 |
| 代码检查 | `server/`：`gofmt -l .`、`go vet ./...`；`web/`：`npx tsc -b --noEmit` | 来自 CI；Go 检查可能下载工具链 / 依赖，TS 构建检查可能写增量缓存，须先确认隔离环境 |
| 前端 lint | `web/`：`npm run lint` → `eslint .` | 仅确认脚本声明；未发现 ESLint 配置，实际可用性待核实，不作为已验证检查 |
| 单元与回归测试 | `server/`：`go test -race -short ./...`；`web/`：`npm test` | CI 入口；Go race 需要相应 CGO / C 工具链；前端使用 Node test runner 与 Vite SSR，可能产生缓存 |
| 无 CGO 覆盖 | `server/`：`CGO_ENABLED=0 go test -short ./...`；发布交叉编译六平台 UI 二进制 | 与 race 检查共同覆盖两种 SQLite driver；见 `scripts/ci-check.sh` |
| 发布与同步控制回归 | 根目录：`PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s scripts/tests -v` | 临时 Git、合成 Token、模拟 API/Registry；不接真实凭据、不发布或同步 |
| 联网契约测试 | `server/`：`go test -run 'Live' -v ./internal/catalog/` | 访问 OVH 公开接口，可能受网络和限流影响；不属于默认手动发布检查，不默认执行 |
| 本地链路验证 | `docs/PERFORMANCE.md` 的指定测试与 `BenchmarkPreparedCheckout` | 仅使用临时数据库、离线 transport 或本机假 API；不能据此宣称公网性能或真实抢购成功 |
| 构建 | `web/`：`npm run build`；随后 `server/`：`CGO_ENABLED=0 go build -tags ui -trimpath -o ovh-server .` | 前端执行 `vite build && tsc -b`，会清空并写入 `server/web/`；后端写入二进制。发布版本注入方式见 README / Dockerfile |
| 配置检查 | 核对 `server/main.go`、配置样例、`web/vite.config.ts`、Docker / Compose 文件 | 未发现独立配置校验脚本；具体工具命令和可执行结果待核实，不以启动代替静态检查 |
| 部署与回滚 | 根目录 README / Compose：`docker compose up -d`、`docker compose pull && docker compose up -d`；二进制更新入口为 `server/internal/updater/` | 会拉取镜像、创建或替换服务、写数据及可能调整挂载目录归属，必须另获明确授权；人工回滚方案待核实 |

- **最小验收标准**：代码变更按范围执行相关测试；后端基线对应 CI 的格式检查、vet、race / short 测试，前端基线对应回归测试、类型检查和构建。涉及购买、停止语义、账户隔离、支付或加密时补充相应离线回归证据；涉及 UI 时按设计文档使用模拟数据检查页面。检查结果必须说明实际命令、范围与失败，构建通过或健康接口返回不等于业务正常。发布改动还需执行 `scripts/tests` 的离线控制器回归；真实发布按 `docs/RELEASING.md` 验收附件、双架构镜像与完成标记，不以模拟通过替代远端结果。
- **代码与风格约定**：Go 遵循现有 `gofmt` 与内部包划分；前端沿用 TSX、现有文件路由、查询 hooks、组件及 Tailwind 风格。界面支持中英双语，修改文案同时核对 `web/src/i18n/locales/zh.ts` 与 `web/src/i18n/locales/en.ts`，稳定错误码的使用见 `web/src/i18n/index.ts`。未发现 `CONTRIBUTING.md` 或独立格式化配置，额外规范待核实。
- **环境约定**：后端默认端口 `19998`，`LISTEN_HOST` 为空时监听所有网卡；前端开发端口 `19997` 且 `host: true`。Docker 内端口 `20000`，Compose 默认宿主绑定 `127.0.0.1:20000`，可由 `BIND_ADDR` / `HOST_PORT` 改写。Compose / Docker 默认 `TZ=Asia/Shanghai`；非容器时区及实际占用端口待核实。反代来源和可信代理由 `CORS_ALLOWED_ORIGINS` / `TRUSTED_PROXIES` 显式配置，不能为方便而扩大信任。
- **测试隔离**：遵循 `docs/PERFORMANCE.md` 与 `docs/SNIPING-REDESIGN.md`：临时数据库、模拟账户、离线 transport / 本机假 API，不使用真实凭据，不真实结账或扣款。`-short` 用于跳过公开联网用例，不等于任意新增测试天然离线；执行前核实目标测试。不得复用真实数据目录或现有 Telegram Bot 进行启动验证。
- **生成与发布产物**：`server/web/` 与 `web/src/routeTree.gen.ts` 由 Vite / Router 插件生成，已忽略，不手改。正式版本为所选提交 committer UTC 日期 `YYYYMMDD-` 加前 8 位 SHA，通过 ldflags 注入 `handlers.Version`；遗留 `VERSION` 不再作为发布源，本地默认 `dev`。六归档包由 `SHA256SUMS` 校验，六裸二进制由 `checksums.txt` 校验并保持自更新契约；仅最后写入并读回 `release-complete.json` 的正式版本为已完成。版本产物不可覆盖；Forgejo 先发布可读 `<版本>-amd64` / `<版本>-arm64` 标签，再以 `--multi-arch=index-only --preserve-digests` 发布主索引及唯一可变 OCI `latest`，不回退到 `--all`；GHCR 原摘要同步仍使用 `--all`。`latest` 按 main 祖先关系维护；具体来源、恢复证明、认证/匿名验收和精准清理约束见 `docs/RELEASING.md`。旧 GitHub 工作流本地移除不证明远端或在途任务已停止。`web/src/i18n/locales/api-zh.generated.ts` 标记由 `tools/gen-api-codes.py` 生成，但该脚本未在当前工作区发现，生成流程待核实，勿直接改生成内容。

## 项目特有约束

### 数据与敏感信息

- **持久化数据及不可清理目录**：后端默认以启动工作目录为基准使用 `data/`，数据库为 `<DATA_DIR>/sniper.db`，默认缓存 / 日志为其下 `cache/` / `logs/`；可分别用 `DATA_DIR` / `CACHE_DIR` / `LOGS_DIR` 覆盖。Compose 默认宿主 `./data` 对应容器 `/data`。这些是代码 / 配置路径，不代表当前存在或正在使用；实际数据位置待核实。不得清理数据库及其 WAL / SHM、密钥、任务与订单历史。
- **敏感配置与凭据位置**：运行 `.env`、`OVH_DB_KEY`、兼容旧版的 `.dbkey`、初始化密钥 `.api-secret`、`ADMIN_PASSWORD` 及会话令牌；SQLite 中 OVH 账户凭据和 Telegram Token 使用 AES-GCM 加密，登录密码使用 bcrypt、会话仅存哈希，两者不要混淆。未设置初始化密钥时生成或读取数据目录 `.api-secret`，只提示文件位置，不在日志输出秘密。样例值不可原样用于真实环境。不得在日志、回答、提交或测试输出中泄露秘密。
- **数据访问限制**：优先读源码、样例和 schema，不为排查任意读取真实数据库、运行 `.env` 或完整日志。日志、订单、服务名、IP、设备令牌及通知配置也可能敏感。保持 `.gitignore` 对环境文件、数据库、日志与运行数据的保护，不把忽略规则等同于充分脱敏。
- **备份与恢复要求**：数据库与原加密密钥必须配套；密钥可能由环境 / 外部秘密管理提供，也可能在运行 `.env` 或旧 `.dbkey` 中，备份前须核实真实来源。数据库使用 WAL，不能将随手复制单个运行中数据库文件视为一致性备份。实际备份策略、保留周期、恢复步骤及恢复演练：待核实；不得将“存在备份配置”视为“已验证可恢复”。
- 未经明确授权，不删除、重置、覆盖、迁移或批量修改现有数据。

### 修改、部署与回滚

- **受保护的文件、接口或资源**：运行配置、密钥、持久化数据、数据库 schema 与升级逻辑；账户隔离、API 鉴权、设备配对、Telegram 安全校验、支付确认及真实服务控制接口。`OVH_DB_KEY_RESET` 不是日常排障开关，不得擅自用其绕过密钥保护。
- **共享依赖与影响范围**：HTTP handlers、队列、监控与 Telegram 共享 app 状态和 SQLite；配置、账户、代理及 schema 变更须核对这些调用方和相关测试。前端构建会修改后端产物目录，不能把前后端构建视为完全独立写入。
- **部署前置条件**：先确认目标、版本、授权、原数据及密钥可恢复、监听与鉴权、账户地区 / 权限、出站网络和代理；静态检查与隔离测试完成后，另行授权部署执行与业务验收。启动本身会执行 schema 迁移、旧凭据加密，并可能恢复订阅、注册 Telegram 命令或删除旧 webhook，不可用于只读探测。
- **回滚条件与步骤**：源码实现二进制备份、待验证标记与启动失败回退；容器内自更新关闭，更新依赖镜像替换。具体旧版本、固定镜像摘要、人工回滚命令和数据兼容性待核实；不能把自动回退设计当作已验证恢复能力。回滚前核实旧版本与当前数据的兼容性。
- **外部操作与审批边界**：真实建购物车也会写外部状态、消耗配额；下单、支付、重启 / 重装 / 删除服务、工单提交、Telegram / Webhook 消息、发布 tag / 镜像及自更新均不是普通只读检查。未经授权，不执行可能影响线上服务、外部系统或真实用户的操作。
- 尽量将修改范围限制在当前任务必要的文件和服务内；不得将单项修改扩大为整个项目的重建或清理。

## 项目记忆与接续

- **项目记忆文件**：根目录 `MEMORY.md`，记录项目概览、当前进度、实际验证与接续入口，不另建同义文件。
- **新会话入口**：先阅读适用的指引与项目记忆，再检查目标文件和实际运行状态。建议从 `README.md`、`server/main.go`、`web/package.json` 和相关测试进入，不能仅凭旧后端 README 执行命令。
- **历史与现状**：历史记录、旧快照及先前授权不能替代当前核实与当前授权。设计文档的实施记录不是现有服务状态；本次未核实任何实例是否运行。
- **记忆维护责任**：适用记忆建立后由主代理统一维护，只记录对后续任务有价值的状态、决策、风险和待办；没有实质进展不为留痕而重复写入。
- **记录边界**：稳定的规则写在本文件；随任务变化的进度与历史写入约定的记忆位置。不在本文件累积临时日志或部署流水账。

## 本项目的子代理任务划分

- **授权与可用性**：遵循上级协作规则及当前调度工具的授权边界；本次未启用子代理。后续委派前确认操作者允许、角色实际可用与工具权限，不假定允许启用子代理或更改其模型、权限与配置。
- **允许并行的工作**：可按授权划分只读的前端页面 / hooks 查找、后端路由 / 状态 / 测试查找与文档证据核对；实现任务仅在文件边界不相交、环境隔离且没有共享接口依赖时并行。
- **需统一协调的工作**：`server/main.go`、共享 types / app 状态、schema 与迁移、前后端 API 契约、锁文件、生成产物、版本与发布配置、项目指引及记忆由主代理协调。前端构建与 `ui` 后端构建存在先后依赖；部署、凭据和真实数据不得交由并行任务擅自操作。
- **委派前提**：明确目标、真实实现状态、输入输出、读写范围、已获授权和验收条件。只读角色保持只读，必要时从实际配置核实工具限制，不把任务说明当作技术沙箱。
- **交接内容**：说明完成情况、修改文件、验证证据、未完成事项及风险；不以子代理自述代替必要核验。

## 维护要求

- 项目结构、关键入口、依赖、数据边界或执行约束变化时，同步更新本文件。
- 只记录已核实的事实；未知内容标注“待核实”，不编造路径、命令、版本、结果或运行状态。
- 优先保持内容简明、稳定、可操作；避免复制长篇日志、临时任务流水账及任何秘密。
- 删除不适用于当前项目的模板条目，填写完毕后不应保留无意义的“待填写”占位项。

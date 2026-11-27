# OVH 项目记忆

状态更新：2026-11-27。先读 `AGENTS.md`；本文记录核实状态，不代替源码、授权或真实发布验收。

## 当前进度：上游合并（2026-11-27）

- 用户明确要求拉取 `https://github.com/gokele/ovh` 合并后提交并推送；覆盖此前停止拉取上游的决定。本次通过 URL 临时 fetch 上游 main，不添加 remote、不拉 TAG。合并源 `d61fd414cfc62eb2e82a26eff1bb8a97afc3260e`，共同祖先 `025ac9629db0f50dae3133175fa8b6107564ecb3`，本地起点 `2c030ca444facc35aa5bae9ea978a1aed5216b9c`。三方合并无冲突，保留双方历史；包含上游 `775a3f3`、`d61fd41` 两个新提交（上游 v0.4.39）。
- 上游新增用户名密码登录、同配置抢购合并调度、整单编辑、订单追踪及前端队列表格；x/crypto 仅改为直接依赖，版本未变。`VERSION` 遗留值不影响本项目日期-SHA 发版。自定义 `.forgejo/`、`scripts/`、`deploy/`、版本 handler 与 updater 均保留。
- 登录契约有变：旧 `X-API-Key` 退役，改为用户名密码及 `X-Auth-Token` 会话，设备 Bearer 保留；`API_SECRET_KEY` / `.api-secret` 只用于初始建号。管理员密码 bcrypt、会话哈希存 SQLite kv；`ADMIN_USERNAME` / `ADMIN_PASSWORD` 可首次预建，显式 RESET 会使会话失效。仅准备代码，没有启动或迁移真实数据库；升级前须确认旧客户端与登录方式。
- 本地适配：不接受上游首次启动明文密钥日志，改为提示数据目录 `.api-secret` 路径，双语 README、配置样例和 Compose 注释保持一致。修复既有 `/watch` 测试夹具清理：通过终止日志事件等待每个后台监控循环完成，之后再关闭数据库并删除临时目录，不改业务监控行为或削弱断言。
- 隔离验证：在临时导出源码、临时 HOME/TMP/data/cache/logs、清空业务环境中运行；Go 1.27.4、Node 26.13.1、npm 11.20.0（不同于发布候选 Go 1.26 / Node 22）。`npm ci`（0 漏洞）、`npm test`（49 项）、`npm run build`、`npx tsc -b --noEmit`、104 项项目 Python 回归通过。`gofmt -l`、`go vet ./...`、`go test -race -short ./...`、`CGO_ENABLED=0 go test -short ./...`、`CGO_ENABLED=0 go build -tags ui -trimpath` 通过；`/watch` 相关 race 测试连续 3 次通过。首次 race 全测暴露 TestWatchParsesArgs 临时目录删除与后台日志并发，修复后全测通过，不把失败隐藏为通过。Vite 仍有 settings-sections 无路由及大 chunk 警告。本次不重复六平台构建或真实发布；没有部署、同步、改 Secret 或共享 Runner。

## 概览与入口

- OVH 控制台：独服/Eco/VPS 库存监控、抢购队列、多账户、订单和服务管理；实际业务依赖 OVH。
- `server/`：Go 模块 `github.com/ovh-buy/server`，Go 1.26.0、Gin、sqlx、双 SQLite driver（CGO / 纯 Go）。`server/main.go` 装载配置、初始化密钥和数据库、注册路由并恢复后台任务。
- `web/`：React 18、TypeScript、Vite 7、TanStack Router/Query、中英 i18n。浏览器经 `/api` 进入后端 handler/app 状态，调用 OVH，结果持久化至 SQLite 并按配置通知。
- `server/internal/{db,config,secret,storage}/` 负责数据、配置、凭据与路径；`purchase/monitor/vps` 为关键业务链路；`handlers/version.go` 与 `updater/` 负责检查更新及安全替换。
- 前端构建生成 `server/web/`，Go `-tags ui` 嵌入；默认后端 19998、开发前端 19997；容器内部 20000、Compose 默认仅宿主回环绑定。实际实例、数据位置及服务状态未核实。
- 开发和安全规则见 `AGENTS.md`；业务说明见双语 README，离线性能和设计边界见 `docs/PERFORMANCE.md`、`docs/SNIPING-REDESIGN.md`。

## 已确认决定与仓库状态

- Forgejo 唯一 origin：`https://git.134333.xyz/eezd/ovh.git`，仓库公开；上游仅按用户当次明确要求临时 fetch/合并，保持 Forgejo 为唯一长期远端。切换 origin 时保留本地 HEAD/heads/tags/工作区，只清理原 origin 的过时远端跟踪引用。
- 本地不添加 GitHub remote/helper；Forgejo 网页交付独立 `Manual GitHub sync (OVH)` 入口，不随发布自动运行。目标沿用原 origin 的 `eezd/ovh`、GHCR `ghcr.io/eezd/ovh`，预期公开、默认 main/dev 及可达 TAG；2026-11-22 已真实同步验收 main 和可达版本 TAG（当时无 dev），每次同步仍须确认当前目标、公开历史范围与权限，不操作其他项目。
- 本地 main 以 `025ac9629db0f50dae3133175fa8b6107564ecb3` 为实施起点；用户已授权提交/推送、发布 Secret 和真实发布。`a92bcf95` 实现交付，`758dfffa` 修路由生成顺序，`94c1de4e` 修 Go 末尾空行，`559ff473c5be6ac05ec9ffba1325b5ca9ec184a8` 修容器测试的宿主依赖。首版 `20261122-559ff473` 已由网页任务 #4 / API run 51 成功发布并独立验收；前三次候选失败已定位修复，没有跳过检查。`RELEASE_TOKEN`、`MIRROR_TOKEN` 已配置；独立同步 #5 / API run 55 成功并于 2026-11-22 只读验收。没有部署、迁移或修改共享 Runner。
- 同步标签/匿名诊断修复已提交推送为 `2c030ca444facc35aa5bae9ea978a1aed5216b9c`，用户随后独立运行同步 #5 成功；当时两端 main 同为该 SHA。正式发布源仍为 `559ff473…`，不能把控制代码推送等同于新版本；本次上游合并不自动发布或同步。
- 正式版本使用所选提交 committer UTC 日期与 SHA 前 8 位：`YYYYMMDD-xxxxxxxx`，不是实际点击发布时间。根 `VERSION` 为遗留文件，不再参与新发布；本地构建默认 `dev`。

## 当前本地实现

- `.forgejo/workflows/release.yml`：仅网页手动，固定可信 main 控制树；输入 source_branch（main）及可选完整 SHA。`sync-github.yml` 同样仅手动、无输入，独立同步 GitHub/GHCR；两入口共享静态并发 `ovh-delivery`，不取消正在运行任务。
- `scripts/resolve-release.py` 冻结远端 SHA、分支头、控制 SHA 与 run 身份；`manual-release.py` 管理来源验证、构建、草稿、严格恢复、验收及完成标记；`release.py` 提供包/API 契约；`release-transport.py` 隔离本次 Git/Registry 认证、检查 OCI 原始字节摘要与 main 祖先 latest。
- `scripts/release-candidate.py`、`build-candidate.py`、`ci-check.sh` 和 `deploy/Dockerfile.release-candidate` 在无 Secret/宿主挂载/socket/共享 PID 的非 root 独立容器检查固定候选并构建六平台。
- 产物：Linux/macOS/Windows × amd64/arm64 六归档包 + 六裸二进制；`SHA256SUMS` 严格校验六归档、`checksums.txt` 校验六裸二进制，`build.json.packages` 为六归档。保留裸二进制是为了不扩大现有自更新的解包、替换与回滚安全契约。Forgejo 附件 API 直接读取完整数组，拒绝重复名/ID，不对忽略分页的接口循环翻页。
- `scripts/sync-github.py`：核对可信控制 SHA、本次 run/attempt、两端 owner/权限/目标可见性和 GitHub Actions 关闭后，临时 bare Git 普通快进同步已存在的 main/dev 与可达 TAG。只复制可信完成版本的六归档、SHA256SUMS、build.json 和原始标题/正文；OCI 双架构原摘要复制，不重建、不外推内部完成标记及自更新专用附件。两端以认证和独立 HOME/空 authfile 匿名验顶层与双子清单；新完成记录若声明 `image.tags`，同步会校验三标签映射并以两种身份读回来源可读架构标签，旧记录无 tags 时兼容且零回补，GHCR 不额外复制架构标签。匿名失败保留异常链并给出阶段、镜像引用和条件性的授权 Public 网页提示，不回显传输原文；版本失败不发布草稿或推进 latest，latest 写后失败则明确别名已写入、不自动回滚。重跑核对补缺，冲突停止，不强推/删除历史。
- `deploy/Dockerfile.release` 仅组装预编译 Linux 双架构镜像，复用根 Dockerfile 的 entrypoint 与数据环境语义；先发布 `<版本>-amd64`、`<版本>-arm64`，再以 `--multi-arch=index-only --preserve-digests` 发布 Forgejo 主版本索引及 latest，GHCR 仍为 `--all`。新 `build.json.image.tags` 记录三标签摘要；三标签预检/读回验证，恢复能识别仅有子标签的中断，替代构建成功且稳定身份复查后只删已证明归属的现存标签。旧完成记录零覆盖且不回补标签。版本镜像不可覆盖，latest 仅按 main 祖先推进，完成标记最后写读回，不全局 prune。
- Go 更新默认源改 Forgejo `/api/v1/repos/eezd/ovh/releases/latest`，保留 OVH_UPDATE_API 覆盖；日期SHA比较支持旧 semver 迁移、拒绝旧日期，同日不同 SHA 由更新源选目标而非哈希排序。
- Compose 镜像保持 `git.134333.xyz/eezd/ovh:latest`；卷、端口不变，上游更新认证环境为可选初始化密钥和 ADMIN_* 预建/重置账户配置，未修改真实运行配置。根 Dockerfile 以 VERSION 构建参数默认 dev；旧本地 GitHub 两工作流移除，未据此假定旧远端任务已停止。
- 发布契约与操作前置见 `docs/RELEASING.md`；双语 README、AGENTS 已同步。合并包含源码中的持久化行为变化，但没有操作真实数据、服务或共享 Runner 配置。

## 实际验证

- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s scripts/tests -q`：本轮 104 项通过（11.618 秒），临时 Git、合成 Token、模拟 API/Registry。新增同步标签缺失/错配/匿名拒绝零目标写入、无 tags 旧记录零回补、两架构子清单匿名拒绝、阶段/ref/包页/Public 提示与异常链、失败日志不含合成 Token、上传后保草稿/重跑原件不覆盖、两端 latest 匿名失败及写后阶段回归。保留干净检出先生成路由、发布三标签顺序/恢复归属、候选隔离、两手动入口/Secret 隔离、原件/冲突/补缺和 main 祖先 latest 等既有覆盖。输出中的 Published 是模拟日志，不是真实发布。
- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s /root/.pi/agent/skills/git-init/tests -q`：本轮当前 Skill 86 项模板测试通过（11.729 秒）；不是项目真实发布证据。
- `sh -n scripts/ci-check.sh`、Python AST、实际 YAML 手动触发/输入检查、新文件空白检查、`git diff --check` 通过；五个改动 Go 文件已 gofmt，复查无格式输出。无参考项目品牌/模板占位残留。
- 临时复制实际 version.go 的纯标准库比较函数及 version_test.go，关闭网络/模块后 `go test -race -v <临时 version.go> <临时 version_test.go>`：11 子用例通过；这不是完整 handlers/updater 集成验证。
- 历史本机离线全测因缺 Gin、go-ovh、sqlx 等缓存失败，报 `module lookup disabled by GOPROXY=off`，当时未下载依赖；随后已由隔离 Actions 候选补齐依赖并通过下列全套检查，不把 Actions 结果冒充本机通过。
- 发布前 Forgejo 17.0.2 只读 API 确认仓库公开、为空、Actions 开启且账户有 push 权限；当时分支/Secret/runs 均空。正确 `/user/actions/runners` 返回一个 `docker` 标签 idle Runner，仓库级和实例级列表为空。随后已按授权推送并设置发布 Secret，没有注册或修改 Runner。
- 真实 Actions #1（run 47）：94 项控制器回归和前端 49 项测试通过，类型检查在路由生成前运行，报 `Cannot find module './routeTree.gen'`。#2（run 49）通过 95 项控制器回归、前端 49 测试、构建及独立类型检查；Go 格式门禁发现 `server/internal/handlers/server_control_bootstate.go` 末尾多空行，最小修复仅删空行。#3（run 50）进一步通过 go vet，race 测试仅 updater 原有 `TestInContainerEnvFlag` 失败：把 Docker 自身文件标记当成裸机误判，其他所有包 race 测试通过；三次任务清理均成功。
- 新容器检测回归：清空业务环境、临时 HOME/TMP、关闭模块网络后 `go test -race -v server/internal/updater/container.go server/internal/updater/container_test.go` 通过；含 32 个文件系统/否定环境标记组合、正向环境标记和公开入口、更新提示契约。未跳过原检测规则，默认更新提示镜像也修为本库 Forgejo 镜像。
- 正式 Actions #4 / API run 51（https://git.134333.xyz/eezd/ovh/actions/runs/4）成功：95 项控制器回归、前端 49 测试/构建/类型检查、全后端格式/vet、`go test -race -short ./...`、`CGO_ENABLED=0 go test -short ./...`、六平台 UI 交叉编译和 Linux amd64 只读/无网络容器健康及版本冒烟均通过，精确清理步骤成功。候选 Go 1.26.0 / Node 22；macOS、Windows、ARM64 仅编译或镜像组装，不声称原生运行。
- 任务外独立只读验收：公开正式 Release id 35（https://git.134333.xyz/eezd/ovh/releases/tag/20261122-559ff473），17 附件含六归档、六裸二进制、两校验表、build.json、内部 packages.json 及最后上传的 release-complete.json。全部 12 载荷匿名下载 SHA-256/长度与清单一致；六归档内部二进制逐字节摘要等于对应裸附件、LICENSE 等于固定来源，ELF/PE/Mach-O 头确认目标 OS/架构。完成标记绑定精确 build.json 原字节 SHA-256 `69639f4249cff943a0c18274ab60c0b93f0f99ad2c6cd22ab0df2afa07e72343`，来源/control/分支头同为 `559ff473…`，API 与公开 Git 注解 TAG 均确认来源；Release latest 指向此版本。
- Registry 独立认证及全新 HOME/空 authfile 匿名验收通过：顶层索引 `sha256:156bcf2e35f2c75a669a42f1ab777c4ae27f09ea2470351e0a093b5d5c65caa1`；amd64 子清单 `sha256:f9c6c01df15302aa1a1430b695420c70ac722a23f580de32018796903f2f2470`；arm64 子清单 `sha256:11233a390146a9029b98b85edd1ef14adebcb5409d5341e44a78bda626c5833d`。逐字节核对主版本、双子清单、两可读架构标签及 latest；标签精确为版本、版本-amd64、版本-arm64、latest，无摘要命名的额外版本。详细本地无凭据验收摘要在 `/tmp/ovh-release-559ff473-verification.json`，非唯一事实来源。

## 待办与风险

1. Forgejo 首版已完成，发布源为固定 `559ff473c5be6ac05ec9ffba1325b5ca9ec184a8`。仅有 main，不自动创建 dev、改历史或触发额外版本；后续记忆提交不会自动构建。业务部署及共享 Runner 修改仍不在授权内。
2. 实际 Linux amd64 调度、Docker/Buildx、ARM64 镜像组装及构建工具网络已验证；未修改共享配置。正常完成与清理已实测，静态 `ovh-delivery` 的真实 A/B 排队、取消 A 后 B 自动恢复尚未专项实测，不能用回归测试或正常成功替代。
3. 2026-11-22 全链路只读验收确认同步 #5 / run 55 成功、104 项控制器回归与精确认证清理通过，GitHub Actions 关闭且无运行。GitHub `eezd/ovh` 正式 Release id 454313893 含准确 8 附件（六归档 + SUMS + build），标题正文及元数据原字节与 Forgejo 一致；实际两端六归档共 12 次匿名下载长度/摘要全匹配。GHCR 包 id 17153832 为 public，两端版本与 latest 索引及双子清单原字节摘要一致，Forgejo 可读架构标签匹配。两端 main/TAG 当时一致；无 dev、无 latest Git TAG。此为当时验收，不代表本次合并已同步；后续同步/公开设置须另行授权。首次或整包重建 GHCR 默认 private，仍按 `docs/RELEASING.md` 使用 classic PAT、人工授权 Public 和独立匿名验收。
4. 本次原生/容器运行仅 Linux amd64；其余平台交叉编译或镜像组装，不伪造运行结果。首次正式正文为 init；既有已完成版本及产物不能覆盖。
5. Forgejo Release latest API 与 OCI latest 的选择机制不同；发布 dev/历史版本须核对应用自动更新目标。本次不增加自定义更新目录。
6. 备份/恢复、真实业务部署及旧 GitHub 在途工作流仍待验收。独立 GitHub/GHCR 首次同步已验收，不代表本次上游合并已分发。不读取运行 .env/数据库或复用真实 Telegram；本地可达历史仅见根 .gitattributes，无 LFS 声明/指针，当前同步 USE_LFS=false。

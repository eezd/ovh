# OVH 项目记忆

状态更新：2026-11-22。先读 `AGENTS.md`；本文记录核实状态，不代替源码、授权或真实发布验收。

## 概览与入口

- OVH 控制台：独服/Eco/VPS 库存监控、抢购队列、多账户、订单和服务管理；实际业务依赖 OVH。
- `server/`：Go 模块 `github.com/ovh-buy/server`，Go 1.26.0、Gin、sqlx、双 SQLite driver（CGO / 纯 Go）。`server/main.go` 装载配置、初始化密钥和数据库、注册路由并恢复后台任务。
- `web/`：React 18、TypeScript、Vite 7、TanStack Router/Query、中英 i18n。浏览器经 `/api` 进入后端 handler/app 状态，调用 OVH，结果持久化至 SQLite 并按配置通知。
- `server/internal/{db,config,secret,storage}/` 负责数据、配置、凭据与路径；`purchase/monitor/vps` 为关键业务链路；`handlers/version.go` 与 `updater/` 负责检查更新及安全替换。
- 前端构建生成 `server/web/`，Go `-tags ui` 嵌入；默认后端 19998、开发前端 19997；容器内部 20000、Compose 默认仅宿主回环绑定。实际实例、数据位置及服务状态未核实。
- 开发和安全规则见 `AGENTS.md`；业务说明见双语 README，离线性能和设计边界见 `docs/PERFORMANCE.md`、`docs/SNIPING-REDESIGN.md`。

## 已确认决定与仓库状态

- 用户以现有本地代码为起点，不再拉取原上游。Forgejo 唯一 origin：`https://git.134333.xyz/eezd/ovh.git`，仓库已创建并读回确认公开；切换 origin 时保留了本地 HEAD/heads/tags/工作区，只清理原 origin 的过时远端跟踪引用。
- 本地不添加 GitHub remote/helper；Forgejo 网页交付独立 `Manual GitHub sync (OVH)` 入口，不随发布自动运行。目标沿用原 origin 的 `eezd/ovh`、GHCR `ghcr.io/eezd/ovh`，预期公开、默认 main/dev 及可达 TAG；这些是待执行配置，真实目标设置、公开历史范围与权限须在同步前确认，不操作其他项目。
- 本地分支 main，实施起点为 `025ac9629db0f50dae3133175fa8b6107564ecb3`。用户已授权提交/推送、发布 Secret 和真实发布；`a92bcf95`（完整实现）、`758dfffa`（路由生成顺序）和 `94c1de4e`（Go 格式末尾空行）已推送。`RELEASE_TOKEN` 已创建并读回名称，未配置 `MIRROR_TOKEN`。任务 #1/API47、#2/API49、#3/API50 均在候选检查失败并精确清理成功；第三次失败为原有容器检测测试假设运行在裸机，当前用标准库 fs.FS 隔离文件系统测试依赖，保留所有容器检测/自更新安全语义并补 32 个场景。待新提交完成真实发布；不包含业务部署或共享 Runner 修改。
- 正式版本使用所选提交 committer UTC 日期与 SHA 前 8 位：`YYYYMMDD-xxxxxxxx`，不是实际点击发布时间。根 `VERSION` 为遗留文件，不再参与新发布；本地构建默认 `dev`。

## 当前本地实现

- `.forgejo/workflows/release.yml`：仅网页手动，固定可信 main 控制树；输入 source_branch（main）及可选完整 SHA。`sync-github.yml` 同样仅手动、无输入，独立同步 GitHub/GHCR；两入口共享静态并发 `ovh-delivery`，不取消正在运行任务。
- `scripts/resolve-release.py` 冻结远端 SHA、分支头、控制 SHA 与 run 身份；`manual-release.py` 管理来源验证、构建、草稿、严格恢复、验收及完成标记；`release.py` 提供包/API 契约；`release-transport.py` 隔离本次 Git/Registry 认证、检查 OCI 原始字节摘要与 main 祖先 latest。
- `scripts/release-candidate.py`、`build-candidate.py`、`ci-check.sh` 和 `deploy/Dockerfile.release-candidate` 在无 Secret/宿主挂载/socket/共享 PID 的非 root 独立容器检查固定候选并构建六平台。
- 产物：Linux/macOS/Windows × amd64/arm64 六归档包 + 六裸二进制；`SHA256SUMS` 严格校验六归档、`checksums.txt` 校验六裸二进制，`build.json.packages` 为六归档。保留裸二进制是为了不扩大现有自更新的解包、替换与回滚安全契约。Forgejo 附件 API 直接读取完整数组，拒绝重复名/ID，不对忽略分页的接口循环翻页。
- `scripts/sync-github.py`：核对可信控制 SHA、本次 run/attempt、两端 owner/权限/目标可见性和 GitHub Actions 关闭后，临时 bare Git 普通快进同步已存在的 main/dev 与可达 TAG。只复制可信完成版本的六归档、SHA256SUMS、build.json 和原始标题/正文；OCI 双架构原摘要复制，不重建、不外推内部完成标记及自更新专用附件。两端以认证和独立 HOME/空 authfile 匿名验顶层与双子清单，失败不发布草稿或推进 latest；重跑核对补缺，冲突停止，不强推/删除历史。
- `deploy/Dockerfile.release` 仅组装预编译 Linux 双架构镜像，复用根 Dockerfile 的 entrypoint 与数据环境语义；先发布 `<版本>-amd64`、`<版本>-arm64`，再以 `--multi-arch=index-only --preserve-digests` 发布 Forgejo 主版本索引及 latest，GHCR 仍为 `--all`。新 `build.json.image.tags` 记录三标签摘要；三标签预检/读回验证，恢复能识别仅有子标签的中断，替代构建成功且稳定身份复查后只删已证明归属的现存标签。旧完成记录零覆盖且不回补标签。版本镜像不可覆盖，latest 仅按 main 祖先推进，完成标记最后写读回，不全局 prune。
- Go 更新默认源改 Forgejo `/api/v1/repos/eezd/ovh/releases/latest`，保留 OVH_UPDATE_API 覆盖；日期SHA比较支持旧 semver 迁移、拒绝旧日期，同日不同 SHA 由更新源选目标而非哈希排序。
- Compose 镜像改 `git.134333.xyz/eezd/ovh:latest`，未改卷、端口、密钥或运行配置。根 Dockerfile 以 VERSION 构建参数默认 dev；旧本地 GitHub 两工作流移除，未据此假定旧远端任务已停止。
- 发布契约与操作前置见 `docs/RELEASING.md`；双语 README、AGENTS 已同步。未改业务 schema、真实数据、服务或共享 Runner 配置。

## 实际验证

- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s scripts/tests -q`：95 项通过，临时 Git、合成 Token、模拟 API/Registry。新增干净检出先构建生成路由再独立类型检查的回归；覆盖可读架构标签先上传/三摘要验收、部分子标签恢复、陌生或变化标签拒删、旧 schema4/5 无架构标签零写复用，以及候选隔离、冻结来源、草稿/完成/恢复、两手动工作流共享并发/Secret 隔离、同步引用冲突/补缺、Actions 关闭门禁、控制 SHA、认证及独立匿名 OCI/双子清单、main 祖先 latest、六归档 SUMS 和完整附件列表契约；输出中的 Published 是模拟日志，不是真实发布。
- `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s /root/.pi/agent/skills/git-init/tests -q`：70 项模板测试通过（本轮重跑当前 Skill）；不是项目真实发布证据。
- `sh -n scripts/ci-check.sh`、Python AST、实际 YAML 手动触发/输入检查、新文件空白检查、`git diff --check` 通过；五个改动 Go 文件已 gofmt，复查无格式输出。无参考项目品牌/模板占位残留。
- 临时复制实际 version.go 的纯标准库比较函数及 version_test.go，关闭网络/模块后 `go test -race -v <临时 version.go> <临时 version_test.go>`：11 子用例通过；这不是完整 handlers/updater 集成验证。
- 完整 `go test -race -short ./...` 在清空业务环境、临时 HOME/数据目录、`GOPROXY=off GOSUMDB=off GOTOOLCHAIN=local` 下尝试失败：本机依赖缓存缺 Gin、go-ovh、sqlx 等，错误 `module lookup disabled by GOPROXY=off`。未下载依赖，不宣称后端全测通过。
- 发布前 Forgejo 17.0.2 只读 API 确认仓库公开、为空、Actions 开启且账户有 push 权限；当时分支/Secret/runs 均空。正确 `/user/actions/runners` 返回一个 `docker` 标签 idle Runner，仓库级和实例级列表为空。随后已按授权推送并设置发布 Secret，没有注册或修改 Runner。
- 真实 Actions #1（run 47）：94 项控制器回归和前端 49 项测试通过，类型检查在路由生成前运行，报 `Cannot find module './routeTree.gen'`。#2（run 49）通过 95 项控制器回归、前端 49 测试、构建及独立类型检查；Go 格式门禁发现 `server/internal/handlers/server_control_bootstate.go` 末尾多空行，最小修复仅删空行。#3（run 50）进一步通过 go vet，race 测试仅 updater 原有 `TestInContainerEnvFlag` 失败：把 Docker 自身文件标记当成裸机误判，其他所有包 race 测试通过；三次任务清理均成功。
- 新容器检测回归：清空业务环境、临时 HOME/TMP、关闭模块网络后 `go test -race -v server/internal/updater/container.go server/internal/updater/container_test.go` 通过；含 32 个文件系统/否定环境标记组合、正向环境标记和公开入口、更新提示契约。未跳过原检测规则，默认更新提示镜像也修为本库 Forgejo 镜像。
- Go 全包 race 通过、无 CGO 全测、六平台编译、容器冒烟及真正发布均尚未完成；不得把部分检查或存在代码当作完整执行成功。

## 待办与风险

1. 用户已授权本轮 commit/push、发布 Secret 和正式发布；将固定含本次实现的远端提交为发布来源，不能发布旧 HEAD。当前仅本地 main，不自动创建 dev 或合并历史。业务部署及共享 Runner 修改不在授权内。
2. 已通过正确用户级 API 确认 `docker` 标签 Runner 存在且 idle；此前 `/users/eezd/actions/runners` 404 是路径不适用，不代表没有 Runner。实际 Linux amd64 调度、Docker/Buildx/ARM64 构建能力和任务工具网络仍需真实 Actions 验证，不自行改共享配置。
3. GitHub 只读前置已确认 `eezd/ovh` 公开、默认 main、账户 eezd 有 push 权限，但 Actions 仍开启；GitHub/GHCR 同步暂缓，必须由用户关闭该库 Actions 或另行明确授权仅关闭该库后再执行。GHCR 目标包读取 404，不能据此区分未创建与权限问题。`RELEASE_TOKEN`、`MIRROR_TOKEN` Secret、两端 Git/API/Registry 实际写入及公开镜像匿名读取仍待真实任务验收；GHCR 首次私有时须用户网页公开后补缺，不自动修改可见性。
4. 完整 Go/前端检查需具备依赖的隔离环境；真实运行只支持声明已验证范围。流程预定 Linux amd64 原生/容器冒烟，其他五平台仅交叉编译，不伪造跨平台运行结果。
5. Forgejo Release latest API 与 OCI latest 的选择机制不同；发布 dev/历史版本须核对应用自动更新目标。本次不增加自定义更新目录。
6. 备份/恢复、实际部署、旧远端在途工作流均待核实；真实 Forgejo 发布、独立 GitHub/GHCR 同步及公开镜像匿名分发均未验收。不读取运行 .env/数据库或复用真实 Telegram 进行检查；本地可达历史仅见根 .gitattributes，无 LFS 声明/指针，当前同步 USE_LFS=false。

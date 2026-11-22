# Forgejo 手动发布与独立同步

本地唯一 `origin` 为 `https://git.134333.xyz/eezd/ovh.git`，仓库公开。不再拉取原上游；本地不添加 GitHub remote/helper，GitHub/GHCR 分发通过 Forgejo 侧独立的网页手动工作流执行，不自动随发布运行。

## 入口与前置条件

- 工作流：`.forgejo/workflows/release.yml`，Forgejo 网页 **Manual release (OVH)**。只允许 `workflow_dispatch`；普通 push、PR、tag 不执行检查、发布或部署。
- 控制代码固定为本次 run 的可信 `main` SHA。输入 `source_branch`（默认 `main`）及可选完整 40 位小写 `source_sha`；开始执行时一次解析远端分支，冻结来源 SHA 和分支头，指定 SHA 必须属于该分支历史。
- 必须先按授权将代码提交、推送至远端。未提交或未推送文件不属于发布来源。安装入口到可信 `main`、设置 Secret、触发发布、写入版本与部署分别需要授权。
- Actions Secret `RELEASE_TOKEN` 须具备本库 API、精确 HTTPS Git URL 和 Registry 的必要写权限；仅映射步骤级 `FORGEJO_RELEASE_TOKEN`，不得读取 Runner 宿主凭据。
- `runs-on: docker` 需要 Linux amd64 Docker Runner、可用 Docker daemon、Buildx，以及支持 Linux ARM64 镜像构建的 BuildKit 环境。工具安装只在任务容器；本流程不注册或修改共享 Runner。
- 发布需要访问 Forgejo、容器基础镜像、Docker 工具源、Go/npm 模块源和公共 checkout Action。Runner 标签、Secret、上传限制、Registry 权限及匿名可读性必须在真实运行前核实；本地模板测试不能证明这些能力。

## 版本与产物

版本为 **所选提交的 committer UTC 日期 `YYYYMMDD` + `-` + 前 8 位 SHA**，不是点击发布当天日期。同一 SHA 对应同一版本，不覆盖已完成版本。遗留根目录 `VERSION` 不再参与正式发布；本地 Go / 根 Dockerfile 构建默认 `dev`。

六平台为 Linux、macOS（`darwin`）、Windows × amd64/arm64：

- `ovh_<版本>_<系统>_<架构>.tar.gz`（Windows 为 `.zip`），各含 `ovh-server`（Windows 为 `.exe`）与 `LICENSE`。
- 保留六个 `ovh-server-<系统>-<架构>[.exe]` 裸二进制，兼容原有自更新下载、校验和替换逻辑。
- `SHA256SUMS` 严格覆盖六个归档包，与 `build.json.packages` 一致；`checksums.txt` 单独覆盖六个裸二进制。
- `packages.json` 为候选构建收据；`build.json` 记录来源/控制 SHA、冻结输入、run 身份、产物摘要、镜像摘要和实际验证范围。
- 镜像 `git.134333.xyz/eezd/ovh:<版本>` 仅由上述预编译 Linux 包组装，包含 `linux/amd64`、`linux/arm64`，不重新编译业务代码。先从同一已验收 OCI 归档上传可读 `<版本>-amd64`、`<版本>-arm64` 标签，再使用 `skopeo copy --multi-arch=index-only --preserve-digests` 仅发布主版本索引；`build.json.image.tags` 记录三标签各自摘要，读回交叉核对。Forgejo 端不使用递归 `--all` 制造摘要命名的子版本。
- `release-complete.json` 为最后上传且读回核实的完成标记。缺少标记的版本不代表完整验收。

`latest` **只作为 OCI 可变别名**，按 `main` 提交祖先关系选择最新已完成 main 版本；dev 和历史重跑不回退它，未知别名或分叉会停止。无 `latest` Git tag。

应用默认更新 API 为 `https://git.134333.xyz/api/v1/repos/eezd/ovh/releases/latest`，保留 `OVH_UPDATE_API` 显式覆盖。日期版本拒绝跨日降级；同日不同 SHA 不按哈希排序，而以更新源返回目标为准。Forgejo Release 的 latest API 与 OCI `:latest` 不是同一选择机制，发布非 main/历史版本时须核对应用更新目标；本次未额外实现自定义更新目录。

## 隔离与验收顺序

1. 可信控制树和固定候选分别用 `git archive` 导出。候选在独立非 root 容器内执行，无 Secret、宿主挂载、Docker socket 或共享 PID；只接收有总量/单文件上限的规定普通文件集。
2. 候选执行前端 `npm ci`、测试、类型检查和构建；后端格式检查、`go vet`、race/short 测试及无 CGO short 测试，然后以 `CGO_ENABLED=0` 交叉编译六平台带 UI 二进制。
3. 组装双架构 OCI；使用 Linux amd64 镜像、无网络、临时 tmpfs 数据和合成访问密钥，检查 `/api/version` 与 `/api/health`。不触碰真实账户、数据库、Telegram 或订单。
4. 全量构建通过后，写入有来源证明的 tag、草稿 Release 和附件，发布版本镜像；下载核对全部附件，同时以显式认证和独立 HOME/空 authfile 匿名检查顶层及两个子清单的原始字节 SHA256。
5. 所有验收通过后才转正式 Release，最后写入并读回完成标记，再维护 main 的镜像 `latest`。

交叉编译、原生运行、容器运行和模拟运行分开记录；当前流程原生/容器运行仅为 Linux amd64，不声称验证了其他平台运行，更不代表 OVH 真实购买成功。

## 失败与重跑

已完成版本仅验收复用，不覆盖附件或版本镜像；旧完成记录没有可读架构标签时不回补标签、不重写记录。未完成版本必须确认旧任务结束、tag/来源/control/run 身份匹配；同时盘点主版本和两架构标签，即使只有子镜像也不能误判为无残留。主版本可由旧镜像摘要证明归属，架构标签必须由 `build.json.image.tags` 对应摘要证明归属；陌生或变化的标签拒绝删除。替代全量构建成功且稳定身份再次一致后，只精确清理已证明归属且存在的标签及该草稿，再重建。下载次数和附件列表顺序不影响恢复，资产身份变化则拒绝清理。匿名或认证验收失败保持草稿，不写完成标记、不推进 latest；不自动重试不确定的远端写入。

并发组固定 `ovh-delivery`，`cancel-in-progress: false`。被平台取消的等待请求须人工重新运行。清理仅限当前 run/attempt 的 Docker 资源和临时认证，不执行全局 prune。

## 独立 GitHub / GHCR 同步

- 工作流 `.forgejo/workflows/sync-github.yml`：网页 **Manual GitHub sync (OVH)**，仅 `workflow_dispatch`、无自定义输入；固定可信 main SHA，与发布共享 `ovh-delivery` / `cancel-in-progress: false`，不嵌套 dispatch、不构建、不部署。
- 本地配置目标沿用原 origin 的 `eezd/ovh`，预期 GitHub 公开仓库及 `ghcr.io/eezd/ovh`；默认范围为已存在的 main/dev 及其历史可达 TAG。这里登记目标配置，已读取的远端状态与实际验收记录见 `MEMORY.md`；**首次执行前必须确认目标、公开历史范围与授权**，不将配置或旧查询结果视为本次已验收状态。不创建缺失的 dev、不推其他分支、不删除目标独有历史。
- `RELEASE_TOKEN` 仅在同步步骤映射 `FORGEJO_TOKEN`，`MIRROR_TOKEN` 仅在同步步骤映射 `GITHUB_TOKEN`。同一个 `MIRROR_TOKEN` 用于 GitHub API/Git 和 GHCR，须为 **personal access token (classic)**；GHCR 不支持以 fine-grained PAT 完成此 Registry 认证。按仓库可见性、工作流文件及包读写需要核实 `repo` / `workflow` / `write:packages` 等 scope，不默认全权限。还需核实读取 GitHub Actions 设置的权限。发布步骤不使用 GitHub Secret。
- 写入前核对令牌 owner、目标可见性/非归档状态/写权限与 **GitHub Actions 已关闭**。未关闭则零写入停止；流程不替用户关闭 Actions 或修改共享配置。凭据仅保存在本次 run/attempt 临时 HOME、精确 URL credential 文件和 Registry authfile，不读取宿主 Token/helper。
- 只同步带有可信 `release-complete.json` 证明的正式 Forgejo 版本：六归档包、`SHA256SUMS`、`build.json` 原字节及原始标题/正文；内部完成标记、`packages.json` 和自更新专用裸二进制/`checksums.txt` 不外推。缺少原始证据的历史正式版本报告为缺口，不重建冒充原件；普通非版本 TAG 仅限获准分支历史内。
- 先预检来源/目标摘要、引用和冲突；分支只允许普通快进，TAG/已存在附件/版本镜像不覆盖。镜像使用 `skopeo copy --all --preserve-digests` 原摘要复制 Linux 双架构，不重新构建。来源和目标均以认证、独立 HOME/空 authfile 匿名逐字节核对顶层及两个子清单。若来源完成记录声明 `build.json.image.tags`，须准确对应主版本及两架构摘要，并以两种身份读回来源的可读架构标签；缺失或错配在目标写入前失败。旧完成记录没有 `tags` 时继续兼容，不回补标签、不修改记录；GHCR 无须额外复制这些架构标签。
- GitHub Release 在附件和镜像验收后才由草稿转正式；认证或匿名验收失败保留已写草稿，不推进 latest，不伪装全链路成功。匿名失败提示实际阶段、镜像引用及适用的目标包入口，保留异常链但不输出传输原文。若 latest 写入后的匿名验收失败，会明确提示别名已指向目标摘要，不能误报为零写入，也不自动回滚。
- **GHCR 首次创建默认 private**，关联公开仓库或设置 OCI source 标签不自动公开包。整包删除后重建须重新确认可见性，不能复用旧公开结论；正常同名包的新版本不需要每次重新设置。若实际确认目标包为 private，获授权的管理员在 [eezd/ovh 包页面](https://github.com/users/eezd/packages/container/package/ovh)进入 **Package settings → Danger Zone → Change visibility → Public** 并确认；公开后不能改回 private，须先确认公开内容。随后手动重跑，只补缺并独立匿名验收，不删除重建包或重新编译。404/403 不能单独证明包为私有，应同时核查权限、网络及摘要冲突；流程不自动修改可见性，也不发送虚构的 REST `visibility=public` 参数。官方依据：[GHCR 认证及首次可见性](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)、[包可见性设置](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility)。
- 重跑只核对和补齐缺失项；同名冲突停止、不强推、不清空历史。两端 OCI `:latest` 仍只按最新已验收 main 祖先推进，dev/历史重跑不得回退，未知别名或分叉停止，无 `latest` Git TAG。Forgejo 主版本及 latest 只复制索引（`--multi-arch=index-only --preserve-digests`）；GHCR 版本及 latest 仍用 `--all --preserve-digests` 复制完整双架构。工具或 Registry 不支持 index-only 时明确失败，不回退到递归复制。
- 当前可达 Git 历史未发现 LFS 声明或指针，配置 `USE_LFS=false`；引入 LFS 后须同步核实该配置与对象传输范围。真实同步及 GHCR 匿名分发均未执行验收，不能因同步未运行就判定 Forgejo 发布受阻。

## 本地回归入口

```sh
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s scripts/tests -v
sh -n scripts/ci-check.sh
```

测试使用临时 Git、合成 Token、模拟 API/Registry，不发布真实版本。完整后端/前端检查在具备依赖的隔离环境按 `scripts/ci-check.sh` 执行，不应为检查直接启动业务服务。本机部署、迁移、启停服务不属于本流程。

旧 `.github/workflows/ci.yml` 和 `docker.yml` 已在本地移除；这不证明旧远端工作流或在途任务已停用。真实发布和匿名分发状态见 `MEMORY.md`，不能把文件存在写成发布成功。

# My Agent 开发进度与 AI 交接

**最后更新 2026-12-29（北京时间） · R-18 已通过本地检查。用户自行初始化私有包和发布镜像。旧公开包已删除，匿名拉取授权返回 403。**

任何接手本项目的 AI 都必须阅读并持续维护本文件。这里集中记录当前进度和下一步，技术决策见 [架构与工程规范](ARCHITECTURE.md)，运行命令见 [README](../README.md)，AI 操作规则见 [AGENTS.md](../AGENTS.md)。

## 现在从哪里接手

- **目标**　参考 nanobot 开发个人 AI 助手。用户通过终端和网页对话，助手能调用模型和工具、保存会话，最终以 Docker 镜像在 Linux 服务器上线并演练回退。用户的学习目标是亲自经历每一步工程迭代。
- **工作现场**　M4 [PR #23](https://github.com/djw123456789/my-agent/pull/23)、M5.1 [PR #24](https://github.com/djw123456789/my-agent/pull/24)、M5.2 [PR #25](https://github.com/djw123456789/my-agent/pull/25) 均已合入主干。本地 `main`、`origin/main` 与 GitHub `main` 均为 `187e41a`，与已审查的 `feat/image-release`（`97d3b79`）文件树一致。合并后的交接证据和追加日志留在本地，保留 12 月 22、23、25 日的原有日志差异。新机为 Ubuntu 26.04.1 LTS（resolute），x86_64，2 核，可用内存 3.0 GiB，根盘可用 41 GiB。用户反馈 Docker 已安装，Compose 版本及服务状态待核对。用户已手动触发 [Release image #2](https://github.com/djw123456789/my-agent/actions/runs/52293808476)，verify 成功，publish 失败。用户已确认 my-agent 包显示 Public。用户随后确认已删除该包。当前 `fix/ghcr-private-preflight` 基于 `187e41a`，本次提交包含私有发布修复及配套部署手册。
- **下一项任务**　核对 R-18 的 PR 检查和主干 CI。禁止重跑旧工作流。合并且主干 CI 通过后，由用户按[手册第 4 节](DEPLOY.md)先做只读验证，再单独初始化 `my-agent-private`。确认包为 Private 且权限检查成功后，由用户单独发布。

## 路线与验收

各行记录可核实的最远进度。代码存在、测试通过、审查通过、已合并、已上线分别记录。只有达到该模块验收条件才标为完成。

| 阶段 | 交付内容 | 当前状态与证据 |
| --- | --- | --- |
| M0 | Git、依赖锁、CI、PR 模板 | 基线已合并，PR #1，`37569c2`。远程主干保护待核实 |
| M1.1 | 服务启动、请求 ID、公开健康检查 | 已实现，健康检查相关测试 9 项通过 |
| M1.2 | 统一异常处理与脱敏 | PR #2、#3，异常测试 12 项通过 |
| M1.3 | 业务接口 Bearer 认证 | PR #4，认证测试 15 项通过；R-02 公开样例占位令牌拦截已通过 PR #15（`6d26543`）合并 |
| M1.4–M1.5 | 创建、列出会话 | PR #5 已合并，覆盖会话隔离和最近活动排序 |
| M1.6–M1.7 | 固定回复、消息历史、幂等与重试 | PR #5 已合并，会话与消息共 11 项测试通过 |
| M1.8 | CLI 健康检查、单次命令与交互聊天 | PR #6 已合并为 `6b8806f`；`./scripts/check.sh` 全部通过（backend 46 项、cli 9 项）；真实后端联调通过 |
| M1.9 | Web 客户端 | 第一小步健康检查页面已合并（PR #7，`1ab241f`）；第二小步令牌认证与会话列表已合并（PR #9，`87aeb6b`）；第三小步聊天界面与发送/历史恢复已合并（PR #11，`86e48b0`）：全屏两栏、时间分组会话栏、历史、幂等重试与迟到回复隔离；frontend 35 项测试通过，真实浏览器验证发送、切换、刷新恢复、失败重试与 502/健康恢复；专属狐狸 Logo 已合并（PR #13，`5f43302`）：令牌页、侧栏、状态页、空态与 favicon，frontend 38 项测试通过，真实浏览器验证展示与重试恢复流程；R-07 失败消息编辑与放弃、R-08 延迟历史覆盖防护、R-09 会话列表并发竞态防护已通过 PR #15（`6d26543`）合并（frontend 44 项测试通过） |
| M1.10 | 轻量 Playwright | 已通过 PR #17 合并为 `cc856df`：单浏览器（系统 Chrome，可用 `PLAYWRIGHT_CHANNEL` 覆盖）、1 worker，单个 `chat.spec.ts` 覆盖登录与创建会话、发送与刷新后重新认证恢复历史、422 失败后重新编辑、504 失败后重试幂等；三项 CI（`PR Title`、`Backend Checks`、`E2E Checks`）全部通过，`npm --prefix frontend run test:e2e` 4 项通过 |
| 前端 Hooks 重构 | 拆分 App 状态与副作用 | 已通过 PR #19 合并为 `87e8775`：三项 CI（`PR Title`、`Backend Checks`、`E2E Checks`）全部通过，新增 `frontend/src/hooks/` 下 6 个模块与 2 个测试文件（新增 10 项），`App.tsx` 由 751 行降至 102 行；frontend 54 项与 E2E 4 项通过；远端与本地 `refactor/web-hooks` 分支已清理 |
| M2 | 真实模型 | 已通过 PR #21 合并为 `cddebe8`：三项 CI（`PR Title`、`Backend Checks`、`E2E Checks`）全部通过，backend 58 项、cli 9 项、frontend 54 项、Playwright E2E 4 项通过；单次真实 `deepseek-flash` 联调 200 OK（`req_66050a4a7217496a`，`total_tokens=76`，历史与日志脱敏核对通过） |
| M3 | LangGraph 工具调用 | 12 项离线测试通过，R-10 与 R-11 已修复，用户验收通过。PR #22 三项 CI 通过，已合入 main（`7a4650e`），线上模型未验证 |
| M4 | SQLite 持久化 | 用户亲测通过，R-13、R-14 已修复，SQLite 专项 15 项通过。PR #23 三项 CI 通过，已合入 main（`de0d479`） |
| M5 | Docker 与服务器上线 | M5.1 已合并为 `fe469e9`。M5.2 用户亲测本地演练通过，R-16、R-17 修复后 182 项回归通过。PR #25 已合并为 `187e41a`，主干 CI 和 AMD64 仅验证通过。新机平台已确认，用户反馈已安装 Docker，旧公开包已删除，R-18 本地修复待合并与远端验证，未部署或回退 |

## M5.3 首次服务器部署准备

**目标与边界**　用户自行完成首次发布和部署。沿用 [架构规范](ARCHITECTURE.md) 的回环端口、SSH 隧道、单实例、按摘要部署和持久卷。优先验证固定回复，再接真实模型。2 核 4 GB 是用户报告的租用规格，旧机的内存截图不代表新机状态。

**用户实测（2026-12-28）**　新机为 Ubuntu 26.04.1 LTS（resolute），root，x86_64，2 核。系统可见内存 3.5 GiB、可用 3.0 GiB，Swap 4 GiB 未使用，根分区剩余 41 GiB，8000 未监听。初查时未找到 docker 命令。GHCR 的 HEAD 请求返回 405，未带密钥的 DeepSeek 请求返回 401。两端已有 HTTPS 响应，尚未验证仓库 GET、私有镜像拉取或模型鉴权。

**首发前复核（2026-12-28）**　用户随后反馈 Docker 已装好。GitHub main 仍为 `187e41a`，主干 CI #51948901330 成功。该提交 AMD64 仅验证 #51949026318 的 verify 成功、publish 跳过，不代表镜像已发布。包可见性、权限和正式发布结果待用户核实。

**首次发布排查（2026-12-29）**　用户于 12 月 28 日触发 [publish 作业](https://github.com/djw123456789/my-agent/actions/runs/52293808476/job/161723702716)。登录、推送提交标签和回拉重建均成功（`req_16ad01f4295b4bd3`）。第二次检查包可见性时终止。匿名 HEAD 和 GET 查询 `sha-187e41ada81db580b4d4bc6eca7aadbe0a5241b5` 清单均为 200，摘要 `sha256:81223239bdf85bbc8cb900b5e1ac2f78c4ef4a75b49ac870bcad89b03b48831f` 与日志一致，仅用于排查。版本标签 `v0.1.0` 均为 404。匿名包元数据接口返回 403，无法判定可见性变更时间和原因。未下载镜像层，未修改远端。

**R-18 本地复测（2026-12-29）**　用户确认删除旧包，AI 只读复核旧包匿名 pull 授权由 200 变为 403。无法收回既有副本。原脚本错误放行 404 的测试先失败，修复后基础检查通过（后端 93、脚本 30、CLI 9、前端 54，共 186 项）。验证 8 组分支和输入组合、工作流语法、文档命令与链接。Docker 离线导出的 AMD64 占位镜像只含空目录，未上传。GitHub 和 GHCR 交互使用模拟测试，实际权限、可见性及正式发布待用户验收。

**验收顺序**　新工作流合并后，选 main、v0.1.0、linux/amd64。两项不选只验证，两项同时勾选应在 verify 失败。单选初始化时只允许推送 privacy-check，publish 跳过。若公开、元数据异常或匿名能读取，立即停止。确认私有后单选发布，核对回拉摘要与两个业务标签。

**手册复测（2026-12-28）**　原系统检查拒绝 Ubuntu 26.04。核对 Docker 官方支持列表和 resolute 软件源后加入该版本。手册 17 段 Bash 语法通过，本地模拟验证了 26.04 和 24.04 仓库配置、4 种软件冲突拦截和未知系统拒绝。未实际在 Ubuntu 上运行安装。

**AI 核对与演练（2026-12-28）**　核对 GitHub main、主干 CI、仅验证工作流和 Compose 文件。手册 16 个 Bash 代码块通过语法检查。模拟登录与拉取时，标签、其他仓库和裸镜像 ID 均被拒绝。Mac 上用现有 ARM64 镜像 `my-agent:m5-local`、随机回环端口、临时项目和卷演练。健康接口返回 0.1.0，未认证请求 401。两组会话分别重建并幂等重放成功（`req_a4f58330830e4c85`、`req_2015eb51d89647dc`）。SQLite 在线备份在隔离库通过完整性检查，读取 4 条消息。使用占位测试密钥仅验证模型模式启动和恢复 fixed，真实模型调用 0 次。已清理本轮临时资源。未在新机执行安装、SSH 或私有仓库拉取，未在独立服务上恢复线上备份。

**用户验收（待实操）**　见[手册第 7–10 节](DEPLOY.md)。通过隧道用个人令牌进入网页，验证错误令牌被拒、两次对话隔离、强制重建后原历史仍在、终端可用、备份可读。按需切换真实模型并确认 R1–R3。故障时查看 agent 日志，用原卷恢复固定模式。第二版和跨版本回退 R4 另行验收。

## M5.2 镜像发布

**开发基线**　M5.2 从 `fe469e9` 开始，[当时的主干 CI](https://github.com/djw123456789/my-agent/actions/runs/51894107158) 基础检查、浏览器端到端、镜像检查均通过。当时没有 `v*` Git 标签，前后端版本均为 `0.1.0`。[普通 CI](../.github/workflows/ci.yml) 只构建和测试。本机 `my-agent:m5-local` 是修订值为 `local` 的 ARM64 镜像。Git 标签、镜像标签和仓库摘要是三个独立的记录。

**发布流程**　[手动工作流](../.github/workflows/release.yml) 与 [发布脚本](../scripts/release_image.py) 的原版本已合并，以下包含 R-18 本地修复。仓库暂按个人账号下的私有 GHCR 设计，版本与应用一致。本机已分别验证两种架构。每次发行仅选择一种平台，新机采用 `linux/amd64`，包可见性与正式发布结果仍待用户核对。

1. 在 GitHub Actions 由维护者手动选择 `main`、发行版本和平台（默认 `linux/amd64`，可选 `linux/arm64`），默认只验证。[手动触发](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch) 后锁定完整提交号，检查该提交在主干的 CI 结果及版本一致性。PR、普通推送、非主干或未通过检查的提交不发布。
2. 复用 [Dockerfile](../Dockerfile) 与 [镜像检查脚本](../scripts/check_image.py)，按目标架构构建一次，写入来源、提交和版本。核对架构和修订标签，使用临时配置、固定回复和独立卷验证页面、鉴权、容器重建、历史与重放。任一检查失败即停止。
3. 新目标为 `ghcr.io/djw123456789/my-agent-private`。初始化仅在元数据 404 时允许发送内联空白镜像，随后必须得到 private、授权可读和匿名被拒的结果。正式发布遇到 404 即停止。保留占位标签，已占用的版本禁止覆盖。
4. 按提交标签的[清单摘要回拉](https://docs.docker.com/reference/cli/docker/image/pull/#pull-an-image-by-digest-immutable-identifier)，核对镜像 ID、标签和平台，重新验证服务版本、重建及重放。复核包可见性、提交摘要未变且版本仍空闲后，才写版本标签，并确认两标签均指向已复验的摘要。中断后只允许同一构建复验通过再补写版本。记录已写引用与复验结论，失败时不得部署。工作流按仓库串行运行，外部写入仍可能发生在检查与推送之间，禁止并行手改同名标签。
5. Linux 服务器部署、持久卷、备份和跨版本回退另行验收。2026-12-28 用户在新机确认架构为 x86_64，发行平台选 `linux/amd64`。

**AI 首轮验收（2026-12-26）**　测试先确认缺少发布模块及运行版本校验，再实现流程。[脚本单测](../scripts/test_release_image.py) 已加入 `./scripts/check.sh`。基础检查、构建及 Playwright 均通过，后端 93、交付脚本 18、CLI 9、前端 54、E2E 4，共 178 项。actionlint 1.7.12 检查两个工作流通过。用真实主干 CI 记录 #51894107158 测试通过，失败记录、错误版本和缺令牌的发布入口均被拦截。

- 在 Mac 上用两组独立的本机临时仓库路径验证同一个候选版本。每组两个标签的清单摘要一致，按摘要回拉后应用版本、鉴权、历史和重放正常，再次写入相同标签被拒绝。AMD64 复验请求 `req_22a8fdfeb63744fa`，ARM64 复验请求 `req_2d4ce92c707141b1`。Apple Silicon 环境的 Docker 守护进程与宿主回环口分离，本次在虚拟机内做了临时回环转发。
- 故意要求镜像返回 `0.2.0` 时检查失败并移除临时卷，恢复 `0.1.0` 后成功（`req_151895db02ad4063`）。已清理本次测试容器、镜像标签和卷，原 `my-agent:m5-local` 保留。真实模型调用 0 次。
- **验证边界**　实际标签写入只发生在回环测试仓库。包可见性由离线样本验证。匿名 GitHub API 限流后，正式发布改为用短期令牌检查可见性，不向镜像检查子进程传递该令牌。首轮仅执行本地演练。后续线上只验证，未验证 GHCR 写入权限或创建 Git 标签。404 只能说明接口未列出同名包，首发前需核对包设置。本机清单摘要不可当作服务器部署引用。

**用户验收（2026-12-26）**　用户明确反馈 M5.2 本地发布演练已亲测通过。下述复审修复由 AI 复测，用户尚未单独复测新增场景。

**AI 复审与复测（2026-12-26）**　旧流程新增 4 项故障用例均失败。调整版本写入时机和中断恢复后，`./scripts/check.sh` 与 `npm --prefix frontend run test:e2e` 通过，后端 93、脚本 22、CLI 9、前端 54、E2E 4，共 182 项。ARM64 回环仓库故意使用错误服务版本，确认失败后只存在提交标签。恢复正确版本后重试按原摘要回拉、重建及重放成功（`req_05888851ae1e4d79`），只补写版本，第三次发布被拒。可见性使用离线样本，已清理临时仓库、镜像、容器和卷，未调用真实模型。

**远端验收（2026-12-26）**　[PR #25](https://github.com/djw123456789/my-agent/pull/25) 的[四项 CI](https://github.com/djw123456789/my-agent/actions/runs/51948760954) 全部通过，无待处理审查意见。头提交 `97d3b79` 已 squash 合并为 `187e41a`，文件树一致。[主干 CI](https://github.com/djw123456789/my-agent/actions/runs/51948901330) 基础、E2E、镜像三项通过，PR 标题检查按条件跳过。

- 从 `main` 手动触发 [Release image #51949026318](https://github.com/djw123456789/my-agent/actions/runs/51949026318)，输入 `v0.1.0`、`linux/amd64`、`publish=false`。verify 成功，publish 跳过。[验证日志](https://github.com/djw123456789/my-agent/actions/runs/51949026318/job/160616521913) 确认对应主干 CI 和构建均为 `187e41ada81db580b4d4bc6eca7aadbe0a5241b5`。首页、资源、健康检查、401、重建后两条历史和幂等重放通过（`req_f63f5b7b6fea4d13`）。
- 此次运行只生成运行机本地镜像 ID，没有 GHCR 部署摘要。未验证正式推送、真实服务器架构、备份或回退。仅验证成功不代表已发布。

<a id="M52-check">
### M5.2 亲手验收（原流程用户验收通过，新增故障场景待用户复测）

1. 从仓库根目录打开一个终端，准备 Python 3.12+ 和已启动的 Docker Desktop（Buildx、Compose）。本地演练不需要登录 GHCR 或真实模型密钥。运行 `python3 -B -m unittest discover -s scripts -p 'test_*.py' -v`，预期 22 项 `OK`。 单独复测本轮修复可运行 `python3 -B -m unittest discover -s scripts -p 'test_release_image.py' -k failed_smoke -k concurrent_version -k changed_commit_tag -k different_build -v`。预期 4 项通过，覆盖复验失败后重试、版本被占用、提交标签变化和不同构建，模拟仓库不发生网络写入。
2. 先试错误版本。下列命令应在构建前提示「输入版本与前后端项目版本不一致」，不创建容器或上传数据。

   ```bash
   sha=$(git rev-parse HEAD)
   platform=linux/amd64
   python3 scripts/release_image.py build v0.2.0 --repository djw123456789/my-agent --revision "$sha" --platform "$platform"
   ```

3. 同一终端运行正确版本。预期看到首页、资源、健康检查和 401 通过，重建后历史两条、幂等重放通过，最后输出本地镜像 ID。选 ARM64 时从第 2 步改为 `platform=linux/arm64`。

   ```bash
   python3 scripts/release_image.py build v0.1.0 --repository djw123456789/my-agent --revision "$sha" --platform "$platform"
   image="my-agent:candidate-$sha-${platform#linux/}"
   docker image inspect "$image" --format '{{.Os}}/{{.Architecture}} {{json .Config.Labels}}'
   ```

4. 检查输出包含所选平台、`v0.1.0` 和同一完整提交 SHA。可用 `DOCKER_DEFAULT_PLATFORM="$platform" python3 scripts/check_image.py "$image" --expected-version 0.2.0` 复现运行版本不符，再换成 `0.1.0` 复测。错误时查看终端自动打印的容器日志，仅反馈步骤和脱敏请求 ID。脚本自动移除测试容器和卷，确认候选镜像为本次所建后可用 `docker image rm "$image"` 清理。
5. **远端复核**　打开 [仅验证运行](https://github.com/djw123456789/my-agent/actions/runs/51949026318)，确认 verify 成功、publish 跳过。展开 verify 中的 `Build and verify without publishing`，核对版本、平台、重建和重放结果。验证新版时不要重跑旧记录，在 Actions → Release image → Run workflow 选 `main`，版本填 `v0.1.0`，平台选 `linux/amd64`，初始化和发布均不勾选。若主干已更新，先核对新提交的应用版本和主干 CI。

## M5.1 本地容器交付

[Dockerfile](../Dockerfile) 以 Node 22、uv 和 Python 3.12 分阶段构建，FastAPI 同源提供首页、图标、静态资源和 API。未配置 MY_AGENT_WEB_DIST 时保留 Vite 开发方式。[Compose](../compose.yaml) 使用单 worker、只读根文件系统、本机回环地址和独立 SQLite 卷。新增 Image Checks，仅构建和验证，未配置发布。

**AI 验证**　新增页面测试最初 2 项失败、1 项通过，接入后 3 项通过。全量检查通过，后端 81、CLI 9、前端 54、Playwright 4 项。构建 my-agent:m5-local，运行 [镜像检查](../scripts/check_image.py)，容器重建后命中同 ID 重放，历史 2 条（req_c0bab95bf8964766）。另用真实 CLI 和 Chrome 访问容器，分别发送一条消息，重建后恢复 4 条，页面异常 0，运行 UID 10001。临时卷、测试容器和 E2E 报告已清理。固定回复模式，真实模型调用 0 次。同镜像重建不覆盖跨版本回退。

**用户验收**　2026-12-26 用户确认 M5.1 原功能亲测通过。R-15 修复由 AI 复测，尚无单独的用户复测反馈。

**复审复测**　原先缺少首页引用的脚本时，首页 200、脚本 404。新增 5 项异常测试先失败，修复后页面专项 8 项通过。`./scripts/check.sh` 和 Playwright 通过，后端 93、CLI 9、前端 54、E2E 4 项。重建 `my-agent:m5-local` 后镜像检查通过（`req_72c1a3738b01445d`），Chrome 与 CLI 联调重建后各可见四条历史，页面异常 0、UID 10001。已清理一次性卷、容器和 E2E 报告，未调用真实模型。

**合并复核**　在无网络的只读容器内，用临时副本分别移走实际 JS 和 CSS。两次启动都在创建数据库前停止，还原文件后启动成功。远端 [PR 检查](https://github.com/djw123456789/my-agent/actions/runs/51893943077) 的镜像重建及重放成功（`req_bb5767475a5c4815`）。[主干检查](https://github.com/djw123456789/my-agent/actions/runs/51894107158) 通过，PR 标题检查仅适用于 PR 事件。

<a id="M5-check"></a>
### M5.1 亲手验收（原功能用户验收通过）

在 Docker Desktop 已运行的 Mac 上使用一个终端，从仓库根目录操作。要求 Docker Compose v2 及以上、Python 3 和 openssl。使用临时令牌、固定回复和独立测试卷，不读取日常会话、不调用真实模型。首次构建需要联网。

1. 运行以下命令，预期镜像检查报告首页、资源、健康检查、401、重建、两条历史和幂等重放通过。脚本自动移除它创建的容器和卷。

   ```bash
   docker build -t my-agent:m5-local .
   python3 scripts/check_image.py my-agent:m5-local
   ```

   复测 R-15 时在根目录运行 `uv --directory backend run --locked pytest tests/test_web_dist.py -v`。应有 8 项通过。临时目录模拟缺入口、脚本、样式、空脚本及资源路径越界，必须在建库前拒绝启动。恢复完整资源后首页、脚本、样式、健康检查和 API 正常。测试不改动实际构建目录。

2. 在同一终端创建独立的手动验收环境。看到 Healthy 后，最后一行打印本次临时令牌。

   ```bash
   export COMPOSE_PROJECT_NAME="m5-demo-$(openssl rand -hex 5)"
   export MY_AGENT_IMAGE=my-agent:m5-local MY_AGENT_PORT=18147
   export MY_AGENT_ENV_FILE="$(mktemp)"
   token=$(openssl rand -hex 24)
   printf 'MY_AGENT_RESPONDER_MODE=fixed\nMY_AGENT_ACCESS_TOKEN=%s\n' "$token" > "$MY_AGENT_ENV_FILE"
   docker compose up -d --wait --pull never
   echo "$token"
   ```

3. 打开 http://127.0.0.1:18147 ，先输入错误令牌，预期显示 401 或未授权提示。改用上一步令牌，点击「进入会话」，点击「开启新对话」，发送「容器重建验证」，应收到第 1 条固定回复。
4. 执行 `docker compose up -d --force-recreate --wait --pull never`。刷新网页并重新输入同一令牌，应恢复一问一答；继续发送「继续」，应收到第 2 条固定回复。端口占用时将 MY_AGENT_PORT 换为空闲端口，重新执行启动命令并访问对应端口。
5. 故障时运行 `docker compose ps` 和 `docker compose logs --tail 40 agent`，反馈步骤、预期、实际及脱敏请求 ID，勿公开临时令牌。只在本次随机测试项目所在的终端执行以下清理，日常服务停机请用 `docker compose down` 保留数据卷。

   ```bash
   if [[ "$COMPOSE_PROJECT_NAME" == m5-demo-* ]]; then
     docker compose down --volumes && rm -i "$MY_AGENT_ENV_FILE"
   fi
   unset COMPOSE_PROJECT_NAME MY_AGENT_IMAGE MY_AGENT_PORT MY_AGENT_ENV_FILE token
   ```

## M4 已确认方案与实现

**目标**　单用户、单进程下，重启服务后 CLI 与网页仍可读取原会话。同一会话同一消息 ID 的已完成请求重放原结果，不重复写入或调用模型。保留 HTTP 契约、原有错误码和内存存储测试替身。

1. **初始化**　在应用工厂注入实现 `ConversationStore` 的 SQLite 存储。使用 Python 标准库 `sqlite3` 和版本化 SQL，数据库路径由 `MY_AGENT_DB_PATH` 指定，默认放在 backend/data 下并排除出版本管理。测试使用独立临时库。启动校验版本，已有库升级前备份并验证恢复，迁移失败则停止启动，避免误用空库。
2. **登记与重放**　会话、轮次和消息分表。短事务内检查会话、消息 ID 与正文，联合唯一约束防重复，部分唯一索引限制每个会话最多一条 running 轮次。已完成则重放，同 ID 改文拒绝，执行中按现有冲突语义返回，失败或中断允许同 ID 同正文显式重试。
3. **执行与提交**　读取已完成历史后释放事务，再调用模型与工具。成功时原子写入两条有序消息、标题、活动时间和完成状态。用关联表按轮次、请求和工具调用 ID 保存工具执行摘要，避免原始参数进入日志或公开消息。失败回滚并条件释放运行态，防止覆盖已提交结果。
4. **重启与恢复**　单实例启动时将遗留 running 标记为 interrupted，不自动重发。已提交结果可重放，提交前中断的外部调用可能在显式重试时再次发生。现有内存会话不自动迁移。
5. **测试先行**　先做存储协议和重开同一临时库的失败测试，再验证跨进程重启、同 ID 重放及改文拒绝、会话并发隔离、写入故障回滚、工具摘要和迁移恢复。最后用 fixed 模式从 CLI 和网页复测，运行全量检查及 E2E。本轮未对用户日常数据库执行迁移。

**开工前核对（2026-12-23）**　应用工厂已支持注入存储，聊天服务在回复前后分别登记、提交轮次。默认存储仍为内存。切换默认实现前需隔离 pytest 与 Playwright 的数据库路径，避免测试读取或污染日常会话。工具回传目前只产生文本和日志，需单独收集脱敏执行摘要。

**实现和证据（2026-12-23）**　M4.1 [建库与升级](../backend/app/chat/database.py) 使用 001 会话和 002 工具两版 SQL。M4.2–3 [SQLite 存储](../backend/app/chat/sqlite_store.py) 已作为默认实现。M4.4 用请求上下文收集工具摘要，按请求分开记录失败与重试。仅支持单进程，数据库和备份含明文对话。进程中断前尚未提交的工具摘要不会恢复。

**AI 已验收**　[SQLite 专项测试](../backend/tests/test_sqlite_store.py) 起初重开服务返回 404；实现后重放返回原请求 ID，未重复调用回复器。固定回复真实联调中，CLI 创建并发送第一条，Chrome 发送第二条，重启后网页重新登录恢复 4 条消息。CLI 同 ID 重放仍为 req_f23e85b4afdf416a，改文返回 INPUT_INVALID，临时库共 1 个会话、2 个轮次、4 条消息。全量脚本和 Playwright 通过，未调用真实模型，临时库及浏览器报告已清理。

**用户验收**　2026-12-26 用户确认 M4 原功能亲测通过。以下复审修复由 AI 复测，尚无单独的用户复测反馈。

**复审复测**　在不含容器文件的独立副本执行 `./scripts/check.sh` 和 `npm --prefix frontend run test:e2e`，后端 85、CLI 9、前端 54、E2E 4 项通过。首次全量检查发现已完成轮次的日志回归，恢复原提示并将迟到请求分开记录后通过。

<a id="M4-check"></a>
### M4 亲手验收（原功能用户验收通过）

本机使用两个终端，从仓库根目录开始。只使用临时库与固定回复，不需要真实模型密钥。若尚未安装依赖，先在根目录运行 `./scripts/check.sh`。

1. 在终端 A 创建私有临时目录并启动后端。记下打印的临时令牌，勿发到聊天中。预期看到 SQLite 初始化完成、版本 2，服务监听 18147。

   ```bash
   export MY_AGENT_RESPONDER_MODE=fixed
   export MY_AGENT_ACCESS_TOKEN=$(openssl rand -hex 24)
   export MY_AGENT_DB_PATH="$(mktemp -d)/m4.sqlite3"
   echo "$MY_AGENT_ACCESS_TOKEN"
   start_m4() {
     (cd backend && .venv/bin/python -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port 18147)
   }
   start_m4
   ```

2. 在终端 B 运行下面命令，遇到 read 时粘贴临时令牌并按回车。将 read 单独执行，避免把后续脚本当成令牌。预期收到第 1 条固定回复。

   ```bash
   read -s MY_AGENT_ACCESS_TOKEN
   ```

   ```bash
   export MY_AGENT_ACCESS_TOKEN
   m4cli() { cli/.venv/bin/my-agent --base-url http://127.0.0.1:18147 "$@"; }
   cid=$(m4cli new --title M4验收)
   m4cli send "$cid" "重启验证" --client-message-id m4_1
   ```

3. 在 A 按 Ctrl+C，等进程退出后只运行 `start_m4`。在 B 执行以下命令。列表应有 M4验收，重放返回原请求 ID；同 ID 改文报 INPUT_INVALID，首次历史仍只有一问一答。换新 ID 后应收到第 2 条回复，历史变为四条。

   ```bash
   m4cli list
   m4cli send "$cid" "重启验证" --client-message-id m4_1
   m4cli send "$cid" "改文" --client-message-id m4_1
   m4cli history "$cid"
   m4cli send "$cid" "改文" --client-message-id m4_2
   m4cli history "$cid"
   ```

4. 可在 B 运行 `MY_AGENT_API_PROXY_TARGET=http://127.0.0.1:18147 npm --prefix frontend run dev -- --host 127.0.0.1 --port 15178 --strictPort`。打开 http://127.0.0.1:15178，输入临时令牌，点击“进入会话”，选择“M4验收”，应看到相同的四条消息。Ctrl+C 停止网页服务。
5. 根目录运行 `(cd backend && .venv/bin/python -m pytest tests/test_sqlite_store.py -v)`，预期 15 项通过。工具摘要写入故障时首次 500、历史为空，移除故障后同 ID 重试 200。
   - 只复测本次修复可运行 `(cd backend && .venv/bin/python -m pytest tests/test_sqlite_store.py -k "database_unlock or late_failure or incomplete_schema or deferred_tool" -v)`，应为 7 项通过。使用临时库自动加读锁或写锁，提交失败返回 500，解锁后无须重启，重试返回 200、重放不重复写入，迟到的清理不影响新轮次。缺表、列或互斥索引时应拒绝启动，原轮次不被改写。只观察加锁与解锁可运行 `(cd backend && .venv/bin/python -m pytest tests/test_sqlite_store.py -k database_unlock -v --log-cli-level=INFO)`。预期 2 项通过，日志先出现「轮次释放延迟」和 500，解锁后出现「轮次释放复核完成」和 200。
6. 终端 A 按 Ctrl+C 停服，确认路径为本次新建的临时库后运行 `rm -i "$MY_AGENT_DB_PATH"` 并确认，再运行 `rmdir "$(dirname "$MY_AGENT_DB_PATH")"`。关闭两个终端。异常时提供步骤、预期、实际和 A 中的脱敏请求 ID，不发送令牌或数据库。

## M3 已确认方案与验收

**目标与范围**　覆盖架构需求 R3。用户从 CLI 或网页询问“上海现在几点？”，助手基于实际工具结果回答当地时间和时区。仅调整后端模型编排、依赖锁、测试和文档。保留现有 HTTP 契约、`fixed` 模式与内存历史，工具记录持久化留给 M4。

1. **入口与状态**　发送消息接口完成认证，`ChatService` 登记轮次，已完成请求直接重放。新轮次由 `LlmResponder` 按 M2 预算裁剪完整历史。每次调用独立初始化 LangGraph `StateGraph` 的消息列表与工具轮数，沿用整轮超时。
2. **模型分支**　通过 LangChain 绑定唯一工具。无调用时提取非空文本并结束。有调用时保留原始助手消息，按调用 ID 逐一关联 `ToolMessage`，再交给模型生成答复。每次进入工具节点计一轮，最多两轮，每轮最多 4 次调用。超限时在执行前整批拒绝并返回 502。
3. **工具与失败**　用 Pydantic 校验参数，`zoneinfo` 将注入时钟的 UTC 时间转换为目标时区，返回 ISO 8601 时间和时区名。未知工具或非法时区返回结构化错误，禁止动态执行。调用 ID 缺失、超限或空答复走 502，超时走 504，取消向上传播。失败释放会话，不写半轮历史。
4. **输出与排障**　成功仅写入用户消息与最终答复。按请求 ID 记录已知工具名、轮次、状态、耗时与模型用量，不记录原始参数、对话或密钥。出现回归可切换到 `fixed` 模式验证基础聊天。

**验收**　固定时钟为 `2026-12-23T00:00:00Z`，上海应返回 `2026-12-23T08:00:00+08:00` 和 `Asia/Shanghai`。桩模型第二次调用必须收到匹配 ID 的真实工具结果并据此作答。经 HTTP 重放同一消息，工具累计执行一次，历史仅两条。另测普通回答、非法参数、超限、超时释放、跨会话隔离及日志脱敏。运行 `./scripts/check.sh` 和 Playwright。完整模型闭环至少需要两次模型请求，按第 6 条节流规则使用桩模型，真实供应商闭环单独标记未验证。

**本地结果（2026-12-23）**　[时间工具](../backend/app/agent/time_tool.py) 与 [执行图](../backend/app/agent/tool_graph.py) 由回复器组装。[新增测试](../backend/tests/test_time_tool.py) 首次因缺少 `app.agent.time_tool` 失败。实现后通过固定时钟、HTTP 幂等与历史、错误纠正、调用 ID、循环上限、并发隔离和回传后超时重试测试。使用 httpx2 拦截 SDK 请求，验证工具定义与同轮两条结果的关联。Playwright 使用 fixed 模式，仅验证基础聊天回归。未调用真实模型。

### M3 亲手验收

在 `my-agent/backend` 目录打开终端，使用已同步依赖的 Python 虚拟环境。以下步骤无需启动服务或配置模型密钥，使用固定时钟和模拟模型，实际执行本地时间工具。

1. **亲手检查输入和输出。** 复制整段命令。观察同一时刻在上海的日期、时间和时区，再看非法时区如何返回错误。

   ```bash
   .venv/bin/python - <<'PY'
   from datetime import UTC, datetime
   from app.agent.time_tool import execute_tool

   def clock():
       return datetime(2026, 12, 23, tzinfo=UTC)

   for zone in ("Asia/Shanghai", "Invalid/City"):
       call = {"name": "get_current_time", "args": {"timezone": zone}, "id": "demo"}
       result = execute_tool(call, clock, 1)
       print(result.status, result.content)
   PY
   ```

   第一行应为 `success`，包含 `Asia/Shanghai` 和 `2026-12-23T08:00:00+08:00`。第二行应为 `error`，包含 `invalid_timezone`。可把上海改成 `UTC` 再运行，确认时间变为当天零点。
2. **核对完整调用链。** 运行 `.venv/bin/python -m pytest tests/test_time_tool.py -v`，预期 12 项全部通过。查看 [HTTP 重放用例](../backend/tests/test_time_tool.py#L57)，对照同一消息发送两次时的断言，确认只执行一次工具、历史只有两条消息。
3. **恢复与排查。** 将非法时区换为 `UTC` 后重试，应返回 `2026-12-23T00:00:00+00:00`。运行 `.venv/bin/python -m pytest tests/test_time_tool.py -k http_tool_replay -o log_cli=true --log-cli-level=INFO`，终端应仅出现一条 `tool=get_current_time` 且状态为 `ok`，重放日志含 `original_request_id`。
4. **复测 R-10。** 在当前终端执行下方临时注入。修复前 4 项均通过，修复后应看到含模拟标记的两个用例失败（`2 failed, 2 passed`）。注入仅在本进程有效，无需修改文件。

   ```bash
   .venv/bin/python - <<'PY'
   import logging, pytest
   from app.agent import tool_graph
   original = tool_graph.execute_tool

   def probe(call, *args):
       if "PRIVATE" in str(call):
           logging.getLogger("app.agent.time_tool").warning("PRIVATE_SENTINEL")
       return original(call, *args)

   tool_graph.execute_tool = probe
   pytest.main(["tests/test_time_tool.py", "-k", "correctable", "--tb=short", "--disable-warnings"])
   PY
   ```

5. **复测 R-11 与恢复。** 运行 `.venv/bin/python -m pytest tests/test_time_tool.py -k 'correctable or batch' -o log_cli=true --log-cli-level=INFO`。预期 5 项通过。批次测试中应看到 `tool_batch_limit count=5 limit=4`，原先返回 200 的超限请求现返回 502，不执行任何工具。随后同 ID 重试 4 次调用成功，历史仅 2 条。
6. **反馈结果。** 找不到解释器或依赖时，在当前目录执行 `uv sync --locked` 后重试。结果不符时记录失败步骤、实际输出和失败用例名，隐去密钥。进程退出即结束，本次验证不写入日常会话。

## 运行与验证

从仓库根目录执行 `./scripts/check.sh`，依次检查后端与 CLI 的依赖锁、Ruff 与 pytest、交付脚本的 Ruff 与离线测试，以及前端的 `npm ci`、oxlint、类型检查、Vitest 与生产构建。启动与联调按 [README 快速开始](../README.md#快速开始) 操作。服务端和 CLI 使用同一个私有随机值配置 `MY_AGENT_ACCESS_TOKEN`。默认 SQLite 文件为 `backend/data/my-agent.sqlite3`，重启时保持路径不变。

**M1.8 联调顺序**　运行 `health` 验证免认证访问，运行 `new` 取得会话 ID，再用 `send`、`history`、`list` 核对回复和顺序。进入 `chat` 验证切换会话、失败后 `/retry` 复用消息 ID、历史无重复。记录实际结果和未覆盖情况。

**M1.8 联调结果（2026-12-18）**　已连接真实后端（临时随机令牌、内存存储）执行上述顺序：免认证 `health` 正常；非交互缺失令牌退出码 2，错误令牌返回 `UNAUTHORIZED` 及请求 ID（退出码 1）；`new`、两次 `send`、`history`、`list`（最近活动排序与自动标题）正常；交互 `chat` 的发送、`/history`、`/list`、`/switch`（成功、缺参、不存在）、`/retry` 空提示与 `/new` 均符合预期。以 2 秒模拟延迟重启后端后：0.5 秒客户端读超时打印 `/retry` 提示，等待服务端完成后重放同一 `client_message_id` 成功且历史仅 2 条；单次 `send` 同 ID 重试同理；服务端 1 秒超时返回 `REPLY_TIMEOUT`（含请求 ID、退出码 1、历史无半截消息）。后端日志按请求 ID 串联且未记录令牌或消息正文。当时发现的系统代理继承问题已在 R-05 修复为 `trust_env=False`，回归验证后端关闭且系统代理开启时无需 `NO_PROXY` 即返回连接失败退出码 3。未覆盖：真实终端键盘输入令牌、远端 CI、多进程与持久化。

**M1.9 第一小步验收（2026-12-18）**　`./scripts/check.sh` 退出码 0：backend 46 项、cli 9 项、frontend 8 项测试通过，lint 0 warning、类型检查与生产构建通过。真实浏览器经 Vite 开发代理连接真实后端：后端运行时显示“服务运行正常”、状态 `ok` 与版本 `0.1.0`；停止后端刷新显示“无法连接服务”与 HTTP 502 提示及重试按钮；重启后端点击重试后恢复成功状态。验收后已停止后端与 Vite 进程并确认端口释放。未覆盖：生产构建经反向代理访问后端、远程 CI、自动化浏览器测试（M1.10）。

**M1.9 第二小步验收（2026-12-18）**　`./scripts/check.sh` 退出码 0：backend 46 项、cli 9 项、frontend 22 项测试通过，oxlint 0 warning、类型检查与生产构建通过。真实浏览器经 Vite 开发代理连接真实后端：错误令牌返回 `[UNAUTHORIZED] 访问令牌缺失或无效` 与请求 ID 并停留输入页；正确令牌进入空会话列表；连续新建 2 个会话置顶并选中；切换选中后刷新保持后端最近活动顺序与选中项；`localStorage`、`sessionStorage` 与 Cookie 均为空，刷新页面回到空令牌输入页；退出令牌清空工作区；停止后端时刷新列表显示 HTTP 502 提示，重启后端点击重试恢复；健康检查停止后端显示“无法连接服务”与 HTTP 502，重启后重试恢复。后端日志按请求 ID 串联且未记录令牌。验收后已停止后端与 Vite 进程并确认端口释放。未覆盖：生产构建经反向代理访问后端、远程 CI、自动化浏览器测试（M1.10）。

**M1.9 第三小步验收（2026-12-18）**　`./scripts/check.sh` 退出码 0：backend 46 项、cli 9 项、frontend 35 项测试通过，oxlint 0 warning、类型检查与生产构建通过。真实浏览器经 Vite 开发代理连接真实后端：空列表输入消息回车发送时自动创建会话并收到固定回复；点击“开启新对话”创建并选中空会话，发送后会话标题与最近活动排序更新；切换会话加载各自历史；刷新页面回到令牌输入页且 `localStorage`、`sessionStorage` 与 Cookie 均为空，重新输入令牌默认恢复最近会话与历史；注入 504 超时后展示错误码与请求 ID、保留消息并禁用输入，点击“重试发送”复用同一 `client_message_id` 命中后端幂等重放且历史无重复；停止后端发送显示 HTTP 502 错误与重试入口，停止后端时侧栏健康状态变为异常并可重试恢复；退出令牌清空工作区。验收后已停止后端与 Vite 进程并确认端口释放。未覆盖：生产构建经反向代理访问后端、远程 CI、自动化浏览器测试（M1.10）。

**M1.10 端到端验收（2026-12-21）**　红灯证据：未修改 Vite 代理前运行 S1，Vite 日志显示 `/health` 代理到 `127.0.0.1:8000` 报 `ECONNREFUSED` 并返回 502，页面无法进入令牌页，用例失败。修改后 `./scripts/check.sh` 退出码 0：backend 47 项、cli 9 项、frontend 44 项测试通过，oxlint 0 warning、类型检查与生产构建通过；`npm --prefix frontend run test:e2e` 退出码 0：S1、S2、S3a、S3b 共 4 项通过（约 4 秒），覆盖错误令牌 401 与正确令牌进入、发送中占位与禁用、刷新后重新认证历史恰好 2 条且无浏览器存储残留、4001 字符触发 422 后重新编辑改短重发、路由拦截首次 POST 真实送达后返回 504 再重试命中幂等重放且重新登录后历史仍 2 条；用例全程无 `pageerror` 与非预期 `console.error`。PR #17 三项 CI（`PR Title`、`Backend Checks`、`E2E Checks`）全部通过后 squash 合并为 `cc856df`，远端与本地 `test/web-playwright` 分支已清理，`frontend/test-results`、`frontend/playwright-report` 与 `~/Library/Caches/ms-playwright`（含失败的 `chromium-1260`，379M）已删除。未覆盖：有头人工抽查、多会话切换与列表竞态编排。

**前端 Hooks 重构验证（2026-12-21）**　测试先行红灯：新增 `chatState.test.ts` 与 `useHealthCheck.test.tsx` 后运行 Vitest，2 个测试文件因 `./chatState`、`./useHealthCheck` 模块不存在失败，既有 6 个文件 44 项通过。实现后 `./scripts/check.sh` 退出码 0：backend 47 项、cli 9 项、frontend 54 项（8 个文件）通过，oxlint 0 warning、类型检查与生产构建通过；`npm --prefix frontend run test:e2e` 4 项通过（约 4 秒），覆盖 S1～S3b 全部场景。`frontend/src/App.tsx` 由 751 行降至 102 行，状态与副作用迁移至 `frontend/src/hooks/`（`chatState.ts` 61 行、`useHealthCheck.ts` 42 行、`useConversationMessages.ts` 131 行、`useConversationList.ts` 275 行、`useMessageComposer.ts` 193 行、`useChatSession.ts` 210 行）；R-07、R-08、R-09 并发保护逻辑原样保留，`App.test.tsx` 21 项断言未修改全部通过。三项 CI（`PR Title`、`Backend Checks`、`E2E Checks`）全部通过后 squash 合并为 `87e8775`，远端与本地 `refactor/web-hooks` 分支及临时 PR/CI 脚本已清理。未覆盖：有头人工抽查（界面未变更，E2E 已覆盖主流程）。已清理 `frontend/test-results` 与 `frontend/playwright-report`。

**M2 真实模型自动化与单次真实联调验收（2026-12-22）**　遵循“真实模型调用节流”原则，开发与回归全程零真实外部 LLM 调用，仅在最后验收阶段发起唯一一次真实请求。测试先行红灯：新增 `backend/tests/test_llm_responder.py` 后运行 pytest，因 `app.agent.llm_responder` 未实现报错中断。实现后 `./scripts/check.sh` 退出码 0：backend 58 项（新增 11 项覆盖 `llm` 默认模式密钥/占位符/URL 强校验、`fixed` 无密钥模式、按完整轮次字符预算裁剪上下文、多轮记忆传递与 Token 用量日志、超时/401/429/500/空白回复脱敏转换及会话锁释放、DEBUG 级别第三方 `openai`/`httpx` 日志钳制）、cli 9 项、frontend 54 项通过，oxlint 0 warning、类型检查与生产构建通过；`npm --prefix frontend run test:e2e` 4 项通过（`MY_AGENT_RESPONDER_MODE=fixed` 离线运行）。单次真实模型联调：加载 `backend/.env`（`MY_AGENT_LLM_BASE_URL=https://api.deepseek.com/v1`、`MY_AGENT_LLM_MODEL=deepseek-flash`）经真实 API 路由创建会话并发送一条短消息，返回 HTTP 200（`request_id=req_66050a4a7217496a`，回复 `'连接正常'`，历史落盘 2 条），服务端日志输出 `elapsed_ms=512.27 input_tokens=73 output_tokens=3 total_tokens=76` 且未泄露访问令牌、模型密钥或对话原文。测试后已清理 `frontend/playwright-report`、`frontend/test-results` 与临时联调脚本。

**代码入口**　[CLI 命令](../cli/src/my_agent_cli/main.py) → [HTTP 客户端](../cli/src/my_agent_cli/client.py) → [路由](../backend/app/api/routes.py) → [对话服务](../backend/app/chat/service.py) → [会话存储](../backend/app/chat/store.py)、[真实模型回复器](../backend/app/agent/llm_responder.py) 与 [固定回复生成器](../backend/app/agent/responder.py)；网页端入口为 [App](../frontend/src/App.tsx) 与 [会话编排 Hook](../frontend/src/hooks/useChatSession.ts)（其余 Hooks 位于 [hooks](../frontend/src/hooks/chatState.ts)）、[健康检查请求](../frontend/src/api/health.ts)、[统一请求封装](../frontend/src/api/http.ts)、[会话接口](../frontend/src/api/conversations.ts) 与 [消息接口](../frontend/src/api/messages.ts)。[应用工厂](../backend/app/main.py) 负责组装依赖。

## 审查与遗留问题

M3 复审问题已修复并通过本地复测，用户已反馈亲测通过。模型是否主动调用工具、真实供应商对工具协议的兼容性尚未实测。R-01 至 R-09 无新增证据，原结论保持不变。

| 编号 | 状态 | 证据与关闭条件 |
| --- | --- | --- |
| R-01 存储异常后会话持续忙碌 | 回归测试通过 | [故障注入测试](../backend/tests/test_chat_api.py) 覆盖提交前释放运行状态和提交后避免重复写入 |
| R-02 样例令牌可通过校验 | 已修复，回归通过 | 12 月 18 日在 [配置校验](../backend/app/config.py) 拒绝 [.env.example](../backend/.env.example) 公开占位值及尖括号占位符；[认证测试](../backend/tests/test_auth.py) 验证原样复制 `.env.example` 启动校验必失败、替换为随机令牌后成功（backend 47 项测试通过） |
| R-03 日志级别断言过宽 | 回归测试通过 | [异常测试](../backend/tests/test_errors.py) 已对目标日志记录断言 levelno |
| R-04 CLI Ruff E501 阻断 check.sh | 已修复，回归通过 | 12 月 18 日拆分 `cli/src/my_agent_cli/main.py` 第 74、178 行与 `cli/tests/test_cli.py` 第 246、416 行后，`./scripts/check.sh` 退出码 0（backend 46 项、cli 9 项通过） |
| R-05 CLI 继承系统/环境代理 | 已修复，回归通过 | 12 月 18 日 [客户端构造](../cli/src/my_agent_cli/client.py) 设置 `trust_env=False` 并补单测；系统代理开启且后端关闭时 `my-agent health` 忽略代理，返回连接失败退出码 3 |
| R-06 2xx 响应缺字段触发 KeyError 堆栈 | 已修复，回归通过 | 12 月 18 日 [客户端](../cli/src/my_agent_cli/client.py) 增加 2xx 必填文本字段与列表项对象校验，缺失或类型不符统一抛 `INVALID_RESPONSE`；新增单测验证 `new`/`send` 返回友好错误且无堆栈 |
| R-07 发送失败后无法编辑 | 已修复，回归通过 | 12 月 18 日在 [MessageList](../frontend/src/components/MessageList.tsx) 与 [App](../frontend/src/App.tsx) 新增“重新编辑”与“放弃”操作及按会话隔离草稿/重试种子；[前端单测](../frontend/src/App.test.tsx) 覆盖 4001 字符 422 后修改换新 ID 重发、原文重发复用原 ID 且后续普通消息换新 ID、放弃后解锁重发 |
| R-08 历史覆盖新回复 | 已修复，回归通过 | 12 月 18 日在 [App](../frontend/src/App.tsx) 为消息历史拉取增加服务端前缀与本地已确认新消息按 `message_id` 去重合并及变更代数保护；[前端单测](../frontend/src/App.test.tsx) 验证发送中切出再切回且旧历史晚于发送成功返回时，新提问与新回复保留且后续重拉无重复 |
| R-09 旧列表覆盖新会话 | 已修复，回归通过 | 12 月 18 日在 [App](../frontend/src/App.tsx) 统一手动刷新与后台同步的列表请求取消、递增请求序号与新建会话创建序号对账合并；[前端单测](../frontend/src/App.test.tsx) 覆盖手动刷新延迟与发送后后台同步延迟两种竞态，新建会话及当前选中项均完整保留 |
| R-10 异常日志脱敏断言漏检 | 已修复 | [错误纠正用例](../backend/tests/test_time_tool.py#L94) 用 caplog 检查错误及恢复状态，断言无原始参数和敏感标记。注入两条标记后两个用例按预期失败，移除后全部通过 |
| R-11 单轮工具调用数未限制 | 已修复 | [模型节点](../backend/app/agent/tool_graph.py#L27) 在执行前限制每轮最多 4 次，兼顾多时区查询及批次开销。5 次调用返回 502，工具零执行且历史为空，同 ID 重试 4 次调用成功 |
| R-12 失败工具摘要写入阻止会话释放 | 已修复并复测 | 注入摘要写入失败后原本重试 409。失败路径使用保存点，保留轮次释放。故障解除后同 ID 重试 200，历史仅两条，失败摘要写入错误可查日志 |
| R-13 锁库后会话持续冲突 | 已修复并复测 | 提交与失败清理均受阻时，解锁后原本持续 409。下一次发送前按原请求补记终态及摘要，读锁、写锁和迟到清理均已复测 |
| R-14 缺表仍可启动 | 已修复并复测 | 版本正确但缺消息表时，原先启动成功、历史查询 500。迁移提交及恢复前核对关键表、列和运行态唯一索引，缺失时拒绝启动 |
| R-15 构建资源缺失仍返回健康 | 已修复并复测 | 启动时解析首页直接引用的脚本、样式及模块预加载文件，检查静态目录范围和非空内容。无入口脚本或资源缺失时在打开数据库前报错退出 |
| R-16 复验失败仍占用版本标签 | 已修复并复测 | 先回拉并复验提交标签，再推版本。仅提交标签已写入时可用同一镜像重试，另一构建会被拒。ARM64 回环仓库验证通过 |
| R-17 复验期间标签被改写 | 已修复并复测 | 推版本前重新检查提交摘要与版本占用，推后再次比对两标签。两种并发变更用例已通过。外部写入与检查不具备原子性，禁止并行手改 |
| 首次部署待验收 | 待用户操作 | 系统和架构已确认。待验证正式发布、Docker 服务状态、Compose 及私有拉取。无真实远端摘要前不记录部署成功。配置切换不计作跨版本回退 |
| R-18 私有发布首推后清单可匿名读取 | 本地修复，待远端验收 | 用户确认删除原公开包。新包分离初始化和正式发布，正式写入前验证私有性，推送后复核。发布时禁止外部并行修改包或权限，无法原子锁定可见性 |

**复审建议（非阻塞）**
- `--base-url`、`--timeout`、`-v` 只能写在子命令前，`my-agent health --timeout 5` 会被参数解析拒绝；可保持现状并在 README 说明，或支持子命令后置。
- 交互 `/switch` 切到当前会话也会清空待重试失败消息（`cli/src/my_agent_cli/main.py` 第 224-226 行）。
- 交互等待回复期间按 Ctrl-C 未捕获 `KeyboardInterrupt`，可能打印堆栈；建议优雅退出。
- 空会话 `history` 无任何输出，可与 `list` 一致提示“暂无消息”。
- 单测可补：`/new`、`/list`、`/history`、令牌输入取消；未在 README/帮助说明的 `MY_AGENT_TOKEN` 别名（`main.py` 第 127 行）需确认是否保留。

## 协作、代码与提交规则

1. **先对齐一个小任务。** 用户参与技术选择、实现和验收。默认由 AI 规划、审查、复审，用户修复问题。用户明确委托编码时，先说明范围、技术及理由，梳理入口、数据流、分支、异常与输出，等用户要求的参与节点完成后再继续。
2. **测试先行。** 写清输入、预期输出与失败行为，先观察测试因目标行为缺失而失败，再实现、重构并回归。跨模块改动从真实入口核对最终输出。区分模拟测试和真实联调。
3. **代码可读。** 命名表达职责，保持逻辑分段。注释解释业务约束和取舍。关键状态、外部调用和异常记录请求 ID 与必要摘要，日志避开令牌、密钥和完整对话。
4. **Git 可追溯。** AI 执行任何 Git 命令前后必须按 [日志规范](ARCHITECTURE.md#63-ai-执行-git-命令的日志) 追加日志，包含只读命令。短分支聚焦一个任务，提交与 PR 标题采用约定式提交，如 `feat(cli): 实现终端会话交互`。提交前检查差异和测试，按 [PR 模板](../.github/pull_request_template.md) 记录验证与回退，检查和复审通过后 squash 合并。按用户授权执行提交、推送和合并。
5. **临时文件即用即清。** 当前功能模块开发、联调或提交过程中生成的且后续不再使用的临时文件（如一次性辅助脚本、临时请求/响应载荷、调试产物与临时截图），可在当前模块收尾时直接删除，保持目录整洁。清理范围严格限于**本次功能模块**新生成的文件；严禁擅自删除上一功能模块或历史遗留的文件（即使看似无用），若发现历史无用文件须先向用户汇报确认。
6. **真实模型调用节流。** 为控制调用成本，日常开发、回归与自动化测试一律使用模拟或桩模型；若确需验证真实大模型效果，单个功能模块开发全过程中**最多发起一次**真实 LLM 调用，调用前须审慎评估时机与必要性，非必须验证真实模型效果的场景一律不调用。

## 每次交付，AI 必须在对话中直接给出完整验收流程

**用户只看当次对话的最终回复，就应能独立完成验收并判断是否通过。** 每次交付可独立验证的功能或修复时，AI 必须主动在回复中单列「你可以这样验收」，无需用户追问、打开文档或翻查历史消息。

按实际操作顺序编号，每一步都写清“做什么”和“应该看到什么”。网页操作给出访问地址、按钮名称和示例输入；终端操作给出起始目录、可直接复制的命令和预期输出。需要多个终端时标明各自用途。纯后端或内部模块提供可改变输入、观察输出的最小示例。

修复后，在当次回复中重新给出复现原问题、验证修复和检查相关功能的步骤。AI 同步将验收流程与结果写入本文件，供后续交接。文档链接、自动化测试摘要和“按上次步骤操作”均不能替代对话中的验收流程。

| 必填项 | 交付要求 |
| --- | --- |
| 验收目标与准备 | 说明这次能验证什么、从哪个目录开始、需启动哪些服务、使用哪种配置。写明模拟范围、费用或数据影响 |
| 正常流程 | 按顺序给出可复制的命令或页面操作、具体示例输入和每一步可核对的预期输出 |
| 异常与恢复 | 至少覆盖一个与本次改动有关的失败或边界场景，说明如何触发、应看到什么、怎样恢复并重试 |
| 排查与收尾 | 说明从哪里查看日志或请求 ID，如何停止测试服务、清理本轮测试数据，以及失败时需要反馈的脱敏信息 |
| 验收记录 | 分开记录 AI 已执行的检查与用户亲测结果。交付时标记“待用户验收”，收到用户反馈后再更新为“用户验收通过”或“待修复”，修复后附复测步骤 |

用户可按“模块 / 步骤 / 预期 / 实际 / 脱敏请求 ID 或截图”反馈。自动化测试通过、代码合并和用户验收分别记录。用户明确跳过时注明“用户跳过”及尚未验证的范围。

## 所有 AI 必须执行的维护流程

- **接手时**先读本文件和项目规则，再核对代码、分支、未提交变更及最近验证结果。若记录过期，以可复核证据更正，标明未确认项。
- **每完成一个模块或状态发生变化时**，在同一轮更新顶部日期、工作现场、路线表、问题状态和下一项具体任务，并在下方追加一条记录。涉及功能的进度更新随对应变更进入版本管理。
- **暂停或交接时**写清已做事项、未完成项、阻塞原因、下一步操作和通过条件。保留历史记录，禁止编造测试、提交号、审查或上线结果。用户限定只读或环境禁止写入时，在回复中提供待补录条目。
- **维护后**核对顶部摘要与路线表一致，检查链接和敏感信息。仅在任务产生新进展时追加记录，避免多份文档各自维护进度。

## 迭代记录（按时间追加）

| 日期 | 模块与变更 | 验证及交付证据 | 下一步 |
| --- | --- | --- | --- |
| 2026-12-17 | 首次交接，汇总 M0 至 M1.8 | 本地分别运行后端与 CLI 的 pytest，46 + 7 项通过。HEAD 为 `a53081d`，CLI 尚未提交。本次未验证远程 CI 与真实联调 | 复审 CLI，跟踪 R-02，再推进网页健康检查 |
| 2026-12-18 | 复审 M1.8 CLI 并完成真实后端联调 | `./scripts/check.sh`：backend 46 项通过，cli 因 4 处 E501 失败；单独验证 cli 格式检查通过、pytest 7 项通过。真实后端联调（临时随机令牌，延迟 0/2 秒，超时 0.5/1 秒）覆盖健康检查、认证失败、单次命令、交互切换与 `/retry` 幂等重放、504 与断连退出码，历史无重复；发现 R-04、R-05、R-06。未提交、未建 PR | 修复 R-04 至 R-06 并回归 `./scripts/check.sh`，复审后提交并建 PR |
| 2026-12-18 | 修复 M1.8 复审问题并提交 PR #6 | 拆分 4 处 E501；CLI 禁用系统/环境代理并补单测；2xx 必填字段与列表项校验统一抛 `INVALID_RESPONSE` 并补单测。`./scripts/check.sh`：backend 46 项、cli 9 项通过；真实后端直连回归 `health/new/send/history` 通过；系统代理开启且后端关闭时 `health` 返回连接失败退出码 3。提交 `bdd491f`，推送并创建 PR #6，未合并 | 复审 PR #6 检查并按授权合并；随后开始 M1.9 第一小步 |
| 2026-12-18 | 合并 PR #6 并实现 M1.9 健康检查页面 | PR #6 两项检查通过后 squash 合并为 `6b8806f`。新增 React + TypeScript + Vite 前端：开发代理 `/health`，展示状态与版本、失败提示和重试按钮；接入 `./scripts/check.sh` 与 CI。检查全部通过：backend 46 项、cli 9 项、frontend 8 项；真实浏览器验证成功、失败与重试恢复。提交 `171c34a`，推送并创建 PR #7，本地与远端 CI 双检查均通过，PR #7 已 squash 合并为 `1ab241f` | 从最新 main 创建分支，推进 M1.9 认证与会话列表 |
| 2026-12-18 | 实现 M1.9 令牌认证与会话列表 | 新增 `/api` 开发代理、统一 Bearer 请求封装与会话 API 客户端；实现令牌输入页、会话列表、新建、刷新、退出与 401 退回，令牌仅存内存。`./scripts/check.sh` 全部通过（backend 46 项、cli 9 项、frontend 22 项），oxlint 0 warning、类型检查与构建通过；真实浏览器验证 401 错误与请求 ID、会话列表、新建、刷新、退出、无浏览器存储残留及后端停止/恢复重试。提交 `773d05e`，待推送创建 PR | 推送创建 PR，CI 通过后 squash 合并并同步文档 |
| 2026-12-18 | 提交并合并 PR #9（令牌认证与会话列表） | 推送 `feat/web-auth-conversations` 并创建 PR #9，CI 两项检查（Backend Checks、PR Title）通过后 squash 合并为 `87aeb6b`；已删除远端与本地功能分支并快进 `main`。功能提交 `773d05e`、文档提交 `44c3a2a` | 从最新 main 创建分支，推进 M1.9 发送消息与历史恢复 |
| 2026-12-18 | 实现 M1.9 聊天界面与发送/历史恢复 | 重构网页端为全屏两栏聊天界面（时间分组会话栏、消息流、输入框、侧栏健康状态）；新增消息 API 客户端、发送幂等重试、历史恢复与迟到回复隔离。`./scripts/check.sh` 全部通过（backend 46 项、cli 9 项、frontend 35 项），oxlint 0 warning、类型检查与构建通过；真实浏览器验证发送、切换、刷新恢复、504 重试幂等、后端停止 502 与健康恢复、无存储残留 | 提交推送创建 PR，CI 通过后 squash 合并并同步文档，随后推进 M1.10 |
| 2026-12-18 | 提交并合并 PR #11（聊天界面与发送/历史恢复） | 推送 `feat/web-chat-messages` 并创建 PR #11，CI 两项检查（Backend Checks、PR Title）通过后 squash 合并为 `86e48b0`；已删除远端与本地功能分支并快进 `main`。功能提交 `448010c`、文档提交 `c10a2b9` | 从最新 main 创建分支，推进 M1.10 Playwright 端到端验收 |
| 2026-12-18 | 接入网页端专属狐狸 Logo | 新增 `BrandLogo` 组件与测试，将令牌页、侧栏、状态/错误页的字母 M 占位与空态问候标记替换为专属狐狸图，更新 favicon 并删除旧 `favicon.svg`，直接引用 `frontend/public/my-agent-fox.png`。`./scripts/check.sh` 全部通过（backend 46 项、cli 9 项、frontend 38 项），oxlint 0 warning、类型检查与构建通过；真实浏览器验证令牌页、空态、消息态与失败状态页 Logo 及 favicon 正常加载、无控制台错误与存储残留，截图因原生浏览器视口隐藏未保存 | 提交推送并创建 PR，CI 通过后 squash 合并并同步文档，随后推进 M1.10 |
| 2026-12-18 | 提交并合并 PR #13（网页端专属狐狸 Logo） | 推送 `feat/web-brand-logo` 并创建 PR #13，CI 两项检查（Backend Checks、PR Title）通过后 squash 合并为 `5f43302`；已删除远端与本地功能分支并快进 `main`。功能提交 `cb6d053`、文档提交 `3d2aa78` | 从最新 main 创建分支，推进 M1.10 Playwright 端到端验收 |
| 2026-12-18 | M1.9 代码复审 | 后端 46、CLI 9、前端 38 项通过，Ruff、oxlint、类型检查通过。进程内验证 R-02 与 R-07 的 API 行为，R-08、R-09 为静态分析，待浏览器复现 | 先修复 R-07，再验证两种乱序返回和样例令牌 |
| 2026-12-18 | 修复 R-07、R-08、R-09 与 R-02 全部遗留复审问题 | 基于 `main`（`4b93dd8`）按序测试先行修复：R-07 新增失败消息“重新编辑 / 放弃”与按文本是否修改选择幂等 ID；R-08 新增延迟历史快照与本地已确认新消息去重合并；R-09 统一列表请求序号取消与创建序号对账合并；R-02 拒绝 `.env.example` 公开占位令牌通过配置校验。`./scripts/check.sh` 退出码 0（backend 47 项、cli 9 项、frontend 44 项全部通过，oxlint 0 warning、类型检查与构建通过），功能提交 `4babc98` | 推送创建 PR，CI 通过后 squash 合并回 `main`，随后推进 M1.10 Playwright 验收与前端 Hooks 重构 |
| 2026-12-21 | 合并 PR #15、特例清理历史临时文件并补充工作区整洁规范 | PR #15 两项 CI 检查通过后 squash 合并为 `6d26543`，已删除远端与本地 `fix/m19-review-issues` 分支；按用户特例授权一次性清理父目录 40 个历史临时脚本/JSON/截图及仓库根目录误建的空虚拟环境 `list/`；新增协作规则第 5 条“临时文件即用即清” | 提交合并规范文档更新后，从最新 `main` 推进 M1.10 Playwright 端到端验收与前端 Hooks 重构 |
| 2026-12-21 | 用户选定 M1.10 轻量 Playwright | 已核对前端依赖与 macOS 默认缓存位置，尚未安装 | 安装测试依赖与 Chromium 并验证启动 |
| 2026-12-21 | M1.10 本地浏览器验证 | 下载包与 Google 官方 MD5 一致，macOS 签名验证失败，测试版启动退出。本机 Chrome 159 读取临时页面标题成功 | 确定本地浏览器配置后编写测试 |
| 2026-12-21 | 实现 M1.10 轻量 Playwright 端到端验收 | 在 `test/web-playwright` 新增 `frontend/playwright.config.ts` 与 `frontend/tests/e2e/chat.spec.ts`（S1～S3b），Vite 代理支持 `MY_AGENT_API_PROXY_TARGET` 并排除 Vitest 扫描 E2E 目录，新增 `test:e2e` 脚本与 CI `E2E Checks`，更新 README。测试先行红灯：Vite 仍代理 8000 报 `ECONNREFUSED` 与 502。修复后 `./scripts/check.sh` 退出码 0（backend 47、cli 9、frontend 44 项），`npm --prefix frontend run test:e2e` 4 项通过（约 4 秒）；未覆盖远端 CI 与有头抽查 | 提交推送创建 PR，等待三项 CI 通过后 squash 合并、清理分支并同步文档，随后推进前端 Hooks 重构 |
| 2026-12-21 | 提交并合并 PR #17（M1.10 轻量 Playwright 端到端验收） | 推送 `test/web-playwright` 并创建 PR #17；三项 CI（`PR Title`、`Backend Checks`、`E2E Checks`）全部通过后 squash 合并为 `cc856df`；已删除远端与本地 `test/web-playwright` 分支并同步 `main`；清理失败的 `chromium-1260` 浏览器缓存与测试报告临时产物 | 从最新 `main` 输出前端 Hooks 重构开工前审核文档，确认后创建分支实施 |
| 2026-12-21 | 输出并确认前端 Hooks 重构审核方案，实现拆分 | 在 `refactor/web-hooks` 新增 `frontend/src/hooks/` 下 `chatState.ts`、`useHealthCheck.ts`、`useConversationMessages.ts`、`useConversationList.ts`、`useMessageComposer.ts`、`useChatSession.ts` 及 2 个测试文件（10 项），`App.tsx` 由 751 行降至 102 行；测试先行红灯：2 个新测试文件因模块缺失失败、既有 44 项通过。实现后 `./scripts/check.sh` 退出码 0（backend 47、cli 9、frontend 54 项），oxlint 0 warning、类型检查与构建通过；`npm --prefix frontend run test:e2e` 4 项通过（约 4 秒） | 提交推送创建 PR，等待三项 CI 通过后 squash 合并、清理分支并同步文档，随后输出 M2 真实模型开工前审核文档 |
| 2026-12-21 | 提交并合并 PR #19（前端 Hooks 重构） | 推送 `refactor/web-hooks` 并创建 PR #19；三项 CI（`PR Title`、`Backend Checks`、`E2E Checks`）全部通过后 squash 合并为 `87e8775`；已删除远端与本地 `refactor/web-hooks` 分支并同步 `main`，清理临时 PR 与 CI 查询脚本 | 从最新 `main` 输出 M2 真实模型开工前审核文档，确认后创建分支实施 |
| 2026-12-22 | 实现 M2 真实模型接入、补充调用节流规范并完成单次真实联调 | 在 `feat/agent-real-llm` 锁定安装 `langchain-openai`/`langchain-core`，新增 `LlmResponder`（完整轮次预算裁剪、Token 用量日志、超时与 401/429/5xx/空白回复脱敏映射）、`config.py` 双模式与密钥占位强校验、`logging_config.py` 第三方日志钳制及 Playwright `fixed` 模式兼容；新增协作规则第 6 条“真实模型调用节流”。`./scripts/check.sh` 退出码 0（backend 58、cli 9、frontend 54 项），`npm --prefix frontend run test:e2e` 4 项通过；唯一一次真实 `deepseek-flash` 联调 200 OK（`req_66050a4a7217496a`，`512.27ms`，`76 tokens`，日志零泄密），功能提交 `2a7cf14`，已清理 E2E 报告与临时脚本 | 提交推送创建 PR，待三项 CI 通过后 squash 合并回 `main`，随后输出 M3 LangGraph 工具调用开工前审核方案 |
| 2026-12-22 | 提交并合并 PR #21（M2 真实模型接入） | 推送 `feat/agent-real-llm` 并创建 PR #21；三项 CI（`PR Title`、`Backend Checks`、`E2E Checks`）全部通过后 squash 合并为 `cddebe8`；已删除远端与本地 `feat/agent-real-llm` 分支并快进同步 `main`，清理本轮临时 PR 辅助脚本 | 输出 M3 LangGraph 工具调用开工前审核方案，待用户确认后创建分支实施 |
| 2026-12-23 | M3 开工审核方案 | 核对 main（cddebe8）、现有工作区差异、消息入口、模型回复器与架构 R3。仅更新交接和命令日志，未运行功能测试或调用真实模型 | 待用户确认方案，建分支后测试先行 |
| 2026-12-23 | 用户确认并实现 M3 LangGraph 时间工具 | `feat/time-tool`，引入 langgraph 与 tzdata。预期失败后实现并通过 `./scripts/check.sh`（backend 69、cli 9、frontend 54 项，静态检查及构建通过）和 Playwright 4 项。真实模型调用 0 次，已清理 E2E 临时报告 | 复审，按授权提交并创建 PR，待远端 CI |
| 2026-12-23 | 增加逐模块用户验收规则并补齐 M3 操作示例 | AI 复跑时间工具离线测试，11 项通过。用户验收待反馈 | 核对上海时间、非法时区及重放结果，完成 M3 复审 |
| 2026-12-23 | M3 首轮代码复审 | 后端 69 项（含 M3 11 项）、Ruff 检查与格式校验通过。复核上海、UTC、非法时区和重放日志。进程内实验确认 R-10、R-11，未改源码，未调用真实模型 | 修复 R-10 后复审，用户验收待反馈 |
| 2026-12-23 | 明确对话内验收规则 | 功能交付及修复复测均须在当次最终回复中提供完整操作与预期结果 | M3 复测交付时按新规则执行 |
| 2026-12-23 | 修复 R-10 与 R-11 | 修复前注入两条模拟标记仍通过，5 次调用返回 200。修复后注入准确触发 2 项失败，退出后 M3 12 项、后端共 70 项、Ruff 检查和格式校验通过。未调用真实模型，未重跑前端和 CLI | 待用户验收，按授权提交并创建 PR |
| 2026-12-23 | M3 用户验收通过，完成提交前全量回归 | 用户确认亲测通过。AI 重跑 ./scripts/check.sh（后端 70、CLI 9、前端 54 项，静态检查与构建通过）和 Playwright 4 项，均通过。未调用真实模型 | 创建 PR 并检查 CI，暂不合并 |
| 2026-12-23 | M3 提交并创建 [PR #22](https://github.com/djw123456789/my-agent/pull/22) | 已推送 feat/time-tool，功能提交 `49dac36`，确认目标为 main，PR 开放且未合并 | 核对最新 CI，按用户要求暂不合并 |
| 2026-12-23 | M3 远端 CI 通过 | [Actions 51276067438](https://github.com/djw123456789/my-agent/actions/runs/51276067438) 对交接提交 `ba31a8f` 的 PR Title、Backend Checks 和 E2E Checks 全部成功 | PR #22 保持开放，等待合并授权 |
| 2026-12-23 | M3 合并前检查与 M4 方案 | PR #22 指向 main，头提交 ba31a8f，三项 CI 通过，未见评论、审查记录或讨论线程。已核对存储协议和应用工厂 | 待用户确认合并范围及 M4 方案 |
| 2026-12-23 | M3 合并并同步主干 | PR #22 已 squash 合并为 `7a4650e`，GitHub 确认 merged。与 `ba31a8f` 的文件树差异为空，已快进 main 并核实本地与远端功能分支均已删除 | M4 方案待确认，尚未编码 |
| 2026-12-23 | M4 开工前核对 | main 基线 7a4650e，Python sqlite3 使用 SQLite 3.53.2。test_chat_api.py、test_time_tool.py 共 23 项通过，未创建或迁移数据库 | 确认范围后建分支，测试先行 |
| 2026-12-23 | M4.1–4 SQLite 持久化、迁移备份、事务恢复与工具摘要 | 分支 feat/sqlite-persistence。修复 R-12 后 ./scripts/check.sh 后端 78、CLI 9、前端 54 项及构建通过，Playwright 4 项通过，跨进程联调通过，未提交 | 待用户亲测、复审和 PR 授权 |
| 2026-12-26 | M5.1 本地 Docker 单镜像、Compose 持久卷与 CI 镜像检查 | 148 项本地测试通过，镜像冒烟和 Chrome、CLI 跨容器验证通过。M4 用户验收仍待反馈，未提交、未发布 | 用户验收、复审和分模块提交，再推进发布与服务器验证 |
| 2026-12-26 | M4 用户验收与复审修复 | 用户确认亲测通过。R-13、R-14 已修复，新增 7 个用例，独立 M4 全量 152 项通过，未调用真实模型 | 按授权推送、创建 PR，检查通过后合并 |
| 2026-12-26 | M4 PR #23 合并 | 头提交 `89dbe8f`，三项 CI 通过，无待处理审查。已 squash 合并为 `de0d479`，核对文件树一致并快进本地主干 | M5.1 从此基线独立交付 |
| 2026-12-26 | M5.1 用户验收与复审修复 | 用户确认亲测通过。R-15 已修复，160 项本地测试、镜像检查及 Chrome 与 CLI 重建验证通过，未发布 | 推送、创建 PR，远端四项检查通过后合并 |
| 2026-12-26 | M5.1 PR #24 合并并同步主干 | 头提交 `047c34b`，PR 标题、基础、E2E、镜像检查通过，无待处理审查。已 squash 合并为 `fe469e9`，文件树一致。本地与远端 main 同步。两次合并后的主干 CI 均通过，未发布或部署 | 确认 M5.2 镜像仓库、标签、摘要与授权范围 |
| 2026-12-26 | M5.2 发布前方案评审 | 核对远端 main、M5.1 通过的三项主干检查、应用版本和 Docker 平台。拟采用 GHCR 手动发布，未修改 CI、创建标签或上传镜像 | 核对构建证据，确认仓库、架构和授权范围 |
| 2026-12-26 | M5.2 手动发布流程与本机回拉演练 | feat/image-release 新增发布流程和 18 项脚本测试。178 项回归及 actionlint 通过。AMD64、ARM64 各自的回环仓库回拉、重建与重名拒绝均通过。未提交、未写入 GHCR、未部署 | 用户验收与复审，确认发布参数及授权，合并后先运行只验证模式 |
| 2026-12-26 | M5.2 用户验收与发布复审 | 用户亲测本地流程通过。新增 4 项故障测试先失败后通过，R-16、R-17 已修复，182 项回归与回环仓库中断重试通过 | 按授权提交、推送、建 PR、检查后合并，在主干只验证，不上传或部署 |
| 2026-12-26 | M5.2 PR #25 合并与远端仅验证 | PR 四项检查通过，`97d3b79` 合并为 `187e41a`，主干三项检查通过。手动运行 #51949026318 验证 AMD64 成功，publish 跳过，未写入 GHCR 或部署 | 确认目标平台、包可见性、版本及正式发布授权后，再核验 GHCR 摘要与回拉 |
| 2026-12-28 | M5.3 用户自助部署准备 | 新增首次部署手册，核对主干 187e41a 和 Compose。固定回复、容器重建、SQLite 备份完整性与模式切换本地通过，未发布、未登录新机 | 用户确认架构后亲自发布并在新机按摘要部署，记录 R1–R3 证据 |
| 2026-12-28 | M5.3 新机基础检查 | 用户确认 Ubuntu 26.04.1、x86_64、可用内存 3.0 GiB 和根盘余量 41 GiB。GHCR HEAD 405，DeepSeek 未认证 401。已修正手册的系统限制并补充冲突检查 | 用户安装 Docker、检查 Compose 与 GHCR GET，尚未发布 |
| 2026-12-28 | M5.3 首次发布指导 | 用户反馈已安装 Docker，复核主干 187e41a 和 AMD64 仅验证通过，未代为发布 | 用户执行 Release image 并核对私有包、双标签和远端摘要 |
| 2026-12-29 | M5.3 首发失败排查 | #2 提交镜像已写入且可匿名读取，版本标签不存在。已记录 R-18 | 核实可见性并处理已公开的镜像，暂不部署 |
| 2026-12-29 | M5.3 私有发布决策 | 用户确认包为 Public，要求保持私有。已更新手册阻止按旧流程重跑，未操作远端 | 用户处置公开版本并核实匿名访问停止，修复 R-18 后再发布 |
| 2026-12-29 | R-18 旧包下架与私有发布修复 | 用户确认删除，旧包匿名拉取授权 403。新包独立初始化，本地 186 项通过，未推送镜像 | 按授权提交并验证 CI，用户在新工作流验收私有初始化 |
| 2026-12-29 | R-18 交付范围 | 用户授权提交、推送、创建 PR，CI 全部通过后合并。复查脚本 30 项及工作流条件通过 | 初始化和镜像发布由用户独立操作 |

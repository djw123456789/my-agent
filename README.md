# My Agent · 个人 AI 助手

技术架构、交付目标与工程规范见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

接手项目前请先读 [开发进度与 AI 交接](docs/PROJECT.md)。任何参与项目的 AI 都必须按该文档维护当前进度、验证结果和下一步任务。

## 目录结构

```text
backend/            FastAPI 服务端（配置加载、鉴权、会话管理与真实大模型/模拟回复接口）
cli/                Python 终端客户端（单次子命令、交互式连续对话与失败 /retry 重试）
frontend/           React + TypeScript + Vite 网页端（全屏聊天、令牌认证与会话/消息）
docs/               技术架构与工程交付规范
gitlog/             AI 执行 Git 命令的审计日志（按北京时间每日一文件）
scripts/check.sh    本地与 CI 共用的一键基础质量检查脚本
.github/            GitHub Actions 自动门禁与 PR 描述模板
```

## 环境要求

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)（管理 Python 虚拟环境与 `uv.lock` 锁文件）
- Node.js 22+ 与 npm（前端开发、构建、检查与 commitlint 校验）
- Google Chrome（轻量端到端测试默认使用系统 Chrome，可用 `PLAYWRIGHT_CHANNEL` 覆盖）

## 用 Docker 运行前后端

在仓库根目录执行，要求 Docker 引擎和 Compose 插件。以下离线模型测试自动生成临时配置和独立卷，构建阶段需联网拉取基础镜像和依赖。

```bash
docker build -t my-agent:local .
python3 scripts/check_image.py my-agent:local
```

日常运行前，先按下方后端配置说明准备私有 `backend/.env`。选择 `fixed` 可避免模型费用。执行 `docker compose up -d --wait --pull never`，在 [本机网页](http://127.0.0.1:8000) 登录，CLI 也使用这个端口。无需另启 Vite 或后端。容器内使用 UID 10001、只读根文件系统和单个 worker，健康检查访问 `/health`。

- 可由宿主环境变量 `MY_AGENT_IMAGE`、`MY_AGENT_ENV_FILE`、`MY_AGENT_PORT` 指定镜像、私有配置文件和本机端口。宿主端口仅绑定 127.0.0.1。容器的数据库固定在命名卷 `chat-data` 的 `/data/my-agent.sqlite3`，不会导入宿主开发库。
- 重建使用 `docker compose up -d --force-recreate --wait --pull never`。保持项目名不变以复用同一卷。停止用 `docker compose down`，加 `--volumes` 会删除历史。日志用 `docker compose logs --tail 40 agent`。
- 本地构建默认修订标签为 local。普通 CI 传入 VCS_REF 写入提交 SHA，只检查构建和运行。手动验证与清理见 [M5.1 验收](docs/PROJECT.md#M5-check)。

### 演练和发布版本镜像

需要 Python 3.12+、Docker Buildx 和 Compose。从仓库根目录执行以下命令，只在本机构建和验证。请从干净的代码版本演练，脚本按传入的提交号写入标签，不会切换工作区。示例使用 AMD64，ARM 服务器可选 `linux/arm64`。

```bash
python3 -m unittest discover -s scripts -p 'test_*.py'
python3 scripts/release_image.py build v0.1.0 --repository djw123456789/my-agent \
  --revision "$(git rev-parse HEAD)" --platform linux/amd64
```

看到「本地镜像检查通过」后，可按输出中的候选镜像名复查或清理。脚本会清理临时容器和测试卷，保留候选镜像。版本应与前后端项目版本、服务 `/health` 返回值一致。完整异常复测见 [M5.2 验收](docs/PROJECT.md#M52-check)。

[Release image 工作流](.github/workflows/release.yml) 合入默认分支后，在 GitHub 的 Actions 中选择 **Release image → Run workflow**。选择 `main`、发行版本及单个目标平台。默认两项都不勾选，先核对该提交的主干 CI，再构建并验证。普通 PR 和推送不会发布。

首次使用时单独勾选“仅初始化私有包”，确认 `my-agent-private` 为 Private 且占位清单仅授权可读，再单独勾选“发布业务镜像”。不要重跑旧工作流。保留 `privacy-check` 供后续核验，正式发布遇到 404 会停止。每个版本只选一种架构。发布作业在同一运行机上构建并检查镜像，使用 GitHub 短期令牌访问 `ghcr.io/djw123456789/my-agent-private`。先推送 `sha-<完整提交号>`，按远端摘要回拉并复验。确认提交标签未变、版本标签仍空闲后，才推送 `v0.1.0` 并核对两者的摘要。检查与写入之间仍有时间差，请勿并行手工改写同名标签。

以作业摘要中的「回拉复验通过」和 `ghcr.io/…@sha256:…` 为依据。中断后先核对包的可见性、标签和作业记录。若仅有提交标签，重试会保留它，只有回拉镜像与本次检查的镜像 ID 一致且复验通过才补写版本。版本已存在、构建不同或摘要异常时停止，禁止直接覆盖或部署。发布流程不创建 Git 标签，不连接服务器。

## 快速开始

### 1. 运行基础质量检查（干净检出可直接执行）

```bash
./scripts/check.sh
```

该脚本检查后端与 CLI 的依赖锁、Ruff 规范、格式和 pytest 用例，复用后端工具链检查交付脚本并运行离线发布测试。前端按 `package-lock.json` 安装依赖，执行 oxlint、TypeScript 类型检查、Vitest 与生产构建。基础检查不需要 Docker 或镜像仓库令牌。

### 2. 本地启动后端服务

```bash
cd backend
cp .env.example .env
# 编辑 backend/.env：
# 1. 将 MY_AGENT_ACCESS_TOKEN 替换为至少 16 位的随机令牌（例如 openssl rand -hex 24）
# 2. 将 MY_AGENT_LLM_API_KEY 替换为你的真实大模型 API 密钥，并按需核对 MY_AGENT_LLM_BASE_URL 与 MY_AGENT_LLM_MODEL
# （若仅想离线体验模拟固定回复，可将 MY_AGENT_RESPONDER_MODE 设为 fixed）
uv sync --locked
uv run uvicorn app.main:create_app --factory --reload --port 8000
```

**会话存储**

默认在 `backend/data/my-agent.sqlite3` 保存会话、轮次、消息和工具摘要，可用 `MY_AGENT_DB_PATH` 指向持久卷上的文件。相对路径以服务启动目录为准。每个库只运行一个服务实例和一个 worker。数据库及备份含明文聊天内容，应放在仅本人可访问的目录，避免提交或公开。旧版进程内的历史不会自动迁入。

启动时依次执行版本化 SQL，升级已有库前会在同目录生成 `.v版本.随机值.bak` 快照，恢复至内存并检查完整性。遇到未知库、过高版本或迁移错误时停止启动。回退前停服并保留当前库及旁路文件，再把备份复制到新路径，用匹配版本的服务指定该路径启动，核对会话和消息。备份之后的写入需要单独处理。

重启后已完成消息可按原 ID 和正文重放。中断的请求需显式重试，提交前已发生的模型调用可能再次执行。工具摘要随轮次结束写入，进程异常退出前尚未提交的摘要不保留。详见 [M4 验收步骤](docs/PROJECT.md#M4-check)。

**按时区查询时间**

在 `llm` 模式下，请选择支持 OpenAI 兼容工具调用的模型。在网页或 CLI 中询问“上海现在几点？”，按请求 ID 查看后端日志中的 `tool=get_current_time` 和 `status=ok`。工具返回当地时间、UTC 偏移量和 IANA 时区名。自定义系统提示时，请保留查询当前时间需使用工具的要求。

每条消息最多执行两轮工具，每轮最多 4 次调用。单轮超限时该批次全部拒绝，返回 HTTP 502（`REPLY_FAILED`），可减少查询的时区数量后重试。所有模型请求共享整轮超时预算。普通回答通常需要一次模型请求，调用工具后还需请求模型生成答复。`fixed` 模式仅返回模拟文本。离线验证可在仓库根目录执行 `uv --directory backend run --locked pytest tests/test_time_tool.py`。

验证健康检查、鉴权与对话接口：

```bash
# 1. 健康检查（免令牌）
curl -i http://127.0.0.1:8000/health

# 2. 创建会话（需携带与 backend/.env 一致的 Bearer 令牌）
curl -s -X POST http://127.0.0.1:8000/api/conversations \
  -H "Authorization: Bearer <你的个人访问令牌>"

# 3. 发送消息获取助手回复
curl -s -X POST http://127.0.0.1:8000/api/conversations/<conversation_id>/messages \
  -H "Authorization: Bearer <你的个人访问令牌>" \
  -H "Content-Type: application/json" \
  -d '{"client_message_id": "demo_1", "text": "你好"}'
```

每个响应均携带服务端生成的 `X-Request-ID`（如 `req_a1b2c3d4e5f60718`），服务端控制台日志自动以 `[req_xxx]` 串联单次请求全过程。

### 3. 使用终端客户端（`cli/`）

另开一个终端窗口，使用与后端相同的个人访问令牌连接服务端：

```bash
cd cli
uv sync --locked
export MY_AGENT_ACCESS_TOKEN=<与后端 backend/.env 一致的令牌>

# 检查服务端连通性（免令牌）
uv run my-agent health

# 单次命令模式：创建会话 -> 发送消息 -> 查看历史 -> 列出会话
CONV_ID=$(uv run my-agent new --title "终端联调")
uv run my-agent send "$CONV_ID" "你好"
uv run my-agent history "$CONV_ID"
uv run my-agent list

# 交互式连续对话模式（支持 /new、/list、/switch <id>、/history、失败后 /retry、/quit）
uv run my-agent chat
```

### 4. 使用网页端（`frontend/`）

先启动后端服务（默认 `http://127.0.0.1:8000`），再另开一个终端启动 Vite 开发服务器：

```bash
cd frontend
npm ci
npm run dev
```

打开终端提示的本地地址（默认 `http://localhost:5173`）。开发服务器将 `/health` 与 `/api` 代理到后端，页面行为如下：

- 启动时自动检查服务健康状态，连接失败时显示错误提示与“重试”按钮；进入工作区后侧栏底部展示健康状态，可点击重新检查。
- 健康检查通过后输入与后端 `MY_AGENT_ACCESS_TOKEN` 一致的个人访问令牌（密码框输入）；令牌仅保存在当前页面内存，不会写入浏览器存储或 Cookie，刷新页面后需重新输入。
- 进入全屏聊天界面：左侧按今天/昨天/7 天内/更早分组展示会话列表，支持“开启新对话”“刷新会话”与“退出令牌”；右侧展示消息历史、空会话问候语与输入框。
- 令牌页、侧栏与状态页展示专属狐狸 Logo（`frontend/public/my-agent-fox.png`），空会话问候区展示大尺寸 Logo，浏览器标签页 favicon 复用同一资源。
- 支持 Enter 发送、Shift+Enter 换行，等待回复时禁用重复提交；发送失败保留消息与统一错误码/请求 ID，支持“重试发送”（复用同一 `client_message_id`）、“重新编辑”（原文重发复用 ID、修改后换新 ID）与“放弃”；切换会话时各自历史、草稿与在途回复互不串扰。
- 工作区请求返回 401 时清除内存令牌并退回令牌输入页。

前端单独检查命令：`npm run lint`、`npm run typecheck`、`npm run test`、`npm run build`（已在 `./scripts/check.sh` 中统一执行）。

轻量端到端测试使用 Playwright（单浏览器 Chromium，1 worker），自动在 `8010` 启动独立 SQLite 后端（测试库位于 frontend/test-results）并在 `5174` 启动 Vite 开发服务，无需手动启动服务或配置 `backend/.env`：

```bash
npm --prefix frontend run test:e2e
```

需要观察浏览器界面时运行 `npm --prefix frontend run test:e2e -- --headed`；测试失败后可在 `frontend/` 下运行 `npx playwright show-report` 查看报告。若运行环境没有系统 Chrome，可执行 `npx --prefix frontend playwright install chromium` 并设置 `PLAYWRIGHT_CHANNEL=chromium` 使用 Playwright 内置浏览器。

## 分支、提交与 PR 流程

1. 从最新 `main` 创建短期功能分支，例如 `feat/api-auth-errors`、`ci/quality-checks`。
2. 提交标题与 PR 标题遵循约定式提交：`<type>(<scope>): <摘要>`（允许的 `type` 见 [commitlint.config.mjs](commitlint.config.mjs)）。
   本地可用以下命令预检标题格式：
   ```bash
   printf '%s\n' "ci: 配置本地检查脚本与 GitHub Actions 质量门禁" \
     | npx --yes @commitlint/cli@19 --config commitlint.config.mjs
   ```
3. 提交前执行 `./scripts/check.sh` 确认全部通过。
4. 推送分支并在 GitHub 发起 Pull Request，按模板填写变更原因、验证证据与回退说明。
5. GitHub Actions（`PR Title` + `Backend Checks` + `E2E Checks`）通过且代码审查无阻塞项后，使用 **Squash and merge** 合并回 `main`。

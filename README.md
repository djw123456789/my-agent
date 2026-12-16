# My Agent · 个人 AI 助手

技术架构、交付目标与工程规范见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

当前阶段：**M1 进行中（已完成统一异常处理与个人访问令牌鉴权基座）**。

## 目录结构

```text
backend/            FastAPI 服务端（配置加载、全链路请求 ID 日志、/health 健康检查）
docs/               技术架构与工程交付规范
gitlog/             AI 执行 Git 命令的审计日志（按北京时间每日一文件）
scripts/check.sh    本地与 CI 共用的一键基础质量检查脚本
.github/            GitHub Actions 自动门禁与 PR 描述模板
```

## 环境要求

- Python 3.12+
- [uv](https://docs.astral.sh/uv/)（管理 Python 虚拟环境与 `uv.lock` 锁文件）
- 可选：Node.js 20+（用于在本地运行 `commitlint` 校验提交 / PR 标题）

## 快速开始

### 1. 运行基础质量检查（干净检出可直接执行）

```bash
./scripts/check.sh
```

该脚本会依次校验 `backend/uv.lock` 锁文件一致性、执行 `ruff check` 静态规范检查、`ruff format --check` 格式校验以及 `pytest` 单元测试。

### 2. 本地启动后端服务

```bash
cd backend
cp .env.example .env
# 编辑 backend/.env，将 MY_AGENT_ACCESS_TOKEN 替换为至少 16 位的随机令牌（例如 openssl rand -hex 24）
uv sync --locked
uv run uvicorn app.main:create_app --factory --reload --port 8000
```

验证健康检查接口与请求 ID 响应头：

```bash
curl -i http://127.0.0.1:8000/health
```

每个响应均携带服务端生成的 `X-Request-ID`（如 `req_a1b2c3d4e5f60718`），服务端控制台日志自动以 `[req_xxx]` 串联单次请求全过程。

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
5. GitHub Actions（`PR Title` + `Backend Checks`）通过且代码审查无阻塞项后，使用 **Squash and merge** 合并回 `main`。

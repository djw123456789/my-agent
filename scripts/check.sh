#!/usr/bin/env bash
# 仓库基础质量检查脚本：供开发者本地提交前自检与 GitHub Actions CI 统一调用。
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

# 输出带时间戳的普通追踪日志。
log_info() {
  printf '%s [INFO]  [check] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"
}

# 输出带时间戳的错误追踪日志到标准错误流。
log_error() {
  printf '%s [ERROR] [check] %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >&2
}

# 检查必需的命令行工具是否已安装。
require_command() {
  local cmd="$1"
  if ! command -v "$cmd" >/dev/null 2>&1; then
    log_error "未找到必需工具: ${cmd}，请先按 README.md 安装后再运行检查"
    exit 1
  fi
}

# 对单个由 uv 管理的 Python 子工程执行锁文件校验、Ruff 规范、格式校验与 Pytest 单测。
run_uv_project_checks() {
  local label="$1"
  local project_dir="$2"
  log_info "开始 ${label} 质量检查 dir=${project_dir}"

  require_command uv

  log_info "[${label}] 步骤 1/4：校验 uv.lock 锁文件并同步虚拟环境"
  uv --directory "${project_dir}" sync --locked

  log_info "[${label}] 步骤 2/4：执行 Ruff 静态代码规范检查"
  uv --directory "${project_dir}" run --locked ruff check .

  log_info "[${label}] 步骤 3/4：执行 Ruff 代码格式一致性检查"
  uv --directory "${project_dir}" run --locked ruff format --check .

  log_info "[${label}] 步骤 4/4：执行 Pytest 单元测试"
  uv --directory "${project_dir}" run --locked pytest -v

  log_info "${label} 质量检查通过"
}

# 对 Node 前端子工程执行锁定依赖安装、Oxlint、TypeScript 类型检查、Vitest 与生产构建。
run_frontend_checks() {
  local label="$1"
  local project_dir="$2"
  log_info "开始 ${label} 质量检查 dir=${project_dir}"

  require_command node
  require_command npm

  log_info "[${label}] 步骤 1/5：按 package-lock.json 安装锁定依赖"
  npm --prefix "${project_dir}" ci --no-audit --no-fund

  log_info "[${label}] 步骤 2/5：执行 Oxlint 静态代码规范检查"
  npm --prefix "${project_dir}" run lint

  log_info "[${label}] 步骤 3/5：执行 TypeScript 类型检查"
  npm --prefix "${project_dir}" run typecheck

  log_info "[${label}] 步骤 4/5：执行 Vitest 单元与组件测试"
  npm --prefix "${project_dir}" run test

  log_info "[${label}] 步骤 5/5：执行生产构建验证"
  npm --prefix "${project_dir}" run build

  log_info "${label} 质量检查通过"
}

# 沿用后端的锁定工具链，脚本测试不登录仓库也不需要运行 Docker。
run_script_checks() {
  local scripts_dir="${REPO_ROOT}/scripts"
  local backend_dir="${REPO_ROOT}/backend"
  log_info "开始镜像交付脚本检查"
  uv --directory "${backend_dir}" run --locked ruff check --config pyproject.toml "${scripts_dir}"
  uv --directory "${backend_dir}" run --locked ruff format --config pyproject.toml --check "${scripts_dir}"
  uv --directory "${backend_dir}" run --locked python -m unittest discover -s "${scripts_dir}" -p 'test_*.py'
  log_info "镜像交付脚本检查通过"
}

# 主入口：按模块依次运行当前仓库的全部基础质量门禁。
main() {
  log_info "启动仓库基础检查 repo_root=${REPO_ROOT}"
  run_uv_project_checks "backend" "${REPO_ROOT}/backend"
  run_script_checks
  run_uv_project_checks "cli" "${REPO_ROOT}/cli"
  run_frontend_checks "frontend" "${REPO_ROOT}/frontend"
  log_info "全部基础检查通过"
}

main "$@"

# My Agent 首次部署手册

适用于一台新租的 2 核 4 GB Linux 主机和一台 Mac。由你在 GitHub 发布镜像，在服务器用 Docker Compose 按摘要启动单实例，Mac 通过 SSH 隧道访问。服务器无需拉源码、编译前端、安装 MySQL 或部署模型。仅最后切换真实模型后发送消息才产生模型费用。

使用包含 R-18 修复的 main、[发布工作流](../.github/workflows/release.yml) 和 [Compose 清单](../compose.yaml)。核对本地清单与发布提交一致。若清单已更新，重新获取该版本的校验值。每一步通过后再继续。

## 1. Mac 终端 A 连接新机

安全组仅向你的管理 IP 放行 SSH，保留对外 HTTPS 和 DNS。不放行 8000、18000 或 Docker 管理端口。使用云控制台显示的新机用户名和地址，首次登录核对 SSH 主机指纹。以下假设 SSH 端口为 22，已配置好 SSH 密钥。自定义端口可在本机 SSH 配置中建别名，后续 ssh 与 scp 都用该别名。

```bash
TARGET='ubuntu@新服务器地址'
ssh -o ExitOnForwardFailure=yes -L 127.0.0.1:18000:127.0.0.1:8000 "$TARGET"
```

保持终端 A 开启。后续标注“服务器”的命令都在这里运行，使用 Bash。断线后重复上面命令，再进入原部署目录。SSH 隧道关闭只会断开本地访问。参考 [OpenSSH 本地转发](https://man.openbsd.org/ssh.1#L)。

## 2. 服务器检查与 Docker 安装

```bash
cat /etc/os-release
uname -m
free -h
df -h /
ss -ltn 'sport = :8000'
docker version
docker compose version
```

- `x86_64` 对应 `linux/amd64`，`aarch64` 或 `arm64` 对应 `linux/arm64`。其他架构先停下。
- 确认实际内存和磁盘有余量，8000 没有监听进程。若占用，换空闲端口并同步修改隧道最右侧的 8000 和下文的 MY_AGENT_PORT、服务器探测地址。保留容器内部的 8000。
- 已有 Docker Engine 且 `docker compose` 可用就跳过安装。Docker 权限不足时先用 `sudo docker version` 确认。建议使用 Engine 28 或更高版本，旧版本存在[同一二层网络访问回环发布端口的例外](https://docs.docker.com/engine/network/port-publishing/)。不要为了本项目重装已有服务的 Docker。

**仅空白 Ubuntu 22.04／24.04／26.04 或 Debian 12／13 且尚未安装 Docker 时执行**。使用 root，普通管理用户先 `sudo -i`，安装完成后 `exit` 回原登录用户。若已有发行版 Docker、containerd、Kubernetes 或其他容器服务，先核实冲突，勿删除现有软件。其他发行版按 [Docker 对应系统安装页](https://docs.docker.com/engine/install/) 操作。

Ubuntu 26.04.1 的 `VERSION_ID` 是 `26.04`，使用 [resolute 的 amd64 软件包](https://download.docker.com/linux/ubuntu/dists/resolute/pool/stable/amd64/)。下方命令使用 Docker 官方 APT 源。若系统提示已有冲突包，先检查用途。若下载失败，核对 DNS、出网和系统时间，修复后重试，保留 TLS 和签名校验。

```bash
(
  set -eu
  . /etc/os-release
  case "$ID-$VERSION_ID" in
    ubuntu-22.04|ubuntu-24.04|ubuntu-26.04|debian-12|debian-13) ;;
    *) echo '请按当前发行版的官方说明安装'; exit 1 ;;
  esac
  conflicts=$(dpkg-query -W -f='${db:Status-Status} ${Package}\n' |
    awk '$1 == "installed" && $2 ~ /^(docker\.io|docker-compose|docker-compose-v2|docker-doc|docker-buildx|podman-docker|containerd|runc)$/ {print $2}')
  if [ -n "$conflicts" ]; then
    printf '请先核对已安装的冲突包\n%s\n' "$conflicts"
    exit 1
  fi
  apt-get update
  apt-get install -y --no-remove ca-certificates curl
  curl -fsS --max-time 20 -o /dev/null "https://download.docker.com/linux/$ID/dists/$VERSION_CODENAME/Release"
  install -d -m 0755 /etc/apt/keyrings
  curl -fsSL "https://download.docker.com/linux/$ID/gpg" -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  cat > /etc/apt/sources.list.d/docker.sources <<EOF
Types: deb
URIs: https://download.docker.com/linux/$ID
Suites: $VERSION_CODENAME
Components: stable
Architectures: $(dpkg --print-architecture)
Signed-By: /etc/apt/keyrings/docker.asc
EOF
  apt-get update
  apt-get install -y --no-remove docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  systemctl enable --now docker
  systemctl is-active docker
  systemctl is-enabled docker
  docker version
  docker compose version
)
```

参考 [Docker Ubuntu 安装](https://docs.docker.com/engine/install/ubuntu/)和 [Debian 安装](https://docs.docker.com/engine/install/debian/)。成功时依次看到 `active`、`enabled`、客户端、服务端以及 Compose 版本。若服务启动失败，运行 `journalctl -u docker -n 40 --no-pager` 查看原因。

在原登录用户下用 GET 检查 GHCR。不要加 `-I`，那会发送 HEAD，可能收到 405。匿名 GET 返回 401 或 200 表示接口可达，私有镜像读取权限仍要通过实际拉取确认。DNS、TLS 错误或超时先排查服务器网络。不关闭证书校验。

```bash
curl -sS --max-time 15 -o /dev/null -w 'GHCR HTTP %{http_code}\n' https://ghcr.io/v2/
```

确认结果后再新建独立目录。

```bash
mkdir -m 700 "$HOME/my-agent"
cd "$HOME/my-agent"
pwd
```

若目录已存在，先检查内容，不要覆盖旧配置。记录绝对路径。若 Docker 需要管理员权限，现在可执行 `sudo -s`，确认 `pwd` 仍然是刚才的路径，否则用绝对路径切回。后续服务器命令都在此目录执行。

## 3. Mac 终端 B 只上传清单

在新终端重新设置同一个目标。校验值应该为 `6171e548513d0090638ecaaa9f52bccafc45af2a51f89ad6ef818051e2e842d5`。仅上传这个文件，不发送本地开发配置或 SQLite 库。

```bash
cd /Users/djw/Documents/python_workspace/learn_recent/my-agent
TARGET='ubuntu@新服务器地址'
shasum -a 256 compose.yaml
scp compose.yaml "$TARGET:my-agent/compose.yaml"
```

在服务器上核对，预期 `compose.yaml: OK`。

```bash
echo '6171e548513d0090638ecaaa9f52bccafc45af2a51f89ad6ef818051e2e842d5  compose.yaml' | sha256sum -c -
```

## 4. GitHub 网页先验证，再由你正式发布

**不要重跑 #2 或旧工作流。** 原公开包已由用户删除。新包名为 `my-agent-private`，源代码仓库仍为 `my-agent`。先将修复合并到 main，若界面没有“仅初始化私有包”，请停下。

1. 确认 [CI](https://github.com/djw123456789/my-agent/actions/workflows/ci.yml) 在本次 main 提交上通过，记下完整提交 SHA。
2. 在 [Release image](https://github.com/djw123456789/my-agent/actions/workflows/release.yml) 点击 Run workflow，选 `main`、`v0.1.0`、`linux/amd64`。两个选项都不勾选先验证构建。两项同时勾选会被拒绝。
3. 同一提交只勾“仅初始化私有包”。预期 verify、initialize 成功，publish 跳过。到 [Packages](https://github.com/djw123456789?tab=packages) 确认 `my-agent-private` 为 Private，首次仅有 `privacy-check`。此标签只含空目录，请保留。若为 Public 或检查失败，停止操作。若仍为 Private 且只是接口同步延迟，可稍后仅重试初始化。
4. 人工确认后只勾“发布业务镜像”。预期 verify、publish 成功，initialize 跳过。脚本要求明确 private、登录后可读占位摘要、匿名被拒。404 或其他无法确认的情况会阻止上传。核对 `v0.1.0` 和 `sha-<完整提交号>` 指向同一摘要。发布期间不要更改包权限或删除包，外部修改与写入无法原子同步。
5. 从作业摘要“回拉复验通过”行复制完整的 `ghcr.io/djw123456789/my-agent-private@sha256:…`。只复制镜像地址，不含版本或平台。构建日志中的本地镜像 ID 不能用于部署。若只写了提交标签，核实失败原因和原构建后再重试，不强行删除或覆盖标签。

## 5. 服务器按摘要拉取私有镜像

准备三种独立凭据，均不要发给他人或提交 Git。

| 凭据 | 用途 | 保管 |
| --- | --- | --- |
| GitHub PAT (classic) | 仅拉取私有镜像 | 有包读取权限的账号创建，短有效期，只选 `read:packages` |
| MY_AGENT_ACCESS_TOKEN | 网页和 CLI 登录 | Mac 生成并存密码管理器，在服务器保存为 600 权限文件 |
| MY_AGENT_LLM_API_KEY | 后端调用模型 | 固定回复验收后输入，仅保存在服务器模型配置文件 |

从 [GitHub Tokens (classic)](https://github.com/settings/tokens) 生成令牌。按 [GHCR 认证说明](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry)使用拥有该包读取权限的 GitHub 用户名。下面默认账号为 `djw123456789`。在 Docker 出现 Password 提示时粘贴 PAT，不要在命令行拼接令牌。临时登录配置仅用于这次拉取。

```bash
{
  read -rp '粘贴完整的镜像摘要地址: ' IMAGE
  (
    set -eu
    umask 077
    [[ "$IMAGE" =~ ^ghcr\.io/djw123456789/my-agent-private@sha256:[0-9a-f]{64}$ ]] || { echo '摘要地址无效'; exit 1; }
    auth_dir=$(mktemp -d)
    trap 'rm -rf -- "$auth_dir"' EXIT
    docker --config "$auth_dir" login ghcr.io -u djw123456789
    docker --config "$auth_dir" pull "$IMAGE"
    docker image inspect "$IMAGE" --format '{{.Os}}/{{.Architecture}} {{index .Config.Labels "org.opencontainers.image.version"}} {{index .Config.Labels "org.opencontainers.image.revision"}}'
  )
}
```

预期输出目标平台、`v0.1.0`、第 4 节记录的完整提交号。不一致就停止。若报 denied，检查用户名、令牌期限、read:packages 和包访问权限。后续启动只使用已拉取的本地镜像。也可以在 GitHub 撤销仅用于本次下载的 PAT，下次更新再申请。

## 6. 建立固定回复配置并启动

Mac 终端 B 生成 64 位十六进制个人令牌，命令无回显。立即从剪贴板存入密码管理器。

```bash
openssl rand -hex 32 | tr -d '\n' | pbcopy
```

服务器先确认仍在专用目录，`IMAGE` 是第 5 步拉取成功的完整引用。如果重连过，重新执行第 5 步的 read 命令。下面的初始化只运行一次，已有文件不会被覆盖。用同一项目名保留 SQLite 卷。日志轮换只影响新建的 agent 容器。

```bash
(
  set -euC
  umask 077
  [[ "$IMAGE" =~ ^ghcr\.io/djw123456789/my-agent-private@sha256:[0-9a-f]{64}$ ]] || exit 1
  docker image inspect "$IMAGE" >/dev/null
  read -rsp '粘贴刚生成的个人令牌: ' APP_TOKEN
  echo
  [[ "$APP_TOKEN" =~ ^[a-f0-9]{64}$ ]] || { echo '令牌长度或格式错误'; exit 1; }
  printf 'MY_AGENT_ACCESS_TOKEN=%s\nMY_AGENT_RESPONDER_MODE=fixed\n' "$APP_TOKEN" > fixed.env
  cat > .env <<EOF
COMPOSE_PROJECT_NAME=my-agent-prod
MY_AGENT_IMAGE=$IMAGE
MY_AGENT_ENV_FILE=./fixed.env
MY_AGENT_PORT=8000
EOF
  cat > compose.override.yaml <<'EOF'
services:
  agent:
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"
EOF
)
```

运行前确认固定回复和配置文件就绪。使用 `config --quiet` 避免把令牌展开到终端。若 `config --images` 输出并非刚才的完整摘要，检查 .env、当前目录和同名 shell 环境变量，先不要启动。

```bash
docker compose config --quiet
docker compose config --images
docker compose up -d --pull never --wait --wait-timeout 90
docker compose ps
curl -fsS http://127.0.0.1:8000/health
curl -sS -o /dev/null -w 'HTTP %{http_code}\n' http://127.0.0.1:8000/api/conversations
```

预期 agent 为 healthy，端口为 `127.0.0.1:8000->8000/tcp`，健康接口含 `status=ok` 和 `version=0.1.0`，无令牌的业务请求返回 401。失败时先看第 10 节。[Compose 启动参数](https://docs.docker.com/reference/cli/docker/compose/up/)

## 7. 你可以这样验收

1. Mac 浏览器打开 [本地隧道入口](http://127.0.0.1:18000)。先输入错误令牌，预期不能进入会话。再粘贴第 6 步的个人令牌，点击“进入会话”。
2. 点击“开启新对话”，发送“部署验收 A”。收到固定回复。再次点击“开启新对话”，发送“部署验收 B”，确认 B 看不到 A 的内容。这会在你的新卷中保留两条测试会话，不调用付费模型。
3. 在服务器运行以下命令。容器会短暂停止。刷新浏览器，用原令牌重新登录，切回 A，应该只有原来的一问一答。若历史不见了，先检查项目名和卷，暂时不要继续操作。

```bash
docker compose up -d --force-recreate --pull never --wait --wait-timeout 90
docker compose ps
docker stats --no-stream "$(docker compose ps -q agent)"
```

4. 可选，在 Mac 终端 B 复测命令行。需要 uv。进入交互后，按提示输入同一个个人令牌，依次输入 `/new`、`终端验收`、`/history`、`/quit`。预期历史包含本轮问答，刷新网页能看到新会话。

```bash
cd /Users/djw/Documents/python_workspace/learn_recent/my-agent/cli
unset MY_AGENT_ACCESS_TOKEN MY_AGENT_TOKEN
uv run --locked my-agent --base-url http://127.0.0.1:18000 chat
```

## 8. 服务器备份并验证恢复

在升级前和有重要会话后定期备份。用镜像内的 [SQLite 在线备份](https://docs.python.org/3/library/sqlite3.html#sqlite3.Connection.backup) 读取数据库，使用临时文件生成一致性副本，再将副本导入隔离库检查。不会覆盖线上数据。备份包含私人聊天，目录仅供管理员使用，另存一份到加密的异机存储。

```bash
(
  set -eu
  umask 077
  mkdir -p backups
  file="backups/chat-$(date -u +%Y%m%dT%H%M%SZ)-$$.sqlite3"
  docker compose exec -T agent python - <<'PY' > "$file.part"
import shutil
import sqlite3
import sys
import tempfile

with tempfile.TemporaryDirectory() as folder:
    path = folder + "/snapshot.sqlite3"
    source = sqlite3.connect("file:/data/my-agent.sqlite3?mode=ro", uri=True)
    target = sqlite3.connect(path)
    source.backup(target)
    target.close()
    source.close()
    with open(path, "rb") as snapshot:
        shutil.copyfileobj(snapshot, sys.stdout.buffer)
PY
  docker compose exec -T agent python -c '
import shutil, sqlite3, sys, tempfile
with tempfile.TemporaryDirectory() as folder:
    path = folder + "/restore.sqlite3"
    with open(path, "wb") as copy:
        shutil.copyfileobj(sys.stdin.buffer, copy)
    db = sqlite3.connect("file:" + path + "?mode=ro", uri=True)
    if db.execute("PRAGMA integrity_check").fetchone() != ("ok",):
        sys.exit("备份完整性检查失败")
    print("integrity_check=ok, messages =", db.execute("SELECT count(*) FROM messages").fetchone()[0])
    db.close()
' < "$file.part"
  mv "$file.part" "$file"
  sha256sum "$file"
)
```

预期完整性检查为 ok，执行完第 7 步的两轮对话后应至少有 4 条消息。只有检查成功才会生成正式备份文件。若只剩 .part、消息数异常或磁盘不足，先排查，不升级。完整灾备还需在独立项目和卷上使用备份启动服务并验证历史。

## 9. 切换到真实模型

先确认 [DeepSeek 账号、余额和模型](https://api-docs.deepseek.com/quick_start/pricing/) 可用。仅在你决定启用真实模型后操作。该步骤从 fixed.env 复用个人令牌，把模型密钥放在独立文件，保留固定模式用于恢复。示例沿用项目的 DeepSeek 配置，其他供应商需同步调整地址、模型和密钥。

```bash
(
  set -euC
  umask 077
  read -rsp '粘贴 DeepSeek API Key: ' MODEL_KEY
  echo
  [[ "$MODEL_KEY" =~ ^[A-Za-z0-9._-]+$ ]] || { echo '请核对密钥格式'; exit 1; }
  {
    grep '^MY_AGENT_ACCESS_TOKEN=' fixed.env
    printf '%s\n' 'MY_AGENT_RESPONDER_MODE=llm' 'MY_AGENT_LLM_MODEL=deepseek-flash'
    printf '%s\n' 'MY_AGENT_LLM_BASE_URL=https://api.deepseek.com/v1'
    printf 'MY_AGENT_LLM_API_KEY=%s\n' "$MODEL_KEY"
  } > llm.env
  sed -i 's|^MY_AGENT_ENV_FILE=.*|MY_AGENT_ENV_FILE=./llm.env|' .env
  docker compose config --quiet
  docker compose up -d --pull never --force-recreate --wait --wait-timeout 90
)
```

健康检查只验证服务启动。新开会话发送“你好”，收到模型生成的内容才证明真实链路可用。真实请求会将本轮和相关历史发送至模型提供商并可能收费。需要验证工具时另问“上海现在几点？”，对照日志中的 `get_current_time` 和请求 ID。进一步按 [R1–R3](ARCHITECTURE.md) 验收网页、终端、上下文和工具。若已生成 llm.env，不要重复初始化，修改密钥后重建容器。

## 10. 排障、暂停与回退

服务器查看运行状态、容器日志和卷。反馈问题时只提供步骤、错误摘要、脱敏后的请求 ID。不要发送完整环境、未筛选的 inspect、令牌或密钥。

```bash
docker compose ps -a
docker compose logs --tail 50 agent
docker volume inspect my-agent-prod_chat-data --format '{{.Name}}'
df -h /
```

- 浏览器打不开而服务器健康正常时，检查终端 A 是否断开。重建隧道。若本机 18000 被占用，只更换隧道左侧的本地端口和浏览器地址。
- 401 出现在未认证业务请求时符合预期。网页 401 要输入个人令牌。模型报错时核对供应商、密钥、账户状态与网络。需要恢复固定模式时在服务器运行以下命令，不改动 SQLite 卷。

```bash
sed -i 's|^MY_AGENT_ENV_FILE=.*|MY_AGENT_ENV_FILE=./fixed.env|' .env
docker compose up -d --pull never --force-recreate --wait --wait-timeout 90
```

- 停机使用 `docker compose stop`，恢复使用 `docker compose up -d --pull never --wait`。不要执行 `docker compose down -v` 或清理数据卷。关闭 SSH 隧道用 `exit` 退出登录，若进入过管理员 shell 先从该 shell 退出。
- 首版没有旧版本。切回 fixed 只恢复配置。第二版上线前保留原摘要、清单、配置和已验证备份，停止写入后确认数据库兼容性。兼容时恢复上版清单及配置，改回旧摘要，重建并核对健康、版本和原有会话。不兼容时先保留当前数据，在新卷验证备份，明确新增数据处理办法再切换。
- 记录提交 SHA、Actions 链接、平台、镜像摘要、部署时间、健康结果、重建前后消息数、备份校验值与脱敏请求 ID。实际完成第二版上线及跨版本回退后，才可标记 R4 完成。

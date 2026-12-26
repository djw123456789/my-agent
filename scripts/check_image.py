"""在一次性 Compose 项目中验证本地镜像、同源资源、鉴权和跨容器重放。"""

import argparse
import json
import os
import re
import secrets
import subprocess
import tempfile
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
HTTP = build_opener(ProxyHandler({}))


def check(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def check_health(health: dict, expected_version: str | None) -> None:
    """发布检查要核对应用实际返回的版本，避免只改镜像标签。"""
    check(health.get("status") == "ok", "健康检查失败")
    if expected_version is not None:
        check(health.get("version") == expected_version, "服务版本与发行标签不一致")


def verify(origin: str, token: str, restart, expected_version: str | None = None) -> None:
    """以固定回复模式走业务接口，绝不把令牌写入日志。"""

    def request(path, data=None, auth=True):
        headers = {"Authorization": f"Bearer {token}"} if auth else {}
        body = None
        if data is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(data).encode()
        with HTTP.open(Request(origin + path, body, headers), timeout=10) as response:
            return response.read()

    html = request("/", auth=False).decode()
    assets = re.findall(r'(?:src|href)="(/assets/[^"]+)"', html)
    check("My Agent" in html and bool(assets), "首页未引用生产资源")
    for path in [*assets, "/my-agent-fox.png"]:
        check(bool(request(path, auth=False)), f"空资源 {path}")
    check_health(json.loads(request("/health", auth=False)), expected_version)
    try:
        request("/api/conversations", auth=False)
    except HTTPError as exc:
        check(exc.code == 401, "未认证访问应返回 401")
    else:
        raise RuntimeError("未认证请求被接受")
    print("首页、静态资源、健康检查和 401 验证通过", flush=True)

    cid = json.loads(request("/api/conversations", {}))["conversation_id"]
    path = f"/api/conversations/{cid}/messages"
    payload = {"client_message_id": "image-check", "text": "镜像验收"}
    first = json.loads(request(path, payload))
    check(
        not first["replayed"] and "固定回复" in first["reply"]["content"],
        "首次发送失败",
    )

    origin = restart()
    check_health(json.loads(request("/health", auth=False)), expected_version)
    replay = json.loads(request(path, payload))
    check(replay == {**first, "replayed": True}, "重建后未能重放原始回复")
    check(len(json.loads(request(path))["items"]) == 2, "历史丢失或重复写入")
    print(f"容器重建、两条历史与幂等重放通过 request_id={first['request_id']}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", nargs="?", default="my-agent:local")
    parser.add_argument("--expected-version", help="应由 /health 返回的应用版本，例如 0.1.0")
    args = parser.parse_args()
    project = "my-agent-check-" + secrets.token_hex(6)
    with tempfile.TemporaryDirectory() as temp:
        token = secrets.token_hex(24)
        config = Path(temp) / "check.env"
        config.write_text(f"MY_AGENT_RESPONDER_MODE=fixed\nMY_AGENT_ACCESS_TOKEN={token}\n")
        env = dict(
            os.environ,
            MY_AGENT_IMAGE=args.image,
            MY_AGENT_ENV_FILE=str(config),
            MY_AGENT_PORT="0",
        )

        def compose(*params, capture=False):
            cmd = ["docker", "compose", "-f", "compose.yaml", "-p", project, *params]
            result = subprocess.run(
                cmd,
                cwd=ROOT,
                env=env,
                text=True,
                capture_output=capture,
                check=True,
            )
            return result.stdout.strip() if capture else None

        def start():
            compose(
                "up",
                "-d",
                "--force-recreate",
                "--pull",
                "never",
                "--wait",
                "--wait-timeout",
                "90",
            )
            address = compose("port", "agent", "8000", capture=True)
            check(address.startswith("127.0.0.1:"), "服务未限定在本机回环地址")
            return "http://" + address

        try:
            verify(start(), token, start, args.expected_version)
        except Exception:
            compose("logs", "--tail", "30", "agent")
            raise
        finally:
            # 仅销毁随机项目及其临时测试卷，绝不操作常规部署的卷。
            compose("down", "--volumes", "--timeout", "10")


if __name__ == "__main__":
    main()

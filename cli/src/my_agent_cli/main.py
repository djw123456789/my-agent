"""终端命令行入口：支持单次子命令操作与交互式连续对话。

使用示例::

    export MY_AGENT_ACCESS_TOKEN=dev-token-0123456789abcdef
    my-agent health
    my-agent new
    my-agent send <conversation_id> "你好"
    my-agent chat
"""

from __future__ import annotations

import argparse
import getpass
import logging
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, TextIO

import httpx

from my_agent_cli import __version__
from my_agent_cli.client import ApiClient, ApiError, ConnectionFailedError, new_client_message_id

logger = logging.getLogger("my_agent_cli")

DEFAULT_BASE_URL = "http://127.0.0.1:8000"

# 标准进程退出码
EXIT_OK = 0
EXIT_API_ERROR = 1
EXIT_USAGE = 2
EXIT_CONNECTION = 3


@dataclass
class FailedMessage:
    """交互式会话中最近一次发送失败的上下文，供 ``/retry`` 在同一会话内幂等重试。"""

    conversation_id: str
    client_message_id: str
    text: str


def setup_logging(verbosity: int, err_stream: TextIO) -> None:
    """初始化 CLI 专用日志处理器，将追踪日志输出到标准错误流以免污染标准输出。

    :param verbosity: 0=WARNING，1=INFO（``-v``），2 及以上=DEBUG（``-vv``）。
    :param err_stream: 日志输出流（默认 ``sys.stderr``）。
    """
    level = (logging.WARNING, logging.INFO, logging.DEBUG)[min(max(verbosity, 0), 2)]
    for existing in list(logger.handlers):
        if getattr(existing, "_my_agent_cli_handler", False):
            logger.removeHandler(existing)

    handler = logging.StreamHandler(err_stream)
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-5s %(name)s: %(message)s"))
    handler._my_agent_cli_handler = True  # type: ignore[attr-defined]
    logger.addHandler(handler)
    logger.setLevel(level)

    # 压低 httpx / httpcore 内置请求日志级别，避免重复打印或暴露原始路径细节
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


def build_parser() -> argparse.ArgumentParser:
    """构建命令行参数解析器（刻意不提供明文 ``--token`` 参数，防止暴露于系统进程列表）。"""
    parser = argparse.ArgumentParser(
        prog="my-agent",
        description=(
            "个人 AI 助手终端客户端（通过环境变量 MY_AGENT_ACCESS_TOKEN 或无回显提示读取令牌）"
        ),
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--base-url",
        default=os.environ.get("MY_AGENT_BASE_URL", DEFAULT_BASE_URL),
        help=f"服务端地址（默认取 MY_AGENT_BASE_URL 或 {DEFAULT_BASE_URL}）",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="HTTP 请求超时时间（秒，默认 60）",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="输出追踪日志到 stderr（-v 为 INFO，-vv 为 DEBUG）",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("health", help="检查服务端进程是否正常响应（免令牌）")

    new_parser = subparsers.add_parser("new", help="创建新会话并输出会话 ID")
    new_parser.add_argument("--title", help="可选会话标题")

    subparsers.add_parser("list", help="按最近活动顺序列出会话")

    history_parser = subparsers.add_parser("history", help="查看指定会话的消息历史")
    history_parser.add_argument("conversation_id", help="目标会话 ID")

    send_parser = subparsers.add_parser("send", help="向指定会话发送单条消息并打印回复")
    send_parser.add_argument("conversation_id", help="目标会话 ID")
    send_parser.add_argument("text", help="要发送的消息文本")
    send_parser.add_argument(
        "--client-message-id",
        help="可选客户端消息 ID；重试此前失败消息时传入原值以保证幂等",
    )

    chat_parser = subparsers.add_parser("chat", help="进入交互式连续对话模式")
    chat_parser.add_argument("conversation_id", nargs="?", help="继续已有会话 ID；省略则自动新建")
    return parser


def resolve_access_token(
    *,
    is_tty: bool,
    prompt_token: Callable[[str], str],
    err: TextIO,
) -> str | None:
    """从环境变量或交互式无回显提示读取并校验个人访问令牌（报错时不回显令牌原文）。"""
    raw_token = os.environ.get("MY_AGENT_ACCESS_TOKEN") or os.environ.get("MY_AGENT_TOKEN")
    if raw_token is None or not raw_token.strip():
        if not is_tty:
            print(
                "错误：未检测到个人访问令牌，请先设置环境变量 MY_AGENT_ACCESS_TOKEN",
                file=err,
            )
            return None
        try:
            raw_token = prompt_token("个人访问令牌：")
        except (EOFError, KeyboardInterrupt):
            print("\n已取消输入访问令牌", file=err)
            return None

    token = raw_token.strip()
    if not token:
        print("错误：个人访问令牌不能为空", file=err)
        return None
    if not token.isascii() or any(ch.isspace() or not ch.isprintable() for ch in token):
        print("错误：访问令牌格式不合法（仅允许可见 ASCII 非空白字符）", file=err)
        return None
    return token


def format_message(message: dict[str, Any]) -> str:
    """将单条消息字典格式化为终端阅读文本。"""
    speaker = "你" if message.get("role") == "user" else "助手"
    return f"{speaker}：{message.get('content', '')}"


def print_conversations(items: list[dict[str, Any]], out: TextIO) -> None:
    """向指定输出流打印会话列表。"""
    if not items:
        print("（暂无会话）", file=out)
        return
    for item in items:
        print(
            f"{item.get('conversation_id')}  {item.get('updated_at')}  {item.get('title')}",
            file=out,
        )


def run_chat(
    client: ApiClient,
    conversation_id: str | None,
    out: TextIO,
    *,
    read_line: Callable[[str], str] = input,
) -> int:
    """运行交互式连续对话循环。

    支持内置命令：``/new [标题]``、``/list``、``/switch <id>``、``/history``、
    ``/retry``、``/help``、``/quit``。
    """
    if conversation_id is None:
        created = client.create_conversation()
        active_id = str(created["conversation_id"])
        print(f"已新建会话 {active_id}", file=out)
    else:
        active_id = conversation_id
        for message in client.list_messages(active_id):
            print(format_message(message), file=out)
    print("输入消息开始对话，/help 查看命令，/quit 退出。", file=out)

    failed: FailedMessage | None = None
    while True:
        try:
            line = read_line("> ").strip()
        except (EOFError, KeyboardInterrupt):
            print(file=out)
            return EXIT_OK

        if not line:
            continue
        if line in ("/quit", "/exit"):
            return EXIT_OK
        if line == "/help":
            print("可用命令：/new [标题]  /list  /switch <id>  /history  /retry  /quit", file=out)
            continue

        try:
            if line == "/new" or line.startswith("/new "):
                title_arg = line[4:].strip() or None
                created = client.create_conversation(title_arg)
                active_id = str(created["conversation_id"])
                failed = None
                print(f"已新建会话 {active_id}", file=out)
                continue

            if line == "/list":
                print_conversations(client.list_conversations(), out)
                continue

            if line == "/switch" or line.startswith("/switch "):
                target_id = line[7:].strip()
                if not target_id:
                    print("用法：/switch <conversation_id>", file=out)
                    continue
                messages = client.list_messages(target_id)
                active_id = target_id
                failed = None
                print(f"已切换到会话 {active_id}", file=out)
                for message in messages:
                    print(format_message(message), file=out)
                continue

            if line == "/history":
                for message in client.list_messages(active_id):
                    print(format_message(message), file=out)
                continue

            if line == "/retry":
                if failed is None or failed.conversation_id != active_id:
                    print("当前会话没有需要重试的消息", file=out)
                    continue
                client_message_id, text = failed.client_message_id, failed.text
            else:
                client_message_id, text = new_client_message_id(), line

            try:
                result = client.send_message(
                    active_id,
                    text,
                    client_message_id=client_message_id,
                )
            except (ApiError, ConnectionFailedError):
                failed = FailedMessage(
                    conversation_id=active_id,
                    client_message_id=client_message_id,
                    text=text,
                )
                raise

            failed = None
            print(format_message(result["reply"]), file=out)
            logger.info("交互消息收到回复 request_id=%s", result.get("request_id"))
        except ApiError as exc:
            logger.warning("接口调用返回错误 code=%s request_id=%s", exc.code, exc.request_id)
            print(f"出错了：{exc}", file=out)
            if failed is not None and failed.conversation_id == active_id:
                print(
                    f"输入 /retry 可使用原消息 ID（{failed.client_message_id}）重试",
                    file=out,
                )
        except ConnectionFailedError as exc:
            print(f"连接失败：{exc}", file=out)
            if failed is not None and failed.conversation_id == active_id:
                print(
                    f"输入 /retry 可使用原消息 ID（{failed.client_message_id}）重试",
                    file=out,
                )
        except ValueError as exc:
            print(f"参数错误：{exc}", file=out)


def dispatch(
    args: argparse.Namespace,
    client: ApiClient,
    out: TextIO,
    err: TextIO,
) -> int:
    """按解析后的子命令分发执行并返回退出码。"""
    if args.command == "health":
        health_data = client.health()
        print(f"status={health_data.get('status')} version={health_data.get('version')}", file=out)
        return EXIT_OK

    if args.command == "new":
        created = client.create_conversation(args.title)
        print(created["conversation_id"], file=out)
        return EXIT_OK

    if args.command == "list":
        print_conversations(client.list_conversations(), out)
        return EXIT_OK

    if args.command == "history":
        for message in client.list_messages(args.conversation_id):
            print(format_message(message), file=out)
        return EXIT_OK

    if args.command == "send":
        msg_id = args.client_message_id or new_client_message_id()
        try:
            result = client.send_message(
                args.conversation_id,
                args.text,
                client_message_id=msg_id,
            )
        except (ApiError, ConnectionFailedError):
            print(f"（重试该消息可附加 --client-message-id {msg_id}）", file=err)
            raise
        print(format_message(result["reply"]), file=out)
        print(f"（请求 ID：{result.get('request_id')}）", file=err)
        return EXIT_OK

    if args.command == "chat":
        return run_chat(client, args.conversation_id, out)

    return EXIT_USAGE


def main(
    argv: list[str] | None = None,
    *,
    out: TextIO | None = None,
    err: TextIO | None = None,
    transport: httpx.BaseTransport | None = None,
    is_tty: bool | None = None,
    prompt_token: Callable[[str], str] = getpass.getpass,
) -> int:
    """命令行主函数，所有外部 I/O 均可注入以便测试隔离。"""
    out_stream = out if out is not None else sys.stdout
    err_stream = err if err is not None else sys.stderr
    tty_flag = sys.stdin.isatty() if is_tty is None else is_tty

    args = build_parser().parse_args(argv)
    setup_logging(args.verbose, err_stream)

    token: str | None = None
    if args.command != "health":
        token = resolve_access_token(is_tty=tty_flag, prompt_token=prompt_token, err=err_stream)
        if token is None:
            return EXIT_USAGE

    logger.info("执行命令 command=%s base_url=%s", args.command, args.base_url)
    try:
        with ApiClient(
            args.base_url,
            token=token,
            timeout=args.timeout,
            transport=transport,
        ) as client:
            return dispatch(args, client, out_stream, err_stream)
    except ValueError as exc:
        print(f"参数错误：{exc}", file=err_stream)
        return EXIT_USAGE
    except ApiError as exc:
        print(f"出错了：{exc}", file=err_stream)
        return EXIT_API_ERROR
    except ConnectionFailedError as exc:
        print(f"连接失败：{exc}（服务地址：{args.base_url}）", file=err_stream)
        return EXIT_CONNECTION


def run() -> None:
    """``pyproject.toml`` 可执行脚本入口。"""
    raise SystemExit(main())


if __name__ == "__main__":
    run()

"""仅发布构建后的入口、图标和带指纹的资源，保留 API 错误语义。"""

import logging
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

logger = logging.getLogger(__name__)


class EntryAssets(HTMLParser):
    """收集 Vite 入口直接引用的脚本和样式，不依赖文件指纹或属性顺序。"""

    def __init__(self) -> None:
        super().__init__()
        self.scripts: list[str] = []
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """只检查需要通过本服务静态目录加载的构建文件。"""
        fields = dict(attrs)
        if tag == "script" and "src" in fields:
            self.scripts.append(fields["src"] or "")
        elif tag == "link" and fields.get("rel") in {"stylesheet", "modulepreload"}:
            self.links.append(fields.get("href") or "")


def _check_entry(index: Path, assets: Path) -> None:
    """在打开数据库之前拦截残缺构建，避免健康检查正常但浏览器白屏。"""
    entry = EntryAssets()
    entry.feed(index.read_text(encoding="utf-8"))
    entry.close()
    if not entry.scripts:
        raise RuntimeError("前端首页缺少入口脚本，请重新构建")

    root = assets.resolve()
    for reference in entry.scripts + entry.links:
        url = urlsplit(reference)
        path = unquote(url.path)
        if url.scheme or url.netloc or not path.startswith("/assets/"):
            raise RuntimeError("前端构建资源必须由 /assets/ 提供")
        file = (root / path.removeprefix("/assets/")).resolve()
        if not file.is_relative_to(root) or not file.is_file() or not file.stat().st_size:
            raise RuntimeError(f"前端资源缺失或无效，请检查构建文件 {file.name}")


def mount_web(app: FastAPI, dist: Path) -> None:
    """显式配置生产目录时，缺少构建产物应在启动时失败。"""
    index = dist / "index.html"
    logo = dist / "my-agent-fox.png"
    assets = dist / "assets"
    if not index.is_file() or not logo.is_file() or not assets.is_dir():
        raise RuntimeError("前端构建不完整，请检查 MY_AGENT_WEB_DIST")
    _check_entry(index, assets)

    @app.get("/", include_in_schema=False)
    async def home() -> FileResponse:
        # 升级或回退后，浏览器必须重新获取指向当前版本资源的入口。
        return FileResponse(index, headers={"Cache-Control": "no-cache"})

    @app.get("/my-agent-fox.png", include_in_schema=False)
    async def favicon() -> FileResponse:
        return FileResponse(logo)

    app.mount("/assets", StaticFiles(directory=assets), name="assets")
    logger.info("前端静态资源已挂载")

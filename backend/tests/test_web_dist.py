"""生产静态页面和 API 共享端口，开发环境继续使用 Vite。"""

import httpx
import pytest

from app.main import create_app
from tests.conftest import AUTH_HEADERS, make_settings


async def test_web_dist_and_api_share_origin(tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(
        '<title>My Agent</title><script type="module" src="/assets/app.js?v=1"></script>'
        '<link rel="stylesheet" href="/assets/app.css">'
    )
    (dist / "assets" / "app.js").write_text("console.log('ok')")
    (dist / "assets" / "app.css").write_text("html { color: black }")
    (dist / "my-agent-fox.png").write_bytes(b"image")
    (tmp_path / "secret").write_text("PRIVATE")
    app = create_app(settings=make_settings(web_dist=dist))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        page = await client.get("/")
        assert page.status_code == 200
        assert "My Agent" in page.text and "text/html" in page.headers["content-type"]
        assert page.headers["cache-control"] == "no-cache"
        assert (await client.get("/assets/app.js")).status_code == 200
        assert (await client.get("/assets/app.css")).status_code == 200
        assert (await client.get("/my-agent-fox.png")).content == b"image"
        assert (await client.get("/health")).json()["status"] == "ok"
        assert (await client.get("/api/conversations")).status_code == 401
        assert (await client.get("/api/conversations", headers=AUTH_HEADERS)).status_code == 200
        for path in ["/api/unknown", "/assets/missing.js", "/assets/%2E%2E/%2E%2E/secret", "/.env"]:
            response = await client.get(path)
            assert response.status_code == 404
            assert "PRIVATE" not in response.text


def test_missing_dist_fails_startup(tmp_path):
    with pytest.raises(RuntimeError, match="前端"):
        create_app(settings=make_settings(web_dist=tmp_path / "missing"))


async def test_development_has_no_static_root(client):
    assert (await client.get("/")).status_code == 404


@pytest.mark.parametrize(
    "html",
    [
        '<script type="module" src="/assets/missing.js"></script>',
        '<script type="module" src="/assets/app.js"></script>'
        '<link rel="stylesheet" href="/assets/missing.css">',
        "<title>My Agent</title>",
        '<script type="module" src="/assets/empty.js"></script>',
        '<script type="module" src="/assets/../my-agent-fox.png"></script>',
    ],
    ids=["missing-script", "missing-css", "no-script", "empty-script", "outside-assets"],
)
def test_missing_entry_asset_stops_before_database(tmp_path, html):
    """旧版在首页引用的资源不完整时仍会启动并返回健康。"""
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "assets" / "app.js").write_text("console.log('ok')")
    (dist / "assets" / "empty.js").touch()
    (dist / "index.html").write_text(html)
    (dist / "my-agent-fox.png").write_bytes(b"image")
    path = tmp_path / "unused.db"
    with pytest.raises(RuntimeError, match="前端"):
        create_app(settings=make_settings(web_dist=dist, db_path=path))
    assert not path.exists()

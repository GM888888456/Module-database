from fastapi import HTTPException
from importlib.resources import files

import re

import pytest

from amo_data.webui import control_panel, panel_asset


def test_panel_assets_are_packaged():
    panel_dir = files("amo_data").joinpath("static", "panel")
    expected = [
        "index.html",
        "panel.css",
        "panel-api.js",
        "panel-bank.css",
        "panel-company.css",
        "panel-01.js",
        "panel-02.js",
        "panel-03.js",
        "panel-04.js",
        "panel-05.js",
        "panel-06.js",
    ]
    for name in expected:
        asset = panel_dir.joinpath(name)
        assert asset.is_file(), f"missing packaged panel asset: {name}"
        assert asset.read_text(encoding="utf-8").strip()


def test_panel_template_loads_external_assets_in_order():
    panel_dir = files("amo_data").joinpath("static", "panel")
    html = panel_dir.joinpath("index.html").read_text(encoding="utf-8")
    assert html.startswith("<!doctype html>")
    assert 'href="/panel/assets/panel.css"' in html
    assert 'src="/panel/assets/panel-api.js"' in html
    assert html.index("panel-api.js") < html.index("panel-01.js")
    for index in range(1, 7):
        assert f'src="/panel/assets/panel-{index:02d}.js"' in html
    assert '<script>const CONFIG = __CONFIG__;</script>' in html
    assert "const CONFIG = __CONFIG__;" not in panel_dir.joinpath(
        "panel-01.js"
    ).read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_panel_route_injects_config_and_keeps_asset_urls():
    html = await control_panel()
    assert html.startswith("<!doctype html>")
    assert "__CONFIG__" not in html
    assert "const CONFIG = {" in html
    assert 'src="/panel/assets/panel-01.js"' in html


@pytest.mark.asyncio
async def test_panel_asset_route_serves_allowlisted_files():
    css = await panel_asset("panel.css")
    js = await panel_asset("panel-01.js")
    api = await panel_asset("panel-api.js")
    bank = await panel_asset("panel-bank.css")
    company = await panel_asset("panel-company.css")
    assert css.media_type == "text/css"
    assert js.media_type == "application/javascript"
    assert api.media_type == "application/javascript"
    assert b"window.AmoApi" in api.body
    assert b".bk-bar" in bank.body
    assert b".cmy-bar" in company.body
    assert b":root" in css.body
    assert b"function esc" in js.body


@pytest.mark.asyncio
async def test_panel_asset_route_rejects_unknown_names():
    with pytest.raises(HTTPException) as exc:
        await panel_asset("../webui.py")
    assert exc.value.status_code == 404


def test_shared_api_client_has_timeout_auth_and_same_origin_policy():
    panel_dir = files("amo_data").joinpath("static", "panel")
    client = panel_dir.joinpath("panel-api.js").read_text(encoding="utf-8")
    assert "DEFAULT_TIMEOUT_MS = 30000" in client
    assert "credentials: 'same-origin'" in client
    assert "cache: options.cache || 'no-store'" in client
    assert "Authorization = 'Bearer ' + token" in client
    assert "controller.abort()" in client


def test_feature_modules_use_shared_api_client():
    panel_dir = files("amo_data").joinpath("static", "panel")
    for name in ("panel-01.js", "panel-02.js", "panel-03.js", "panel-04.js", "panel-05.js", "panel-06.js"):
        source = panel_dir.joinpath(name).read_text(encoding="utf-8")
        assert "fetch(" not in source.replace(".fetch(", ""), name
    for name in ("panel-02.js", "panel-03.js", "panel-04.js", "panel-05.js"):
        source = panel_dir.joinpath(name).read_text(encoding="utf-8")
        assert "window.AmoApi." in source, name
    shell = panel_dir.joinpath("panel-01.js").read_text(encoding="utf-8")
    assert "window.AmoApi.send(" in shell


def test_hospital_view_ignores_stale_async_responses():
    panel_dir = files("amo_data").joinpath("static", "panel")
    source = panel_dir.joinpath("panel-02.js").read_text(encoding="utf-8")
    assert "let renderSeq = 0;" in source
    assert "const seq = ++renderSeq;" in source
    assert "if (seq !== renderSeq) return;" in source
    assert "seq === renderSeq && view === vKey" in source


def test_mobile_panel_styles_prevent_ios_input_zoom_and_toolbar_overflow():
    panel_dir = files("amo_data").joinpath("static", "panel")
    css = panel_dir.joinpath("panel.css").read_text(encoding="utf-8")
    assert "@media (max-width: 560px)" in css
    assert "font-size: 16px !important" in css
    assert "min-height: 42px" in css
    assert ".toolbar label" in css


def test_domain_stylesheets_are_extracted_and_lazy_loaded():
    panel_dir = files("amo_data").joinpath("static", "panel")
    bank = panel_dir.joinpath("panel-bank.css").read_text(encoding="utf-8")
    company = panel_dir.joinpath("panel-company.css").read_text(encoding="utf-8")
    assert ".bk-bar" in bank and ".bk-form" in bank
    assert ".cmy-bar" in company and ".cmy-form" in company
    bank_js = panel_dir.joinpath("panel-03.js").read_text(encoding="utf-8")
    company_js = panel_dir.joinpath("panel-04.js").read_text(encoding="utf-8")
    assert "/panel/assets/panel-bank.css" in bank_js
    assert "/panel/assets/panel-company.css" in company_js
    assert "s.textContent=[" not in bank_js
    assert "s.textContent = [" not in company_js

from importlib.resources import files


def test_panel_assets_are_packaged():
    panel_dir = files("amo_data").joinpath("static", "panel")
    expected = [
        "index.html",
        "panel.css",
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
    assert 'href="/panel/assets/panel.css"' in html
    for index in range(1, 7):
        assert f'src="/panel/assets/panel-{index:02d}.js"' in html
    assert html.startswith("<!doctype html>")
    assert "<script>const CONFIG = __CONFIG__;</script>" in html
    assert "const CONFIG = __CONFIG__;" not in panel_dir.joinpath("panel-01.js").read_text(encoding="utf-8")

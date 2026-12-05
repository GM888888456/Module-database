# -*- coding: utf-8 -*-
"""迁移发现必须可靠（2026-12-05 生产部署实测缺陷）。

镜像里 `pip install .` 后 `amo_data` 位于 site-packages，
`Path(__file__).parents[2]/migrations` 指向 `<sys.prefix>/migrations`（不存在），
`python -m amo_data.migrate` 会静默应用 0 个迁移并退出 0。
"""
import importlib

import pytest


@pytest.fixture(autouse=True)
def _restore_module_state(monkeypatch):
    """每个用例结束后恢复模块级 MIGRATIONS_DIR，避免污染其他测试。"""
    yield
    monkeypatch.delenv("AMO_DATA_MIGRATIONS_DIR", raising=False)
    import amo_data.migrate as module

    importlib.reload(module)


def _reload_migrate(monkeypatch, env_dir=None):
    if env_dir is None:
        monkeypatch.delenv("AMO_DATA_MIGRATIONS_DIR", raising=False)
    else:
        monkeypatch.setenv("AMO_DATA_MIGRATIONS_DIR", str(env_dir))
    import amo_data.migrate as module

    return importlib.reload(module)


def test_resolves_env_override(monkeypatch, tmp_path):
    d = tmp_path / "migs"
    d.mkdir()
    (d / "001_initial.sql").write_text("SELECT 1;", encoding="utf-8")
    module = _reload_migrate(monkeypatch, d)
    assert module.MIGRATIONS_DIR == d


def test_repo_source_layout_is_found(monkeypatch):
    """源码树里仍应解析到 <repo>/migrations。"""
    module = _reload_migrate(monkeypatch)
    assert module.MIGRATIONS_DIR.name == "migrations"
    assert any(module.MIGRATIONS_DIR.glob("[0-9][0-9][0-9]_*.sql"))


def test_missing_directory_raises(tmp_path):
    import amo_data.migrate as module

    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(RuntimeError):
        module._resolve_migrations_dir([empty, tmp_path / "also-missing"])

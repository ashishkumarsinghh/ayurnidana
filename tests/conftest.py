"""Keep default tests independent of accounts and developer machine services."""
import pytest


def pytest_addoption(parser):
    parser.addoption("--run-live", action="store_true", help="Run tests that use external services and local libraries")


def pytest_collection_modifyitems(config, items):
    for item in items:
        path = str(item.fspath).replace("\\", "/")
        if "/tests/notebooklm/" in path or path.endswith("test_local_library.py") or item.name == "test_live_streamlit_server_running":
            item.add_marker(pytest.mark.live)
        if item.get_closest_marker("live") and not config.getoption("--run-live"):
            item.add_marker(pytest.mark.skip(reason="Requires --run-live and configured external services"))


@pytest.fixture(autouse=True)
def isolated_auth_db(tmp_path, monkeypatch):
    from ayurnidana.auth import user_db
    monkeypatch.setattr(user_db, "DB_PATH", str(tmp_path / "streamlit.db"))

import pytest


@pytest.fixture(autouse=True)
def empty_cache_folder(tmp_path, monkeypatch):
    """Nenhum teste le os dados que o uso do sistema deixou guardados."""
    monkeypatch.setenv("MRE_CACHE_DIR", str(tmp_path / "cache"))

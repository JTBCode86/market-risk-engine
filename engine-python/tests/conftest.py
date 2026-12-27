import socket

import pytest


@pytest.fixture(autouse=True)
def empty_cache_folder(tmp_path, monkeypatch):
    """Nenhum teste le os dados que o uso do sistema deixou guardados."""
    monkeypatch.setenv("MRE_CACHE_DIR", str(tmp_path / "cache"))


@pytest.fixture
def no_network(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("o teste tentou acessar a internet")

    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    monkeypatch.setattr(socket.socket, "connect", refuse)

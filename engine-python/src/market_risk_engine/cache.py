"""Arquivos de cache das fontes de dados: um download por vez, gravacao atomica e falhas toleradas."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path

# depois de uma falha, espera antes de tentar de novo: cada tentativa pode levar mais de um minuto
RETRY_WITH_CACHE = 300
RETRY_WITHOUT_CACHE = 30

_log = logging.getLogger(__name__)
_guard = threading.Lock()
_locks: dict[Path, threading.Lock] = {}
_failures: dict[Path, tuple[float, RuntimeError]] = {}


def update(
    path: Path,
    current: Callable[[], bool],
    usable: Callable[[], bool],
    download: Callable[[], str],
) -> None:
    """Baixa e grava `path`, a menos que `current` diga que o conteudo guardado ainda vale.

    Quem chega durante um download espera por ele, em vez de baixar de novo. Se a fonte falhar
    (`RuntimeError`), o conteudo antigo continua em uso quando `usable`; senao, o erro sobe.
    """
    if current():
        return
    with _lock(path):
        # outro pedido pode ter acabado de baixar
        if current():
            return
        has_cache = usable()
        failure = _failures.get(path)
        if failure is not None:
            wait = RETRY_WITH_CACHE if has_cache else RETRY_WITHOUT_CACHE
            if time.monotonic() - failure[0] < wait:
                if has_cache:
                    return
                raise type(failure[1])(*failure[1].args)
        try:
            text = download()
        except RuntimeError as exc:
            _failures[path] = (time.monotonic(), exc)
            if not has_cache:
                raise
            _log.warning("usando os dados guardados em %s: %s", path.name, exc)
            return
        _failures.pop(path, None)
        write_text(path, text)


def is_fresh(path: Path, max_age: float) -> bool:
    """O arquivo existe e foi gravado ha menos de `max_age` segundos."""
    try:
        return time.time() - path.stat().st_mtime < max_age
    except FileNotFoundError:
        return False


def write_text(path: Path, text: str) -> None:
    # grava em arquivo temporario: uma interrupcao nao deixa cache pela metade
    temporary = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def _lock(path: Path) -> threading.Lock:
    with _guard:
        return _locks.setdefault(path, threading.Lock())

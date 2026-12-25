"""Acesso a API Java."""

import os

import requests

API_URL = os.getenv("API_URL", "http://localhost:8080/api")


class ApiError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status
        """Codigo HTTP; vazio se a API nem respondeu."""


def api(method: str, path: str, timeout: int = 30, **kwargs):
    """Chama a API; qualquer falha vira uma mensagem que pode ir para a tela."""
    response = _request(method, path, timeout, **kwargs)
    if response.status_code == 204:
        return None
    body = _json(response)
    if response.ok and body is not None:
        return body
    raise _error(response, body)


def download(path: str) -> bytes:
    """O conteudo de um arquivo guardado pela API."""
    response = _request("GET", path, 30)
    if response.ok:
        return response.content
    raise _error(response, _json(response))


def _request(method: str, path: str, timeout: int, **kwargs) -> requests.Response:
    try:
        return requests.request(method, f"{API_URL}/{path}", timeout=timeout, **kwargs)
    except requests.Timeout as e:
        raise ApiError("A API demorou demais para responder. Tente de novo.") from e
    except requests.RequestException as e:
        raise ApiError("Não foi possível falar com a API.") from e


def _json(response: requests.Response):
    try:
        return response.json()
    except ValueError:
        return None


def _error(response: requests.Response, body) -> ApiError:
    detail = body.get("detail") if isinstance(body, dict) else None
    problems = detail if isinstance(detail, list) else [detail or f"Erro {response.status_code}"]
    return ApiError("\n\n".join(str(problem) for problem in problems), response.status_code)

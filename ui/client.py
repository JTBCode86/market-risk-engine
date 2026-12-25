"""Acesso a API Java."""

import os

import requests

API_URL = os.getenv("API_URL", "http://localhost:8080/api")


class ApiError(Exception):
    pass


def api(method: str, path: str, timeout: int = 30, **kwargs):
    """Chama a API; qualquer falha vira uma mensagem que pode ir para a tela."""
    try:
        response = requests.request(method, f"{API_URL}/{path}", timeout=timeout, **kwargs)
    except requests.Timeout as e:
        raise ApiError("A API demorou demais para responder. Tente de novo.") from e
    except requests.RequestException as e:
        raise ApiError("Não foi possível falar com a API.") from e
    try:
        body = response.json()
    except ValueError:
        body = None
    if response.ok and body is not None:
        return body
    detail = body.get("detail") if isinstance(body, dict) else None
    problems = detail if isinstance(detail, list) else [detail or f"Erro {response.status_code}"]
    raise ApiError("\n\n".join(str(problem) for problem in problems))

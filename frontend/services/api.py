import json
import os
from urllib import error, parse, request


API_BASE_URL = os.getenv("HEALTHOS_API_URL", "http://127.0.0.1:8000")


def get_json(url: str, timeout: int = 20) -> dict | list:
    req = request.Request(url, method="GET")
    with request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def post_json(url: str, *, data: dict | None = None, timeout: int = 20) -> dict | list:
    payload = json.dumps(data or {}).encode("utf-8")
    req = request.Request(url, method="POST", data=payload, headers={"Content-Type": "application/json"})
    with request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def build_url(path: str) -> str:
    return f"{API_BASE_URL}{path}"

from dataclasses import dataclass
import json


@dataclass(frozen=True)
class Reply:
    content: bytes
    mime: str
    status: int = 200
    filename: str | None = None
    headers: dict | None = None


def json_reply(result, status=200):
    return Reply(json.dumps(result, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8', status)


def download(content, filename, mime='application/octet-stream', headers=None):
    return Reply(content, mime, filename=filename, headers=headers)

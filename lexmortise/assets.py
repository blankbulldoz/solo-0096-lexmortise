from pathlib import Path

from .reply import Reply

ROOT = Path(__file__).resolve().parents[1] / 'web'
ASSETS = {
    '/': ('index.html', 'text/html; charset=utf-8'),
    '/style.css': ('style.css', 'text/css; charset=utf-8'),
    '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
}


def static_reply(path):
    if path in ASSETS:
        name, mime = ASSETS[path]
        return Reply((ROOT / name).read_bytes(), mime)
    return None

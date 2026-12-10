import hashlib
import hmac
import json
from zlib import crc32

from .faults import Rejected
from .layout import SEAL_SIZE


def open_seal(wire):
    if len(wire) < SEAL_SIZE:
        raise Rejected('short_input', len(wire))
    payload = memoryview(wire)[:-SEAL_SIZE]
    if not hmac.compare_digest(hashlib.sha256(payload).digest(), wire[-SEAL_SIZE:]):
        raise Rejected('seal_mismatch', len(payload))
    return payload


def seal(payload):
    return payload + hashlib.sha256(payload).digest()


def fingerprint(languages, entries):
    data = [languages, [(row.key, row.texts, row.target) for row in entries]]
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def block_crc(data):
    return crc32(data)


def sha256_hex(data):
    return hashlib.sha256(data).hexdigest()

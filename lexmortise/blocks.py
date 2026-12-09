from .compression import pack_block, unpack_block
from .faults import Rejected
from .integrity import block_crc
from .layout import BLOCK, RAW, ZLIB
from .limits import MAX_BLOCK
from .model import Block
from .rows import read_rows, write_rows


def read_block(cursor, version, languages, remaining_rows, remaining_bytes, cache=None):
    offset = cursor.at
    codec, count, expanded, stored, crc = cursor.unpack(BLOCK)
    if codec not in ((RAW,) if version == 1 else (RAW, ZLIB)):
        raise cursor.problem('block_codec', offset)
    if not 1 <= count <= remaining_rows or not 1 <= expanded <= min(MAX_BLOCK, remaining_bytes):
        raise cursor.problem('block_capacity', offset)
    if not 1 <= stored <= MAX_BLOCK + 1024:
        raise cursor.problem('stored_capacity', offset)
    payload = cursor.take(stored)
    if cache is not None:
        return cache.materialize(offset, codec, count, expanded, crc, payload, languages)
    try:
        decoded = unpack_block(codec, payload, expanded)
    except Rejected as error:
        raise cursor.problem(error.code, offset) from None
    if block_crc(decoded) != crc:
        raise cursor.problem('block_crc', offset)
    entries = read_rows(decoded, count, languages, offset)
    return entries, Block(offset, codec, stored, expanded, count, entries[0].key, entries[-1].key)


def write_block(entries, languages, mode):
    expanded = write_rows(entries, languages)
    return pack_expanded(expanded, len(entries), mode)


def pack_expanded(expanded, count, mode):
    if len(expanded) > MAX_BLOCK:
        raise Rejected('block_capacity')
    codec, payload = pack_block(expanded, mode)
    return BLOCK.pack(codec, count, len(expanded), len(payload), block_crc(expanded)) + payload, len(expanded)

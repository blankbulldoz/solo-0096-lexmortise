from . import grammar
from .layout import HEADER, MAGIC
from .limits import MAX_BLOCKS, MAX_LANGS, MAX_ROWS


def read_header(cursor):
    magic, version, count, rows, blocks = cursor.unpack(HEADER)
    if magic != MAGIC:
        raise cursor.problem('magic', 0)
    if version not in (1, 2):
        raise cursor.problem('version', 4)
    if not 1 <= count <= MAX_LANGS or not 1 <= blocks <= min(rows, MAX_BLOCKS) or rows > MAX_ROWS:
        raise cursor.problem('header_counts', 5)
    languages = tuple(cursor.string(cursor.number(), grammar.language, 'ascii') for _ in range(count))
    if len(set(languages)) != count:
        raise cursor.problem('language_duplicate', HEADER.size)
    return version, languages, rows, blocks


def write_header(version, languages, rows, blocks):
    directory = b''.join(bytes([len(name)]) + name.encode('ascii') for name in languages)
    return HEADER.pack(MAGIC, version, len(languages), rows, blocks) + directory

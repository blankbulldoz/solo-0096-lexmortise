from hashlib import sha256

from .blocks import read_block
from .cursor import Cursor
from .faults import Rejected
from .graph import terminals
from .header import read_header
from .integrity import fingerprint, open_seal
from .limits import MAX_FILE, MAX_UNPACKED
from .model import Bundle


def decode(wire, cache=None):
    if len(wire) > MAX_FILE:
        raise Rejected('input_capacity')
    cursor = Cursor(open_seal(wire))
    version, languages, row_count, block_count = read_header(cursor)
    entries, blocks = [], []
    remaining = MAX_UNPACKED
    for _ in range(block_count):
        rows, block = read_block(cursor, version, languages, row_count - len(entries), remaining, cache)
        if entries and entries[-1].key >= rows[0].key:
            raise cursor.problem('block_key_order', block.offset)
        entries.extend(rows)
        blocks.append(block)
        remaining -= block.expanded
    cursor.done('file_extra')
    if len(entries) != row_count:
        raise cursor.problem('row_total')
    terminals(entries)
    return Bundle(version, languages, tuple(entries), tuple(blocks), sha256(wire).hexdigest(),
                  fingerprint(languages, entries), len(wire))

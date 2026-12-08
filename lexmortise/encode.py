from .blocks import write_block
from .faults import Rejected
from .header import write_header
from .integrity import seal
from .layout import SEAL_SIZE
from .limits import MAX_BLOCKS, MAX_FILE, MAX_UNPACKED


def encode(languages, entries, version=2, width=16, mode='auto'):
    if type(version) is not int or version not in (1, 2) or type(width) is not int or not 1 <= width <= 256:
        raise Rejected('packing_options')
    if mode not in ('raw', 'zlib', 'auto') or version == 1 and mode == 'zlib':
        raise Rejected('packing_options')
    mode = 'raw' if version == 1 else mode
    block_count = (len(entries) + width - 1) // width
    if not 1 <= block_count <= MAX_BLOCKS:
        raise Rejected('block_count')
    wire = bytearray(write_header(version, languages, len(entries), block_count))
    total = 0
    for start in range(0, len(entries), width):
        encoded, expanded = write_block(entries[start:start + width], languages, mode)
        total += expanded
        if total > MAX_UNPACKED or len(wire) + len(encoded) + SEAL_SIZE > MAX_FILE:
            raise Rejected('output_capacity')
        wire.extend(encoded)
    return seal(bytes(wire))

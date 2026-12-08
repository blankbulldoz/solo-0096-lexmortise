from . import grammar
from .faults import Rejected


def read_key(cursor, previous):
    start = cursor.at
    common, length = cursor.number(), cursor.number()
    if common > len(previous) or length == 0 or common + length > 96:
        raise cursor.problem('prefix_span', start)
    suffix = cursor.take(length)
    encoded = previous[:common] + suffix
    try:
        value = grammar.key(encoded.decode('ascii'))
    except (UnicodeDecodeError, Rejected):
        raise cursor.problem('key_syntax', start) from None
    if encoded <= previous or (common < len(previous) and previous[common:common + 1] == suffix[:1]):
        raise cursor.problem('key_order_or_prefix', start)
    return value, encoded


def write_key(previous, encoded):
    common = 0
    while common < len(previous) and common < len(encoded) and previous[common] == encoded[common]:
        common += 1
    suffix = encoded[common:]
    return bytes([common, len(suffix)]) + suffix

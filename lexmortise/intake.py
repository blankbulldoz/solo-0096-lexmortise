import base64
import binascii
import json

from .decode import decode
from .examples import CATALOG, sample
from .faults import Rejected
from .limits import MAX_FILE


def reject_duplicate(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise Rejected('json_duplicate')
    return result


def read_document(raw):
    try:
        document = json.loads(raw.decode('utf-8'), object_pairs_hook=reject_duplicate)
    except (ValueError, RecursionError, UnicodeError) as error:
        if isinstance(error, Rejected):
            raise
        raise Rejected('request_json') from None
    if not isinstance(document, dict):
        raise Rejected('request_shape')
    return document


def intake(spec):
    if not isinstance(spec, dict):
        raise Rejected('input_spec')
    if set(spec) == {'sample'} and isinstance(spec['sample'], str) and spec['sample'] in CATALOG:
        return sample(spec['sample'])
    if set(spec) != {'bytes'} or not isinstance(spec['bytes'], str):
        raise Rejected('input_spec')
    value = spec['bytes']
    if len(value) > ((MAX_FILE + 2) // 3) * 4:
        raise Rejected('input_capacity')
    try:
        data = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        raise Rejected('input_base64') from None
    if len(data) > MAX_FILE:
        raise Rejected('input_capacity')
    return data


def open_bundle(spec, cache=None):
    return decode(intake(spec), cache)

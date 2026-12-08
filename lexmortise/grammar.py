import re
import unicodedata

from .faults import Rejected

KEY = re.compile(r'[a-z][a-z0-9]*(?:\.[a-z][a-z0-9]*)*', re.ASCII)
LANG = re.compile(r'[a-z][a-z0-9]*(?:-[a-z0-9]+)*', re.ASCII)


def key(value):
    if not isinstance(value, str) or len(value) > 96 or not KEY.fullmatch(value):
        raise Rejected('key_syntax')
    return value


def language(value):
    if not isinstance(value, str) or len(value) > 16 or not LANG.fullmatch(value):
        raise Rejected('language_syntax')
    return value


def text(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 1024:
        raise Rejected('text_shape')
    if any(unicodedata.category(char) in {'Cc', 'Cs'} for char in value):
        raise Rejected('text_character')
    if len(value.encode('utf-8')) > 1024:
        raise Rejected('text_size')
    return value

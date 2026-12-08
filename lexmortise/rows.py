from . import grammar
from .cursor import Cursor
from .layout import SIZE16
from .model import Entry
from .prefix import read_key, write_key


def read_rows(expanded, count, languages, block_offset):
    cursor = Cursor(expanded, block=block_offset)
    previous = b''
    entries = []
    for _ in range(count):
        name, previous = read_key(cursor, previous)
        kind = cursor.number()
        if kind == 1:
            target = cursor.string(cursor.number(), grammar.key, 'ascii')
            entries.append(Entry(name, target=target))
            continue
        if kind != 0:
            raise cursor.problem('entry_kind', cursor.at - 1)
        slots = cursor.number()
        if not 1 <= slots <= len(languages):
            raise cursor.problem('text_count', cursor.at - 1)
        last = -1
        values = []
        for _ in range(slots):
            slot = cursor.number()
            if slot <= last or slot >= len(languages) or (last == -1 and slot != 0):
                raise cursor.problem('text_slot', cursor.at - 1)
            last = slot
            length, = cursor.unpack(SIZE16)
            if not 1 <= length <= 1024:
                raise cursor.problem('text_size', cursor.at - SIZE16.size)
            values.append((languages[slot], cursor.string(length, grammar.text)))
        entries.append(Entry(name, tuple(sorted(values))))
    cursor.done('block_extra')
    return entries


def write_rows(entries, languages):
    previous = b''
    slots = {language: index for index, language in enumerate(languages)}
    result = bytearray()
    for entry in entries:
        current = entry.key.encode('ascii')
        result.extend(write_key(previous, current))
        previous = current
        if entry.target is not None:
            target = entry.target.encode('ascii')
            result.extend(bytes((1, len(target))) + target)
            continue
        values = sorted((slots[lang], text.encode('utf-8')) for lang, text in entry.texts)
        result.extend(bytes((0, len(values))))
        for slot, value in values:
            result.extend(bytes((slot,)) + SIZE16.pack(len(value)) + value)
    return bytes(result)

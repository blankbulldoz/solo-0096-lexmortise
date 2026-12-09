#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""lxm_oracle.py — 离线签收包自带的独立词包裁决器。

本模块是离线签收包（offline-signoff）的信任根之一：

* 只使用 Python 标准库；
* 不导入、不调用待签收程序 ``lexmortise`` 的任何代码；
* 依据仓库 ``PROJECT_SPEC.md`` 与 ``README.md`` 的字节布局约定，独立实现
  尾签校验、首部/语言目录、重启块、前缀键、记录槽、别名终点解析与
  源语言回退，并独立计算字节身份（整包 SHA-256）与词义身份（规范 JSON
  的 SHA-256）。

验收运行时，回执生成器把本裁决器的结果与 ``expectations/pinned.json``
中“事先固定”的期望值、以及待签收程序的实际输出三方对照。待签收程序
即使把回退误报为直接译文，也不会改变本裁决器从字节中得到的事实。

命令行（供接手同事人工抽查，可选）：

    python3 -I tools/lxm_oracle.py inspect  fixtures/approved/legacy.lxm
    python3 -I tools/lxm_oracle.py lookup   fixtures/approved/workshop.lxm \
        shortcut.lock zh
"""
from __future__ import annotations

import hashlib
import hmac
import json
import re
import struct
import sys
import zlib
from dataclasses import dataclass
from pathlib import Path
from zlib import crc32

# --- 与 PROJECT_SPEC / README 一致的线格式常量（独立抄录，不共享代码） -------
MAGIC = b"LXM!"
HEADER = struct.Struct(">4sBBHH")   # magic, version, lang_count, row_count, block_count
BLOCK_HDR = struct.Struct(">BHIII")  # codec, count, expanded, stored, crc32
U16 = struct.Struct(">H")
SEAL_SIZE = 32
RAW = 0
ZLIB = 1

MAX_LANGS = 12
MAX_ROWS = 4096
MAX_BLOCKS = 512
MAX_BLOCK = 256 * 1024
MAX_UNPACKED = 8 * 1024 * 1024
MAX_FILE = 4 * 1024 * 1024

KEY_RE = re.compile(r"[a-z][a-z0-9]*(?:\.[a-z][a-z0-9]*)*\Z", re.ASCII)
LANG_RE = re.compile(r"[a-z][a-z0-9]*(?:-[a-z0-9]+)*\Z", re.ASCII)


class OracleReject(ValueError):
    """独立裁决器发现的格式/语义拒绝；坐标口径与待签收程序的 Rejected 对齐。"""

    def __init__(self, code, offset=None, block=None, scope="wire"):
        super().__init__(code)
        self.code = code
        self.offset = offset
        self.block = block
        self.scope = scope

    def public(self):
        result = {"code": self.code}
        if self.offset is not None:
            result.update(offset=self.offset, scope=self.scope)
        if self.block is not None:
            result["block"] = self.block
        return result


@dataclass(frozen=True)
class OEntry:
    key: str
    texts: tuple = ()          # ((language, text), ...) 按语言槽索引升序
    target: str | None = None  # 别名终点键（仅别名记录）


@dataclass(frozen=True)
class OBlock:
    offset: int
    codec: int
    stored: int
    expanded: int
    count: int
    first: str
    last: str


@dataclass(frozen=True)
class OBundle:
    version: int
    languages: tuple
    entries: tuple
    blocks: tuple
    wire_sha256: str
    semantic_id: str
    size: int


class Reader:
    """大端只读游标；展开块使用 block=线内块偏移 以复现错误坐标口径。"""

    def __init__(self, data, block=None):
        self.data = data
        self.at = 0
        self.block = block

    def problem(self, code, at=None):
        pos = self.at if at is None else at
        return OracleReject(code, pos, self.block,
                            "expanded" if self.block is not None else "wire")

    def take(self, size):
        end = self.at + size
        if end > len(self.data):
            raise self.problem("short_input")
        chunk = self.data[self.at:end]
        self.at = end
        return chunk

    def u8(self):
        return self.take(1)[0]

    def unpack(self, layout):
        return layout.unpack(self.take(layout.size))

    def exact_done(self, code):
        if self.at != len(self.data):
            raise self.problem(code)


def _validate_key(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 96 or not KEY_RE.fullmatch(value):
        raise OracleReject("key_syntax")
    return value


def _validate_language(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 16 or not LANG_RE.fullmatch(value):
        raise OracleReject("language_syntax")
    return value


def _validate_text(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 1024:
        raise OracleReject("text_shape")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F or 0x80 <= ord(ch) <= 0x9F for ch in value):
        raise OracleReject("text_character")
    if len(value.encode("utf-8")) > 1024:
        raise OracleReject("text_size")
    return value


def fingerprint(languages, entries):
    """独立计算词义身份：语言契约 + 每条键的直接文本/别名边的规范哈希。"""
    document = [list(languages),
                [(row.key, [list(pair) for pair in row.texts], row.target)
                 for row in entries]]
    canonical = json.dumps(document, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def resolve_terminals(entries):
    """沿别名边求最终直接词条；终点缺失或成环按规范拒绝。"""
    rows = {row.key: row for row in entries}
    resolved = {}
    for start in rows:
        cursor_key = start
        path = {}
        while cursor_key not in resolved:
            if cursor_key in path:
                raise OracleReject("alias_cycle")
            row = rows.get(cursor_key)
            if row is None:
                raise OracleReject("alias_missing")
            if row.target is None:
                resolved[cursor_key] = row
                break
            path[cursor_key] = None
            cursor_key = row.target
        endpoint = resolved[cursor_key]
        for name in path:
            resolved[name] = endpoint
    return resolved


def parse_rows(expanded, count, languages, block_offset):
    reader = Reader(expanded, block=block_offset)
    previous = b""
    entries = []
    for _ in range(count):
        start = reader.at
        common = reader.u8()
        suffix_len = reader.u8()
        # 块首 common 必须为 0；任何情况下公共前缀不得越过前键或越出 96 字节。
        if common > len(previous) or suffix_len == 0 or common + suffix_len > 96:
            raise reader.problem("prefix_span", start)
        suffix = reader.take(suffix_len)
        encoded = previous[:common] + suffix
        try:
            name = encoded.decode("ascii")
        except UnicodeDecodeError:
            raise reader.problem("key_syntax", start) from None
        if not KEY_RE.fullmatch(name):
            raise reader.problem("key_syntax", start)
        if encoded <= previous or (
                common < len(previous) and previous[common:common + 1] == suffix[:1]):
            raise reader.problem("key_order_or_prefix", start)
        previous = encoded

        kind = reader.u8()
        if kind == 1:
            target_len = reader.u8()
            target_raw = reader.take(target_len)
            try:
                target = target_raw.decode("ascii")
                _validate_key(target)
            except (UnicodeDecodeError, OracleReject):
                raise reader.problem("key_syntax", start) from None
            entries.append(OEntry(key=name, target=target))
            continue

        if kind != 0:
            raise reader.problem("entry_kind", reader.at - 1)

        slot_count = reader.u8()
        if not 1 <= slot_count <= len(languages):
            raise reader.problem("text_count", reader.at - 1)
        last_slot = -1
        values = []
        for _ in range(slot_count):
            slot = reader.u8()
            if slot <= last_slot or slot >= len(languages) or (last_slot == -1 and slot != 0):
                raise reader.problem("text_slot", reader.at - 1)
            last_slot = slot
            (text_bytes_len,) = reader.unpack(U16)
            if not 1 <= text_bytes_len <= 1024:
                raise reader.problem("text_size", reader.at - U16.size)
            raw_text = reader.take(text_bytes_len)
            try:
                text = raw_text.decode("utf-8")
                _validate_text(text)
            except UnicodeDecodeError as error:
                raise reader.problem("invalid_encoding",
                                     reader.at - text_bytes_len + error.start) from None
            except OracleReject:
                raise reader.problem("text_character", reader.at - text_bytes_len) from None
            values.append((languages[slot], text))
        entries.append(OEntry(key=name, texts=tuple(sorted(values))))
    reader.exact_done("block_extra")
    return tuple(entries)


def _unpack_block(codec, stored, expected):
    if codec == RAW:
        if len(stored) != expected:
            raise OracleReject("expanded_length")
        return stored
    if codec == ZLIB:
        try:
            decompressor = zlib.decompressobj()
            expanded = decompressor.decompress(stored, expected + 1)
        except zlib.error:
            raise OracleReject("compressed_stream") from None
        if len(expanded) != expected or decompressor.unconsumed_tail:
            raise OracleReject("expanded_length")
        if not decompressor.eof or decompressor.unused_data:
            raise OracleReject("compressed_boundary")
        return expanded
    raise OracleReject("block_codec")


def parse_wire(wire):
    """独立解析整包字节；成功返回 OBundle，失败抛 OracleReject。"""
    if not isinstance(wire, (bytes, bytearray)):
        raise OracleReject("input_shape")
    wire = bytes(wire)
    if len(wire) > MAX_FILE:
        raise OracleReject("input_capacity")
    if len(wire) < SEAL_SIZE:
        raise OracleReject("short_input", len(wire))

    payload = wire[:-SEAL_SIZE]
    seal = wire[-SEAL_SIZE:]
    if not hmac.compare_digest(hashlib.sha256(payload).digest(), seal):
        # 坐标口径与 lexmortise.integrity.open_seal 一致：偏移为载荷长度。
        raise OracleReject("seal_mismatch", len(payload))

    reader = Reader(payload)
    magic, version, lang_count, row_count, block_count = reader.unpack(HEADER)
    if magic != MAGIC:
        raise reader.problem("magic", 0)
    if version not in (1, 2):
        raise reader.problem("version", 4)
    if not (1 <= lang_count <= MAX_LANGS
            and 1 <= block_count <= min(row_count, MAX_BLOCKS)
            and 1 <= row_count <= MAX_ROWS):
        raise reader.problem("header_counts", 5)

    languages = []
    for _ in range(lang_count):
        label_len = reader.u8()
        label = reader.take(label_len).decode("ascii")
        _validate_language(label)
        languages.append(label)
    if len(set(languages)) != lang_count:
        raise reader.problem("language_duplicate", HEADER.size)
    languages = tuple(languages)

    entries = []
    blocks = []
    remaining_unpacked = MAX_UNPACKED
    for _ in range(block_count):
        block_offset = reader.at
        codec, count, expanded_len, stored_len, expected_crc = reader.unpack(BLOCK_HDR)
        allowed_codecs = (RAW,) if version == 1 else (RAW, ZLIB)
        if codec not in allowed_codecs:
            raise reader.problem("block_codec", block_offset)
        remaining_rows = row_count - len(entries)
        if not (1 <= count <= remaining_rows
                and 1 <= expanded_len <= min(MAX_BLOCK, remaining_unpacked)):
            raise reader.problem("block_capacity", block_offset)
        if not 1 <= stored_len <= MAX_BLOCK + 1024:
            raise reader.problem("stored_capacity", block_offset)
        stored = reader.take(stored_len)
        try:
            expanded = _unpack_block(codec, stored, expanded_len)
        except OracleReject as error:
            raise reader.problem(error.code, block_offset) from None
        if crc32(expanded) & 0xFFFFFFFF != expected_crc:
            raise reader.problem("block_crc", block_offset)
        rows = parse_rows(expanded, count, languages, block_offset)
        if entries and entries[-1].key >= rows[0].key:
            raise reader.problem("block_key_order", block_offset)
        entries.extend(rows)
        blocks.append(OBlock(block_offset, codec, stored_len, expanded_len, count,
                             rows[0].key, rows[-1].key))
        remaining_unpacked -= expanded_len

    reader.exact_done("file_extra")
    if len(entries) != row_count:
        raise OracleReject("row_total")
    entries = tuple(entries)
    resolve_terminals(entries)  # 别名图闭合检查
    return OBundle(version, languages, entries, tuple(blocks),
                   hashlib.sha256(wire).hexdigest(),
                   fingerprint(languages, entries), len(wire))


def parse_file(path):
    return parse_wire(Path(path).read_bytes())


def lookup(bundle, key, language):
    """独立实现查词：先解析别名终点，再按语言列选择，缺译回退源语言。"""
    if language not in bundle.languages:
        raise OracleReject("requested_language")
    endpoints = resolve_terminals(bundle.entries)
    endpoint = endpoints.get(key)
    if endpoint is None:
        return None
    texts = dict(endpoint.texts)
    source = bundle.languages[0]
    selected = language if language in texts else source
    return {
        "key": key,
        "terminal": endpoint.key,
        "language": selected,
        "text": texts[selected],
        "fallback": selected != language,
    }


def semantic_diff(base, other):
    """按键报告两个完整词包的词义结构差异（独立于候选 compare）。"""
    before = {row.key: row for row in base.entries}
    after = {row.key: row for row in other.entries}
    changes = []
    totals = {"added": 0, "removed": 0, "changed": 0, "identical": 0}
    for key in sorted(set(before) | set(after)):
        if key not in before:
            totals["added"] += 1
            changes.append({"key": key, "kind": "added"})
        elif key not in after:
            totals["removed"] += 1
            changes.append({"key": key, "kind": "removed"})
        elif before[key] != after[key]:
            totals["changed"] += 1
            detail = {}
            bt = dict(before[key].texts)
            at = dict(after[key].texts)
            for lang in sorted(set(bt) | set(at)):
                if bt.get(lang) != at.get(lang):
                    detail[lang] = {"baseline": bt.get(lang), "member": at.get(lang)}
            changes.append({"key": key, "kind": "changed", "text_changes": detail,
                            "target_before": before[key].target,
                            "target_after": after[key].target})
        else:
            totals["identical"] += 1
    return {"identical": base.semantic_id == other.semantic_id,
            "language_contract_changed": base.languages != other.languages,
            "totals": totals, "changes": changes}


def summary(bundle):
    return {
        "valid": True,
        "version": bundle.version,
        "size": bundle.size,
        "wire_sha256": bundle.wire_sha256,
        "semantic_id": bundle.semantic_id,
        "languages": list(bundle.languages),
        "rows": len(bundle.entries),
        "block_count": len(bundle.blocks),
        "blocks": [vars(block) for block in bundle.blocks],
    }


def main(argv):
    if len(argv) >= 2 and argv[1] == "inspect" and len(argv) == 3:
        try:
            print(json.dumps(summary(parse_file(argv[2])), ensure_ascii=False, indent=2))
            return 0
        except OracleReject as error:
            print(json.dumps({"valid": False, "error": error.public()},
                             ensure_ascii=False, indent=2))
            return 2
    if len(argv) == 5 and argv[1] == "lookup":
        try:
            bundle = parse_file(argv[2])
            hit = lookup(bundle, argv[3], argv[4])
            print(json.dumps({"hit": hit}, ensure_ascii=False, indent=2))
            return 0
        except OracleReject as error:
            print(json.dumps({"hit": None, "error": error.public()},
                             ensure_ascii=False, indent=2))
            return 2
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))

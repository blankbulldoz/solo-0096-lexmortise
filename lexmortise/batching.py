"""请求级的块复用台账。

一次批收里，供应商常用同一长词表的近似词包，许多重启块的线上字节完全
相同。块的解压与 CRC 核验只取决于块头和载荷自身；行解析还取决于该件的
语言目录。缓存因此分两层：

* 展开层以完整块字节（块头加载荷）为键，命中即跳过解压与 CRC；
* 解析层以「完整块字节 + 语言目录」为键，目录不同则重新逐行解析。

失败结果绝不入缓存：坏块在每个成员里都重新展开、按该件自己的字节位置
拒绝，逐件结论互不借用。台账只在单个请求周期内有效。
"""

from .compression import unpack_block
from .faults import Rejected
from .integrity import block_crc
from .model import Block
from .rows import read_rows


class BlockCache:
    def __init__(self):
        self._expanded = {}
        self._parsed = {}
        self._occurrences = {}
        self.block_occurrences = 0
        self.expansions = 0
        self.reused_expansions = 0
        self.expansion_failures = 0
        self.parses = 0
        self.reused_parses = 0

    def snapshot(self):
        return {
            'block_occurrences': self.block_occurrences,
            'expansions': self.expansions,
            'reused_expansions': self.reused_expansions,
            'expansion_failures': self.expansion_failures,
            'parses': self.parses,
            'reused_parses': self.reused_parses,
            'distinct_valid_blocks': len(self._expanded),
            'shared_block_kinds': sum(1 for token, times in self._occurrences.items()
                                      if times > 1 and token in self._expanded),
        }

    def delta(self, before):
        after = self.snapshot()
        return {key: after[key] - before[key] for key in after}

    def materialize(self, offset, codec, count, expanded, crc, payload, languages):
        self.block_occurrences += 1
        token = BlockCache.token(codec, count, expanded, crc, payload)
        self._occurrences[token] = self._occurrences.get(token, 0) + 1
        cached = self._expanded.get(token)
        if cached is None:
            self.expansions += 1
            try:
                decoded = unpack_block(codec, payload, expanded)
            except Rejected:
                self.expansion_failures += 1
                raise
            if block_crc(decoded) != crc:
                self.expansion_failures += 1
                raise Rejected('block_crc', offset)
            cached = decoded
            self._expanded[token] = decoded
        else:
            decoded = cached
            self.reused_expansions += 1

        parse_key = (token, languages)
        rows = self._parsed.get(parse_key)
        if rows is None:
            self.parses += 1
            entries = read_rows(decoded, count, languages, offset)
            self._parsed[parse_key] = entries
        else:
            entries = rows
            self.reused_parses += 1
        block = Block(offset, codec, len(payload), expanded, count,
                      entries[0].key, entries[-1].key)
        return entries, block

    @staticmethod
    def token(codec, count, expanded, crc, payload):
        header = bytes((codec,)) + count.to_bytes(2, 'big') + expanded.to_bytes(4, 'big') + crc.to_bytes(4, 'big')
        return header + payload

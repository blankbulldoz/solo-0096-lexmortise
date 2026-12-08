from dataclasses import dataclass


@dataclass(frozen=True)
class Entry:
    key: str
    texts: tuple[tuple[str, str], ...] = ()
    target: str | None = None


@dataclass(frozen=True)
class Block:
    offset: int
    codec: int
    stored: int
    expanded: int
    count: int
    first: str
    last: str


@dataclass(frozen=True)
class Bundle:
    version: int
    languages: tuple[str, ...]
    entries: tuple[Entry, ...]
    blocks: tuple[Block, ...]
    wire_id: str
    semantic_id: str
    size: int

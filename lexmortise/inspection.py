from dataclasses import asdict

from .layout import BLOCK, SEAL_SIZE


def describe(bundle):
    return dict(version=bundle.version, bytes=bundle.size, rows=len(bundle.entries),
                block_count=len(bundle.blocks), languages=bundle.languages, wire_id=bundle.wire_id,
                semantic_id=bundle.semantic_id)


def block_map(bundle):
    return dict(identity=describe(bundle), seal_offset=bundle.size - SEAL_SIZE,
                blocks=[dict(asdict(block), payload_offset=block.offset + BLOCK.size) for block in bundle.blocks])

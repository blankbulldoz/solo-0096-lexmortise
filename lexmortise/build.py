from .decode import decode
from .encode import encode
from .integrity import fingerprint
from .manifest import read_manifest


def checked_pack(languages, entries, **options):
    wire = encode(languages, entries, **options)
    if decode(wire).semantic_id != fingerprint(languages, entries):
        raise RuntimeError('identity changed during encoding')
    return wire


def compile_manifest(document, **options):
    return checked_pack(*read_manifest(document), **options)


def repack(bundle, **options):
    return checked_pack(bundle.languages, bundle.entries, **options)

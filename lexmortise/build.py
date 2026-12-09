from .decode import decode
from .encode import encode
from .integrity import fingerprint
from .manifest import read_manifest


def verified_pack(languages, entries, **options):
    wire = encode(languages, entries, **options)
    bundle = decode(wire)
    if bundle.semantic_id != fingerprint(languages, entries):
        raise RuntimeError('identity changed during encoding')
    return wire, bundle


def checked_pack(languages, entries, **options):
    return verified_pack(languages, entries, **options)[0]


def compile_manifest(document, **options):
    return checked_pack(*read_manifest(document), **options)


def repack(bundle, **options):
    return checked_pack(bundle.languages, bundle.entries, **options)

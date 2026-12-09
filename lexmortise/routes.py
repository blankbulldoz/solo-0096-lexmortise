from . import grammar
from .browse import browse
from .build import compile_manifest, repack
from .compare import compare
from .coverage import coverage
from .examples import CATALOG, cafe, sample, workshop
from .export import projection_csv
from .faults import Rejected
from .inspection import block_map, describe
from .intake import open_bundle
from .lookup import Lookup
from .receiving import receive
from .reply import download, json_reply
from .reverse import reverse


def options(data):
    return dict(version=data.get('version', 2), width=data.get('width', 16), mode=data.get('mode', 'auto'))


def compile_request(data):
    return download(compile_manifest(data.get('manifest'), **options(data)), 'compiled.lxm')


def repack_request(data):
    return download(repack(open_bundle(data.get('input')), **options(data)), 'repacked.lxm')


def compare_request(data):
    return json_reply(compare(open_bundle(data.get('left')), open_bundle(data.get('right')), data.get('limit', 50)))


def for_bundle(operation):
    def call(data):
        return json_reply(operation(open_bundle(data.get('input')), data))
    return call


def csv_request(data):
    content = projection_csv(open_bundle(data.get('input')), data.get('language'))
    return download(content, 'projection.csv', 'text/csv; charset=utf-8')


POST = {
    'compile': compile_request, 'repack': repack_request, 'compare': compare_request,
    'inspect': for_bundle(lambda bundle, _: describe(bundle)),
    'lookup': for_bundle(lambda bundle, data: {'hit': Lookup(bundle, data.get('language')).get(grammar.key(data.get('key')))}),
    'reverse': for_bundle(lambda bundle, data: reverse(bundle, data.get('language'), data.get('text'), data.get('fallback', False))),
    'browse': for_bundle(lambda bundle, data: browse(bundle, data.get('prefix', ''), data.get('limit', 30))),
    'coverage': for_bundle(lambda bundle, _: coverage(bundle)),
    'blocks': for_bundle(lambda bundle, _: block_map(bundle)),
    'csv': csv_request, 'receive': lambda data: json_reply(receive(data.get('members'))),
}


def get_api(path):
    if path == 'examples':
        return json_reply(dict(samples=CATALOG, manifest=workshop(),
                               manifests={'workshop': workshop(), 'cafe': cafe()}))
    if path.startswith('examples/'):
        name = path.removeprefix('examples/')
        if name in CATALOG:
            return download(sample(name), name + '.lxm')
    raise Rejected('route_missing')

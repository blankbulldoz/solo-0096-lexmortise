from . import grammar
from .browse import browse
from .build import compile_manifest, repack
from .compare import compare
from .coverage import coverage
from .examples import CATALOG, SUPPLEMENTS, sample, supplement, workshop
from .export import projection_csv
from .faults import Rejected
from .inspection import block_map, describe
from .intake import open_bundle
from .lookup import Lookup
from .overlay import apply_overlay
from .receiving import receive
from .reply import download, json_reply


def options(data):
    return dict(version=data.get('version', 2), width=data.get('width', 16), mode=data.get('mode', 'auto'))


def compile_request(data):
    return download(compile_manifest(data.get('manifest'), **options(data)), 'compiled.lxm')


def repack_request(data):
    return download(repack(open_bundle(data.get('input')), **options(data)), 'repacked.lxm')


def overlay_request(data):
    pack_options = {name: data[name] for name in ('version', 'width', 'mode') if name in data}
    wire, report = apply_overlay(open_bundle(data.get('input')), data.get('supplement'), **pack_options)
    deliver = data.get('deliver', True)
    if deliver is not True:
        if deliver is not False:
            raise Rejected('overlay_options')
        return json_reply(report)
    headers = {
        'X-Lexmortise-Added': ','.join(report['added']),
        'X-Lexmortise-Replaced': ','.join(report['replaced']),
        'X-Lexmortise-Wire-Id': report['wire_id'],
    }
    return download(wire, 'overlay.lxm', headers=headers)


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
    'overlay': overlay_request,
    'inspect': for_bundle(lambda bundle, _: describe(bundle)),
    'lookup': for_bundle(lambda bundle, data: {'hit': Lookup(bundle, data.get('language')).get(grammar.key(data.get('key')))}),
    'browse': for_bundle(lambda bundle, data: browse(bundle, data.get('prefix', ''), data.get('limit', 30))),
    'coverage': for_bundle(lambda bundle, _: coverage(bundle)),
    'blocks': for_bundle(lambda bundle, _: block_map(bundle)),
    'csv': csv_request, 'receive': lambda data: json_reply(receive(data.get('members'))),
}


def get_api(path):
    if path == 'examples':
        return json_reply(dict(samples=CATALOG, manifest=workshop(), supplements=SUPPLEMENTS,
                               supplement=supplement('workshop')))
    if path == 'supplements':
        return json_reply(dict(samples=SUPPLEMENTS, supplement=supplement('workshop')))
    if path.startswith('examples/'):
        name = path.removeprefix('examples/')
        if name in CATALOG:
            return download(sample(name), name + '.lxm')
    raise Rejected('route_missing')

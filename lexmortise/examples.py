from functools import lru_cache

from .blocks import pack_expanded
from .build import compile_manifest
from .header import write_header
from .integrity import seal

CATALOG = {
    'workshop': '工位词包', 'legacy': '旧版同义词包', 'revision': '改译词包',
    'prefix': '块内前缀校验样例', 'short': '截断词包', 'long': '长词表', 'long-legacy': '旧版长词表',
}

SUPPLEMENTS = {
    'workshop': '工位增量：改译门锁并新增一条直达别名',
    'long': '长词表增量：改译别名终点并新增一条别名',
}


def workshop():
    return {'languages': ['en', 'zh', 'ja'], 'entries': [
        {'key': 'door.lock', 'texts': {'en': 'Door locked', 'zh': '门已锁定'}},
        {'key': 'status.secure', 'target': 'door.lock'},
        {'key': 'shortcut.lock', 'target': 'status.secure'},
        {'key': 'power.ready', 'texts': {'en': 'Power ready', 'zh': '电源就绪', 'ja': '電源準備完了'}},
        {'key': 'power.wait', 'texts': {'en': 'Waiting for power'}},
        {'key': 'sensor.wake', 'texts': {'en': 'Wake sensor', 'zh': '唤醒传感器'}},
        {'key': 'screen.glow', 'texts': {'en': 'Screen glow', 'zh': '屏幕亮度'}},
    ]}


def workshop_supplement():
    """Delta over ``workshop``: replace one direct text and add one alias."""
    return {'languages': ['en', 'zh', 'ja'], 'entries': [
        {'key': 'door.lock', 'texts': {'zh': '门锁已锁定'}},
        {'key': 'direct.lock', 'target': 'shortcut.lock'},
    ]}


def long_supplement():
    """Delta over ``long``: touch an alias endpoint and add another alias."""
    return {'languages': ['en', 'zh'], 'entries': [
        {'key': 'panel.indicator.l0002', 'texts': {'zh': '指示灯 0002 · 升级后请先断电。'}},
        {'key': 'panel.indicator.l0002.entry', 'target': 'panel.indicator.l0002'},
    ]}


def supplement(name):
    if name == 'workshop':
        return workshop_supplement()
    if name == 'long':
        return long_supplement()
    raise KeyError(name)


def long_manifest():
    entries = []
    for index in range(3072):
        name = f'panel.indicator.l{index:04d}'
        if index % 4 == 3:
            entries.append({'key': name, 'target': f'panel.indicator.l{index - 1:04d}'})
        else:
            texts = {'en': f'Indicator {index:04d} · Check the housing before switching modes.'}
            if index % 5:
                texts['zh'] = f'指示灯 {index:04d} · 切换模式前请检查外壳。'
            entries.append({'key': name, 'texts': texts})
    return {'languages': ['en', 'zh'], 'entries': entries}


@lru_cache(maxsize=len(CATALOG))
def sample(name):
    if name == 'prefix':
        payload, _ = pack_expanded(b'\x01\x01a', 1, 'zlib')
        return seal(write_header(2, ('en',), 1, 1) + payload)
    if name == 'short':
        return sample('workshop')[:-5]
    if name in ('long', 'long-legacy'):
        return compile_manifest(long_manifest(), version=1 if name == 'long-legacy' else 2, width=48)
    document = workshop()
    if name == 'revision':
        document['entries'][0]['texts']['zh'] = '门锁已闭合'
    return compile_manifest(document, width=2 if name == 'legacy' else 4, version=1 if name == 'legacy' else 2)

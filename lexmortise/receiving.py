from .batching import BlockCache
from .faults import Rejected
from .inspection import describe
from .intake import open_bundle
from .limits import MAX_BATCH


def _effort(cache, before):
    member = cache.delta(before)
    member['separate_expansions'] = member['block_occurrences']
    member['separate_parses'] = member['block_occurrences'] - member['expansion_failures']
    return member


def receive(members):
    if not isinstance(members, list) or not 1 <= len(members) <= MAX_BATCH:
        raise Rejected('batch_size')
    cache = BlockCache()
    verdicts = []
    for member in members:
        before = cache.snapshot()
        try:
            verdicts.append(dict(accepted=True, bundle=describe(open_bundle(member, cache)),
                                 effort=_effort(cache, before)))
        except Rejected as error:
            verdicts.append(dict(accepted=False, error=error.public(),
                                 effort=_effort(cache, before)))
    totals = cache.snapshot()
    totals.update(
        separate_expansions=totals['block_occurrences'],
        separate_parses=totals['block_occurrences'] - totals['expansion_failures'],
        shared_valid_blocks=totals['reused_expansions'],
    )
    return {'members': verdicts, 'effort': totals}

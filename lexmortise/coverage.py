from .graph import terminals


def coverage(bundle):
    endpoints = terminals(bundle.entries)
    results = {lang: dict(direct=0, direct_fallback=0, aliases=0, alias_fallback=0)
               for lang in bundle.languages}
    for row in bundle.entries:
        available = dict(endpoints[row.key].texts)
        for lang, stats in results.items():
            if row.target is None:
                stats['direct' if lang in available else 'direct_fallback'] += 1
            else:
                stats['aliases' if lang in available else 'alias_fallback'] += 1
    return results

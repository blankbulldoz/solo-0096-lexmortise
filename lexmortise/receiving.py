from .faults import Rejected
from .inspection import describe
from .intake import open_bundle
from .limits import MAX_BATCH


def receive(members):
    if not isinstance(members, list) or not 1 <= len(members) <= MAX_BATCH:
        raise Rejected('batch_size')
    verdicts = []
    for member in members:
        try:
            verdicts.append(dict(accepted=True, bundle=describe(open_bundle(member))))
        except Rejected as error:
            verdicts.append(dict(accepted=False, error=error.public()))
    return {'members': verdicts}

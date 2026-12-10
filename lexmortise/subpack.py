"""Budgeted, priority-ordered sub-pack export.

The receiving workstation takes a verified :class:`~lexmortise.model.Bundle`
plus ordered required keys, ordered optional keys and an absolute byte cap.
It closes every selected alias over its whole reference chain, unions shared
dependencies only once, and fits the result by the *final downloaded wire
length* of the re-encoded sub-pack.

Selection rule
--------------
1. The complete required closure is built first and must fit the budget.  If
   even that closure is too large the operation is rejected with
   ``required_over_budget`` and no attachment is produced.
2. Optional keys are tried strictly in the caller's priority order.  Each
   trial encodes the candidate closure; it is kept only when the resulting
   wire is within the cap.  A failed trial is recorded as skipped and the
   loop continues with the next optional key (one over-budget item never
   blocks later, smaller items).
"""
from base64 import b64encode
from dataclasses import dataclass

from . import grammar
from .encode import encode
from .faults import Rejected
from .integrity import fingerprint, sha256_hex
from .limits import MAX_FILE, MAX_ROWS

DEFAULT_VERSION = 2
DEFAULT_WIDTH = 256
DEFAULT_MODE = 'auto'
FILENAME = 'subpack.lxm'

ROLE_REQUIRED = 'required'
ROLE_OPTIONAL = 'optional'
STATUS_SELECTED = 'selected'
STATUS_ALREADY = 'already_included'
STATUS_SKIPPED = 'skipped'
REASON_BUDGET = 'budget'
REASON_REQUIRED_BUDGET = 'required_closure_exceeds_budget'


@dataclass(frozen=True)
class Subpack:
    wire: bytes
    report: dict

    @property
    def bytes(self):
        return len(self.wire)


def normalise_key_list(value, field):
    """Validate an ordered key list and drop repeated occurrences."""
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_ROWS:
        raise Rejected('key_list_shape', details={'field': field})
    ordered = []
    seen = set()
    for item in value:
        name = grammar.key(item)
        if name not in seen:
            seen.add(name)
            ordered.append(name)
    return ordered


def validate_budget(value):
    if type(value) is not int or isinstance(value, bool) or not 0 <= value <= MAX_FILE:
        raise Rejected('budget_shape')
    return value


def packing_options(data):
    """Read export packing from either a nested ``packing`` object or flat
    ``version``/``width``/``mode`` fields.  The export defaults to the most
    compact restart layout (version 2, one block per 256 rows, auto storage).
    """
    nested = data.get('packing')
    source = nested if isinstance(nested, dict) else data
    version = source.get('version', DEFAULT_VERSION)
    width = source.get('width', DEFAULT_WIDTH)
    mode = source.get('mode', DEFAULT_MODE)
    if type(version) is not int or version not in (1, 2):
        raise Rejected('packing_options')
    if type(width) is not int or not 1 <= width <= 256:
        raise Rejected('packing_options')
    if mode not in ('raw', 'zlib', 'auto'):
        raise Rejected('packing_options')
    if version == 1 and mode == 'zlib':
        raise Rejected('packing_options')
    return version, width, mode


def chain_of(rows, key):
    """Return the full reference chain ``[requested, ..., terminal]``.

    The source bundle already passed whole-graph validation, so the chain is
    finite and ends at a direct entry; the guard keeps this function safe if
    it is ever fed an unvalidated graph.
    """
    chain = []
    seen = set()
    current = key
    while True:
        if current in seen:
            raise Rejected('alias_cycle')
        seen.add(current)
        chain.append(current)
        row = rows.get(current)
        if row is None:
            raise Rejected('alias_missing', details={'key': current})
        if row.target is None:
            return tuple(chain)
        current = row.target


def _decision(key, role, status, chain, *, added=(), **extra):
    item = {'key': key, 'role': role, 'status': status,
            'chain': list(chain), 'added': sorted(added)}
    item.update(extra)
    return item


def build_subpack(bundle, required, optional, budget, *,
                  version=DEFAULT_VERSION, width=DEFAULT_WIDTH, mode=DEFAULT_MODE):
    rows = {entry.key: entry for entry in bundle.entries}
    required = normalise_key_list(required, 'required')
    optional = normalise_key_list(optional, 'optional')
    budget = validate_budget(budget)

    unknown = [key for key in (*required, *optional) if key not in rows]
    if unknown:
        raise Rejected('key_missing', details={'key': unknown[0], 'keys': unknown})

    chains = {key: chain_of(rows, key) for key in (*required, *optional)}

    def encode_set(key_set):
        entries = [rows[key] for key in sorted(key_set)]
        return encode(bundle.languages, entries, version=version, width=width, mode=mode)

    def closure(keys):
        result = set()
        for key in keys:
            result.update(chains[key])
        return result

    # ---- Phase 1: every required key plus its whole chain is mandatory. ----
    required_closure = closure(required)
    required_wire = encode_set(required_closure) if required_closure else b''
    required_bytes = len(required_wire)
    if required_bytes > budget:
        raise Rejected('required_over_budget', details={
            'reason': REASON_REQUIRED_BUDGET,
            'budget': budget,
            'bytes': required_bytes,
            'download_bytes': required_bytes,
            'overflow': required_bytes - budget,
            'required': required,
            'required_keys': sorted(required_closure),
        })

    selected = set(required_closure)

    # ---- Phase 2: optional keys in priority order, skip-and-continue. ----
    decisions = []
    skipped = []
    accepted_optional = []

    for key in required:
        chain = chains[key]
        decisions.append(_decision(
            key, ROLE_REQUIRED, STATUS_SELECTED, chain, added=chain))

    for key in optional:
        chain = chains[key]
        if key in selected:
            # The key (and therefore its whole chain) already arrived through
            # the required closure or an earlier accepted selection.
            decisions.append(_decision(key, ROLE_OPTIONAL, STATUS_ALREADY, chain))
            continue

        candidate = selected | set(chain)
        candidate_wire = encode_set(candidate)
        candidate_bytes = len(candidate_wire)
        if candidate_bytes <= budget:
            added = set(chain) - selected
            selected = candidate
            accepted_optional.append(key)
            decisions.append(_decision(
                key, ROLE_OPTIONAL, STATUS_SELECTED, chain, added=added,
                bytes=candidate_bytes))
        else:
            record = _decision(
                key, ROLE_OPTIONAL, STATUS_SKIPPED, chain,
                reason=REASON_BUDGET, candidate_bytes=candidate_bytes,
                budget=budget, overflow=candidate_bytes - budget)
            skipped.append(record)
            decisions.append(record)

    if not selected:
        raise Rejected('selection_empty')

    # The final download is encoded once more from the authoritative set so
    # the reported byte count is exactly the attachment's byte count.
    wire = encode_set(selected)
    final_bytes = len(wire)
    if final_bytes > budget:  # defensive: cannot happen after the loop guards
        raise Rejected('required_over_budget', details={
            'reason': REASON_REQUIRED_BUDGET, 'budget': budget, 'bytes': final_bytes,
            'overflow': final_bytes - budget, 'required_keys': sorted(selected)})

    requested_accepted = list(required) + accepted_optional
    requested_set = set(requested_accepted)
    brought_by = {key: [] for key in selected}
    for requester in requested_accepted:
        for member in chains[requester]:
            brought_by[member].append(requester)

    dependencies = []
    for key in sorted(selected):
        if key in requested_set:
            continue
        owners = brought_by[key]
        dependencies.append({
            'key': key,
            'kind': 'terminal' if rows[key].target is None else 'alias',
            'brought_by': owners,
            'shared': len(owners) > 1,
        })

    selected_keys = sorted(selected)
    semantic_id = fingerprint(bundle.languages, [rows[key] for key in selected_keys])
    wire_id = sha256_hex(wire)
    encoded = b64encode(wire).decode('ascii')

    accepted_count = len(required) + len(accepted_optional)
    report = {
        'ok': True,
        'operation': 'subpack',
        'filename': FILENAME,
        'budget': budget,
        'packing': {'version': version, 'width': width, 'mode': mode},
        'source': {
            'version': bundle.version,
            'languages': list(bundle.languages),
            'rows': len(bundle.entries),
            'wire_id': bundle.wire_id,
            'semantic_id': bundle.semantic_id,
        },
        'required': {'keys': list(required), 'closure': sorted(required_closure),
                     'bytes': required_bytes},
        'optional_order': list(optional),
        'selected': selected_keys,
        'selected_keys': selected_keys,
        'key_set': selected_keys,
        'count': len(selected_keys),
        'requested_count': len(requested_accepted),
        'accepted_optional': accepted_optional,
        'dependencies': dependencies,
        'dependency_keys': [item['key'] for item in dependencies],
        'included': decisions,
        'decisions': decisions,
        'skipped': skipped,
        'skipped_keys': [item['key'] for item in skipped],
        'skipped_count': len(skipped),
        'bytes': final_bytes,
        'size': final_bytes,
        'download_bytes': final_bytes,
        'semantic_id': semantic_id,
        'wire_id': wire_id,
        'wire': encoded,
        'attachment': {
            'filename': FILENAME,
            'media_type': 'application/octet-stream',
            'encoding': 'base64',
            'bytes': final_bytes,
            'data': encoded,
        },
    }
    return Subpack(wire=wire, report=report)


def plan_request(data, open_bundle):
    """HTTP-facing helper: resolve the verified source and build the plan."""
    bundle = open_bundle(data.get('input'))
    required = _field(data, ('required', 'required_keys', 'must', 'must_keys', 'requiredKeys'))
    optional = _field(data, ('optional', 'optional_keys', 'candidates', 'preferred', 'optionalKeys'))
    budget = _field(data, ('budget', 'max_bytes', 'byte_limit', 'cap_bytes', 'max_size', 'maxBytes'))
    if budget is None:
        raise Rejected('budget_shape')
    version, width, mode = packing_options(data)
    return build_subpack(bundle, required, optional, budget,
                         version=version, width=width, mode=mode)


def _field(data, names):
    for name in names:
        if name in data and data[name] is not None:
            return data[name]
    return None

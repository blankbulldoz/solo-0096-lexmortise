"""按工位在用包、候选包与交接点清单导出分批上线步骤。

每个交接点连接两台设备，各自用本端的术语键与语言查词；两端实际文字
（含回退后的命中语言）完全一致时交接点开放，否则必须关闭。计划重放
以真实查词结果为据，并为每个设备记录词包字节身份与术语终点。
"""
from . import grammar
from .faults import Rejected
from .intake import open_bundle
from .lookup import Lookup

LINE_MAIN = 'main'
LINE_INDEPENDENT = 'independent'


def _identifier(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 96:
        raise Rejected('roster_shape')
    return value


def _input_spec(value):
    if not isinstance(value, dict):
        raise Rejected('roster_shape')
    if set(value) == {'sample'} and isinstance(value['sample'], str):
        return value
    if set(value) == {'bytes'} and isinstance(value['bytes'], str):
        return value
    raise Rejected('roster_shape')


def _bundle_identity(bundle):
    return dict(wire_id=bundle.wire_id, semantic_id=bundle.semantic_id,
                version=bundle.version, bytes=bundle.size,
                languages=list(bundle.languages))


class Roster:
    def __init__(self, document):
        if not isinstance(document, dict) or set(document) not in (
                {'stations', 'handoffs'}, {'stations', 'handoffs', 'restrictions'}):
            raise Rejected('roster_shape')
        self.station_order, self.stations = self._read_stations(document['stations'])
        self.handoffs = self._read_handoffs(document['handoffs'])
        restrictions = document.get('restrictions', {})
        if not isinstance(restrictions, dict):
            raise Rejected('roster_shape')
        self.keep_open = self._read_keep_open(restrictions.get('keep_open', []))
        self._check_lines()

    def _read_stations(self, raw):
        if not isinstance(raw, list) or not 1 <= len(raw) <= 64:
            raise Rejected('roster_shape')
        stations, order = {}, []
        for item in raw:
            if not isinstance(item, dict) or set(item) not in (
                    {'id', 'line', 'current', 'candidate'},
                    {'id', 'line', 'current', 'candidate', 'label'}):
                raise Rejected('roster_shape')
            name = _identifier(item['id'])
            if name in stations:
                raise Rejected('roster_duplicate')
            if item['line'] not in (LINE_MAIN, LINE_INDEPENDENT):
                raise Rejected('roster_shape')
            current = open_bundle(_input_spec(item['current']))
            record = dict(id=name, line=item['line'], label=item.get('label', name),
                          current=_bundle_identity(current), current_bundle=current,
                          candidate_spec=_input_spec(item['candidate']),
                          candidate=None, candidate_bundle=None, rejection=None)
            try:
                candidate = open_bundle(record['candidate_spec'])
            except Rejected as error:
                record['rejection'] = error.public()
            else:
                record['candidate'] = _bundle_identity(candidate)
                record['candidate_bundle'] = candidate
            stations[name] = record
            order.append(name)
        return order, stations

    def _read_handoffs(self, raw):
        if not isinstance(raw, list) or not 0 <= len(raw) <= 64:
            raise Rejected('roster_shape')
        handoffs, names = [], set()
        for item in raw:
            if not isinstance(item, dict) or set(item) not in (
                    {'id', 'line', 'ends', 'fallback_allowed'},
                    {'id', 'line', 'ends', 'fallback_allowed', 'label'}):
                raise Rejected('roster_shape')
            name = _identifier(item['id'])
            if name in names:
                raise Rejected('roster_duplicate')
            names.add(name)
            if item['line'] not in (LINE_MAIN, LINE_INDEPENDENT):
                raise Rejected('roster_shape')
            ends = item['ends']
            if not isinstance(ends, list) or len(ends) != 2:
                raise Rejected('roster_shape')
            parsed_ends = []
            for end in ends:
                if not isinstance(end, dict) or set(end) != {'station', 'key', 'language'}:
                    raise Rejected('roster_shape')
                station = _identifier(end['station'])
                if station not in self.stations:
                    raise Rejected('roster_station')
                parsed_ends.append(dict(station=station, key=grammar.key(end['key']),
                                        language=grammar.language(end['language'])))
            if not isinstance(item['fallback_allowed'], bool):
                raise Rejected('roster_shape')
            handoffs.append(dict(id=name, line=item['line'], label=item.get('label', name),
                                 ends=tuple(parsed_ends),
                                 fallback_allowed=item['fallback_allowed']))
        return handoffs

    def _read_keep_open(self, raw):
        if not isinstance(raw, list):
            raise Rejected('roster_shape')
        keep = set()
        for name in raw:
            name = _identifier(name)
            if not any(point['id'] == name for point in self.handoffs):
                raise Rejected('roster_handoff')
            keep.add(name)
        return keep

    def _check_lines(self):
        for point in self.handoffs:
            for end in point['ends']:
                if self.stations[end['station']]['line'] != point['line']:
                    raise Rejected('roster_line')


def observe(station_record, updated, key, language):
    """对设备当前实际加载的词包执行一次查词，返回终点与真实文字。"""
    bundle = station_record['candidate_bundle'] if updated else station_record['current_bundle']
    identity = station_record['candidate'] if updated else station_record['current']
    try:
        hit = Lookup(bundle, language).get(key)
    except Rejected as error:
        return dict(ok=False, reason=error.code, wire_id=identity['wire_id'],
                    semantic_id=identity['semantic_id'], key=key, language=language,
                    terminal=None, hit_language=None, text=None, fallback=None)
    if hit is None:
        return dict(ok=False, reason='key_missing', wire_id=identity['wire_id'],
                    semantic_id=identity['semantic_id'], key=key, language=language,
                    terminal=None, hit_language=None, text=None, fallback=None)
    return dict(ok=True, reason=None, wire_id=identity['wire_id'],
                semantic_id=identity['semantic_id'], key=key, language=language,
                terminal=hit['terminal'], hit_language=hit['language'], text=hit['text'],
                fallback=hit['fallback'])


def evaluate_handoff(point, stations, updated, keep_open):
    ends = []
    for end in point['ends']:
        observation = observe(stations[end['station']], end['station'] in updated,
                              end['key'], end['language'])
        observation['station'] = end['station']
        ends.append(observation)
    left, right = ends
    if not left['ok'] or not right['ok']:
        status, reason = 'closed', (left['reason'] if not left['ok'] else right['reason'])
    elif not point['fallback_allowed'] and (left['fallback'] or right['fallback']):
        status, reason = 'closed', 'fallback_forbidden'
    elif left['text'] != right['text'] or left['hit_language'] != right['hit_language']:
        status, reason = 'closed', 'text_mismatch'
    else:
        status, reason = 'open', None
    return dict(id=point['id'], line=point['line'], label=point['label'], status=status,
                reason=reason, fallback_allowed=point['fallback_allowed'],
                must_remain_open=point['id'] in keep_open, ends=ends)


def snapshot(points, stations, updated, keep_open):
    rows = [evaluate_handoff(point, stations, updated, keep_open) for point in points]
    closures, illegal = [], []
    main_closed = independent_closed = 0
    for row in rows:
        if row['status'] != 'closed':
            continue
        if row['line'] == LINE_MAIN:
            main_closed += 1
        else:
            independent_closed += 1
        point = next(item for item in points if item['id'] == row['id'])
        pending = sorted({end['station'] for end in point['ends']
                          if end['station'] not in updated})
        resume = dict(after_stations_updated=pending) if pending else dict(already_resumable=True)
        closures.append(dict(handoff=row['id'], line=row['line'], reason=row['reason'],
                             resume_when=resume))
    if independent_closed:
        illegal.append('independent_handoff_closed')
    if main_closed > 1:
        illegal.append('two_main_handoffs_closed')
    if any(row['status'] == 'closed' and row['id'] in keep_open for row in rows):
        illegal.append('must_remain_open_closed')
    return rows, closures, illegal


def _target_match(point, stations):
    """两端候选包的目标查词是否一致，用于判断关闭后是否仍有恢复路径。"""
    probes = []
    for end in point['ends']:
        record = stations[end['station']]
        if record['candidate_bundle'] is None:
            return False
        probes.append(observe(record, True, end['key'], end['language']))
    left, right = probes
    if not left['ok'] or not right['ok']:
        return False
    if not point['fallback_allowed'] and (left['fallback'] or right['fallback']):
        return False
    return left['text'] == right['text'] and left['hit_language'] == right['hit_language']


def _closure_resumable(point, stations, updated, closing_station):
    for end in point['ends']:
        other = end['station']
        if other != closing_station and other not in updated:
            if stations[other]['candidate_bundle'] is None:
                return False, 'resume_blocked_bad_candidate'
    if not _target_match(point, stations):
        return False, 'resume_target_mismatch'
    return True, None


class Planner:
    def __init__(self, roster):
        self.roster = roster
        self.stations = roster.stations
        self.order = roster.station_order
        self.points = roster.handoffs
        self.keep_open = roster.keep_open
        self.ledger = []

    def legal_moves(self, state, step_index):
        moves = []
        for name in self.order:
            if name in state or self.stations[name]['candidate_bundle'] is None:
                continue
            rows, closures, illegal = snapshot(self.points, self.stations,
                                               frozenset(state | {name}), self.keep_open)
            if illegal:
                self.ledger.append(dict(step=step_index, station=name, rejected=illegal))
                continue
            unresumable = None
            for closure in closures:
                point = next(item for item in self.points if item['id'] == closure['handoff'])
                ok, why = _closure_resumable(point, self.stations, state, name)
                if not ok:
                    unresumable = (closure['handoff'], why)
                    break
            if unresumable is not None:
                self.ledger.append(dict(step=step_index, station=name, rejected=[unresumable[1]],
                                        handoff=unresumable[0]))
                continue
            moves.append((name, rows, closures))
        return moves

    def search(self):
        memo = set()

        def dive(state):
            if state in memo:
                return None
            memo.add(state)
            if len(state) == len(self.order):
                return []
            for name, rows, closures in self.legal_moves(state, len(state)):
                trail = dive(frozenset(state | {name}))
                if trail is not None:
                    return [(name, rows, closures)] + trail
            return None

        return dive(frozenset())

    def extend_greedy(self):
        state, trail, seen = set(), [], set()
        while True:
            key = frozenset(state)
            if key in seen:
                break
            seen.add(key)
            moves = self.legal_moves(key, len(trail) + 1)
            if not moves:
                break
            # 独立线优先，保证等待期间可独立完成的设备先交付。
            moves.sort(key=lambda move: 0
                       if self.stations[move[0]]['line'] == LINE_INDEPENDENT else 1)
            name, rows, closures = moves[0]
            state.add(name)
            trail.append((name, rows, closures))
        return trail

    def _dedup_ledger(self):
        unique, seen = [], set()
        for entry in self.ledger:
            marker = (entry['step'], entry['station'], tuple(entry['rejected']),
                      entry.get('handoff'))
            if marker in seen:
                continue
            seen.add(marker)
            unique.append(entry)
        return unique

    def blocked_reasons(self, updated):
        reasons = {}
        for name in self.order:
            if name in updated:
                continue
            why = []
            record = self.stations[name]
            if record['candidate_bundle'] is None:
                why.append(dict(code='candidate_rejected', detail=record['rejection']))
            for point in self.points:
                touched = [end['station'] for end in point['ends']]
                if name not in touched:
                    continue
                current_row = evaluate_handoff(point, self.stations, updated, self.keep_open)
                if current_row['status'] == 'closed':
                    why.append(dict(code='handoff_already_closed', handoff=point['id'],
                                    reason=current_row['reason']))
                if record['candidate_bundle'] is None:
                    continue
                trial_row = evaluate_handoff(point, self.stations, updated | {name},
                                             self.keep_open)
                if trial_row['status'] == 'closed':
                    if point['id'] in self.keep_open:
                        why.append(dict(code='would_close_keep_open', handoff=point['id'],
                                        reason=trial_row['reason']))
                    elif point['line'] == LINE_INDEPENDENT:
                        why.append(dict(code='would_close_independent', handoff=point['id'],
                                        reason=trial_row['reason']))
                    elif not _closure_resumable(point, self.stations, updated, name)[0]:
                        why.append(dict(code='closure_not_resumable', handoff=point['id'],
                                        reason=trial_row['reason']))
            if why:
                reasons[name] = why
        return reasons

    def run(self):
        initial_rows, _, initial_illegal = snapshot(self.points, self.stations, frozenset(),
                                                     self.keep_open)
        if initial_illegal:
            raise Rejected('roster_initial_' + initial_illegal[0])
        trail = self.search()
        complete = trail is not None
        if complete:
            ledger = self._dedup_ledger()
        else:
            # DFS 记录只用于证明无完整顺序；重放以贪心扩展的真实尝试为准。
            self.ledger = []
            trail = self.extend_greedy()
            ledger = self._dedup_ledger()

        state, step_reports = set(), []
        for index, (name, rows, closures) in enumerate(trail, start=1):
            state.add(name)
            record = self.stations[name]
            step_reports.append(dict(
                step=index, station=name, line=record['line'], label=record['label'],
                action='update',
                bundle=dict(wire_id=record['candidate']['wire_id'],
                            semantic_id=record['candidate']['semantic_id'],
                            version=record['candidate']['version'],
                            bytes=record['candidate']['bytes']),
                handoffs=rows, closures=closures,
                closed_main_count=sum(1 for row in rows
                                      if row['status'] == 'closed' and row['line'] == LINE_MAIN),
                open_count=sum(1 for row in rows if row['status'] == 'open')))
        updated = frozenset(state)
        final_rows, final_closures, _ = snapshot(self.points, self.stations, updated,
                                                 self.keep_open)
        blocked = self.blocked_reasons(updated)
        delivered, pending = [], []
        for name in self.order:
            record = self.stations[name]
            identity = record['candidate'] if name in updated else record['current']
            entry = dict(station=name, line=record['line'], label=record['label'],
                         wire_id=identity['wire_id'], semantic_id=identity['semantic_id'])
            if name in updated:
                delivered.append(entry)
            else:
                entry['rejection'] = record['rejection']
                entry['blocked_by'] = blocked.get(name, [])
                pending.append(entry)
        return dict(
            stations=[dict(
                id=record['id'], line=record['line'], label=record['label'],
                current=record['current'], candidate=record['candidate'],
                candidate_rejected=record['rejection'],
                updated=record['id'] in updated) for record in
                (self.stations[name] for name in self.order)],
            handoffs=[dict(id=point['id'], line=point['line'], label=point['label'],
                           fallback_allowed=point['fallback_allowed'],
                           must_remain_open=point['id'] in self.keep_open,
                           ends=[dict(station=end['station'], key=end['key'],
                                      language=end['language']) for end in point['ends']])
                      for point in self.points],
            initial=dict(handoffs=initial_rows),
            plan=dict(complete=complete, step_count=len(step_reports), steps=step_reports,
                      rejection_ledger=ledger),
            final=dict(handoffs=final_rows, closures=final_closures,
                       closed_main_count=sum(1 for row in final_rows
                                             if row['status'] == 'closed'
                                             and row['line'] == LINE_MAIN),
                       closed_independent_count=sum(
                           1 for row in final_rows
                           if row['status'] == 'closed'
                           and row['line'] == LINE_INDEPENDENT)),
            delivered=delivered, pending=pending,
            constraints=dict(keep_open=sorted(self.keep_open),
                             one_device_per_step=True,
                             max_main_closure_per_step=1,
                             independent_handoffs_always_open=True))


def plan_rollout(document):
    return Planner(Roster(document)).run()

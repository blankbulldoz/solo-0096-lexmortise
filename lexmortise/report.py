"""把上线计划重放结果渲染成操作员可阅读的中文报告。"""
from .rollout import LINE_INDEPENDENT, LINE_MAIN

LINE_NAME = {LINE_MAIN: '主线', LINE_INDEPENDENT: '独立线'}
STATUS_NAME = {'open': '开放', 'closed': '关闭'}
REASON_NAME = {
    'text_mismatch': '两端实际文字或命中语言不一致',
    'fallback_forbidden': '该交接点禁止回退但出现回退命中',
    'key_missing': '本端术语键在词包中不存在',
    'requested_language': '请求语言不在词包语言契约内',
}
BLOCK_NAME = {
    'candidate_rejected': '候选词包核验未通过，只能待处理',
    'handoff_already_closed': '交接点已关闭，需等对端更新后恢复',
    'would_close_keep_open': '本班要求该交接点保持开放，更新会使其失配',
    'would_close_independent': '独立线交接点全程必须开放，更新会使其失配',
    'closure_not_resumable': '关闭后无恢复路径（对端候选不可用或终点不一致）',
}
REJECT_NAME = {
    'independent_handoff_closed': '独立线交接点会被关闭，违反全程开放约束',
    'two_main_handoffs_closed': '一步内同时关闭两处主线交接点，超出每步一处的上限',
    'must_remain_open_closed': '本班强制开放的交接点会被关闭',
    'resume_blocked_bad_candidate': '关闭后对端候选为坏包，没有恢复路径',
    'resume_target_mismatch': '两端候选终点文字仍不一致，关闭后无法恢复',
}


def _end_line(end):
    tag = '回退' if end['fallback'] else '实译'
    return (f"    - {end['key']} @ {end['language']} → 终点 {end['terminal']}，"
            f"命中语言 {end['hit_language']}（{tag}），文字「{end['text']}」，"
            f"词包 {end['wire_id'][:12]}")


def render_report(result, title):
    lines = [f"## {title}", '']
    plan = result['plan']
    lines.append(f"计划完整性：{'全部工位可上线' if plan['complete'] else '无全量合法顺序，仅能部分推进'}")
    lines.append(f"步骤数：{plan['step_count']}；每步最多更新一台设备，"
                 f"每步结束主线最多关闭一处交接点，独立线交接点全程开放。")
    lines.append('')
    lines.append('### 初始状态核对')
    for row in result['initial']['handoffs']:
        lines.append(f"- 交接点 {row['id']}（{LINE_NAME[row['line']]}）：{STATUS_NAME[row['status']]}")
        for end in row['ends']:
            lines.append(_end_line(end))
    lines.append('')
    lines.append('### 逐步重放')
    if not plan['steps']:
        lines.append('- 没有可执行的更新步骤。')
    for step in plan['steps']:
        lines.append(
            f"- 第 {step['step']} 步：更新工位 {step['station']}"
            f"（{LINE_NAME[step['line']]}），装入词包 {step['bundle']['wire_id'][:12]}，"
            f"{step['bundle']['bytes']} 字节，语义身份 {step['bundle']['semantic_id'][:12]}")
        for row in step['handoffs']:
            state = STATUS_NAME[row['status']]
            extra = f"，{REASON_NAME.get(row['reason'], row['reason'])}" if row['reason'] else ''
            lines.append(f"  - {row['id']}：{state}{extra}")
            for end in row['ends']:
                lines.append('  ' + _end_line(end).lstrip())
        if step['closures']:
            for closure in step['closures']:
                resume = closure['resume_when']
                if 'already_resumable' in resume:
                    when = '本步后已可恢复'
                else:
                    when = '暂停后等 ' + '、'.join(resume['after_stations_updated']) + ' 更新完成才恢复'
                lines.append(f"  - 停线：{closure['handoff']} 自第 {step['step']} 步暂停；{when}")
        else:
            lines.append('  - 本步无新增停线。')
    lines.append('')
    lines.append('### 逐步被拒动作')
    if plan['rejection_ledger']:
        for entry in plan['rejection_ledger']:
            handoff = f"（交接点 {entry['handoff']}）" if entry.get('handoff') else ''
            when = '开工前' if entry['step'] == 0 else f"第 {entry['step']} 步完成后"
            reasons = '、'.join(REJECT_NAME.get(code, code) for code in entry['rejected'])
            lines.append(f"- {when}尝试更新 {entry['station']}：{reasons}{handoff}")
    else:
        lines.append('- 无被拒动作。')
    lines.append('')
    lines.append('### 最终状态与交付集合')
    final = result['final']
    lines.append(f"- 主线关闭交接点数：{final['closed_main_count']}；"
                 f"独立线关闭交接点数：{final['closed_independent_count']}")
    for row in final['handoffs']:
        lines.append(f"  - {row['id']}（{LINE_NAME[row['line']]}）：{STATUS_NAME[row['status']]}"
                     + (f"，{REASON_NAME.get(row['reason'], row['reason'])}" if row['reason'] else ''))
        for end in row['ends']:
            lines.append('  ' + _end_line(end).lstrip())
    delivered = '、'.join(item['station'] for item in result['delivered']) or '无'
    lines.append(f"- 可交付设备：{delivered}")
    if result['pending']:
        lines.append('- 待处理设备及现场约束：')
        for item in result['pending']:
            lines.append(f"  - {item['station']}（{LINE_NAME[item['line']]}）")
            if item['rejection']:
                detail = item['rejection']
                lines.append(f"    - 候选坏包：{detail['code']}"
                             + (f"，展开偏移 {detail['offset']}，块 {detail['block']}"
                                if detail.get('block') is not None else ''))
            for block in item['blocked_by']:
                text = BLOCK_NAME.get(block['code'], block['code'])
                if block.get('handoff'):
                    text = f"{text}（交接点 {block['handoff']}"
                    if block.get('reason'):
                        text += f"，{REASON_NAME.get(block['reason'], block['reason'])}"
                    text += '）'
                lines.append(f"    - {text}")
    else:
        lines.append('- 无待处理设备，全部工位完成上线。')
    lines.append('')
    return '\n'.join(lines)

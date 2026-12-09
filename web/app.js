const api = '/lexmortise/api/';
const get = id => document.getElementById(id);
const names = {prefix_span:'块内前缀越界', seal_mismatch:'末尾完整性校验失败', alias_cycle:'别名成环', alias_missing:'别名目标缺失', requested_language:'词包未声明该语言', short_input:'字节未收齐', packing_options:'存储模式与版本不兼容', input_capacity:'输入超过 4 MiB', key_syntax:'术语键格式不正确', block_capacity:'块超出容量', block_count:'块数量超出容量', route_missing:'入口不存在'};
let source = null;
let epoch = 0;
let actionId = 0;

function errorText(error) {
  const label = names[error.code] || (error.code ? `请求被拒绝（${error.code}）` : error.message || '连接失败');
  if (error.offset === undefined) return label;
  return `${label} · ${error.scope === 'expanded' ? `块 ${error.block} 内第` : '字节'} ${error.offset}`;
}

function status(node, text, bad = false) {
  node.textContent = text;
  node.classList.toggle('bad', bad);
}

function option(value, text = value) {
  return new Option(text, value);
}

async function call(path, input) {
  const result = await fetch(api + path, input === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(input)
  });
  if (!result.ok) {
    const data = await result.json().catch(() => ({}));
    throw data.error || new Error(`请求失败（${result.status}）`);
  }
  if (result.headers.get('Content-Disposition')) return result.blob();
  return result.json();
}

async function fileInput(file) {
  if (file.size > 4 * 1024 * 1024) throw {code: 'input_capacity'};
  const bytes = new Uint8Array(await file.arrayBuffer());
  let binary = '';
  for (let i = 0; i < bytes.length; i += 16384) binary += String.fromCharCode(...bytes.subarray(i, i + 16384));
  return {bytes: btoa(binary)};
}

function fields(node, rows) {
  node.replaceChildren(...rows.flatMap(([key, value]) => {
    const dt = document.createElement('dt'), dd = document.createElement('dd');
    dt.textContent = key;
    dd.textContent = value;
    return [dt, dd];
  }));
}

function grid(headings, rows) {
  const table = document.createElement('table');
  for (const [section, items] of [[table.createTHead(), [headings]], [table.createTBody(), rows]]) {
    for (const values of items) {
      const row = section.insertRow();
      for (const value of values) {
        const cell = document.createElement(section.tagName === 'THEAD' ? 'th' : 'td');
        cell.textContent = value ?? '—';
        row.append(cell);
      }
    }
  }
  get('result').replaceChildren(table);
}

async function inspect() {
  const current = ++epoch;
  source = null;
  get('summary').replaceChildren();
  get('result').replaceChildren();
  status(get('message'), '选择操作查看词包结果。');
  status(get('verdict'), '正在核验…');
  try {
    const file = get('upload').files[0];
    const input = file ? await fileInput(file) : {sample: get('sample').value};
    const result = await call('inspect', {input});
    if (current !== epoch) return;
    source = input;
    status(get('verdict'), '允许查读与交付');
    fields(get('summary'), [['格式版本', result.version], ['术语 / 重启块', `${result.rows} / ${result.block_count}`], ['原始字节', result.bytes], ['词义身份', result.semantic_id]]);
    for (const select of document.querySelectorAll('[data-languages]')) {
      const previous = select.value;
      select.replaceChildren(...result.languages.map(lang => option(lang)));
      select.value = result.languages.includes(previous) ? previous : result.languages.includes('zh') ? 'zh' : result.languages[0];
    }
  } catch (error) {
    if (current === epoch) status(get('verdict'), errorText(error), true);
  }
}

function save(blob, name) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function rolloutPreset(kind) {
  const stations = [
    {id: 's1', line: 'main', label: '主线首工位', current: {sample: 'workshop'}, candidate: {sample: 'revision'}},
    {id: 's2', line: 'main', label: '主线中间工位', current: {sample: 'legacy'}, candidate: {sample: kind === 'deny' ? 'prefix' : 'revision'}},
    {id: 's3', line: 'main', label: '主线末工位', current: {sample: 'workshop'}, candidate: {sample: 'revision'}},
    {id: 't1', line: 'independent', label: '独立线首工位', current: {sample: 'workshop'}, candidate: {sample: 'legacy'}},
    {id: 't2', line: 'independent', label: '独立线末工位', current: {sample: 'legacy'}, candidate: {sample: 'workshop'}}
  ];
  const handoffs = [
    {id: 'h1', line: 'main', label: '主线首交接', fallback_allowed: true,
     ends: [{station: 's1', key: 'shortcut.lock', language: 'zh'}, {station: 's2', key: 'status.secure', language: 'zh'}]},
    {id: 'h2', line: 'main', label: '主线末交接', fallback_allowed: kind !== 'deny',
     ends: [{station: 's2', key: 'door.lock', language: 'zh'}, {station: 's3', key: 'shortcut.lock', language: 'zh'}]},
    {id: 'h3', line: 'independent', label: '独立线交接', fallback_allowed: true,
     ends: [{station: 't1', key: 'screen.glow', language: 'ja'}, {station: 't2', key: 'screen.glow', language: 'ja'}]}
  ];
  const roster = {stations, handoffs};
  if (kind === 'lock') roster.restrictions = {keep_open: ['h1']};
  return roster;
}

function endLine(end) {
  return `${end.key}@${end.language} → ${end.terminal}（${end.hit_language}${end.fallback ? ' 回退' : ''}）「${end.text}」 ${end.wire_id.slice(0, 12)}`;
}

function renderRollout(data) {
  const root = document.createElement('div');
  root.className = 'rollout';
  for (const step of data.plan.steps) {
    const card = document.createElement('article');
    const head = document.createElement('h3');
    head.textContent = `第 ${step.step} 步 · 更新 ${step.station}（${step.line === 'main' ? '主线' : '独立线'}）`;
    card.append(head);
    const wire = document.createElement('p');
    wire.textContent = `词包 ${step.bundle.wire_id} · ${step.bundle.bytes} 字节 · 语义 ${step.bundle.semantic_id}`;
    card.append(wire);
    const table = document.createElement('table');
    const body = table.createTBody();
    for (const row of step.handoffs) {
      const tr = body.insertRow();
      tr.insertCell().textContent = row.id;
      const state = tr.insertCell();
      state.textContent = row.status === 'open' ? '开放' : `关闭 · ${row.reason}`;
      state.classList.toggle('bad', row.status === 'closed');
      tr.insertCell().textContent = row.ends.map(endLine).join(' ⇄ ');
    }
    card.append(table);
    for (const closure of step.closures) {
      const note = document.createElement('p');
      const when = closure.resume_when.already_resumable ? '本步后可恢复' : `等 ${closure.resume_when.after_stations_updated.join('、')} 更新完成恢复`;
      note.textContent = `停线 ${closure.handoff}：自第 ${step.step} 步暂停，${when}。`;
      note.classList.add('bad');
      card.append(note);
    }
    root.append(card);
  }
  const summary = document.createElement('article');
  summary.innerHTML = `<h3>终态与交付</h3><p>主线关闭 ${data.final.closed_main_count} 处，独立线关闭 ${data.final.closed_independent_count} 处。</p>`;
  const delivered = document.createElement('p');
  delivered.textContent = `可交付设备：${data.delivered.map(item => item.station).join('、') || '无'}`;
  summary.append(delivered);
  if (data.pending.length) {
    const pending = document.createElement('p');
    pending.classList.add('bad');
    pending.textContent = `待处理：${data.pending.map(item => item.station).join('、')}`;
    summary.append(pending);
  }
  root.append(summary);
  get('result').replaceChildren(root);
}

function render(op, data) {
  let message = '已完成。';
  if (op === 'lookup') {
    message = data.hit ? (data.hit.fallback ? '使用源语言回退。' : '已命中请求语言。') : '词包没有这个术语键。';
    if (data.hit) {
      const list = document.createElement('dl');
      fields(list, [['请求键', data.hit.key], ['终点', data.hit.terminal], ['实际语言', data.hit.language], ['文本', data.hit.text]]);
      get('result').append(list);
    }
  } else if (op === 'browse') {
    message = `共 ${data.count} 个匹配键，显示前 ${data.entries.length} 个。`;
    grid(['键', '别名目标', '直接语言'], data.entries.map(row => [row.key, row.target, row.languages.join('、')]));
  } else if (op === 'coverage') {
    grid(['语言', '直接实译', '直接回退', '别名实译', '别名回退'], Object.entries(data).map(([lang, row]) => [lang, row.direct, row.direct_fallback, row.aliases, row.alias_fallback]));
  } else if (op === 'blocks') {
    message = `尾签从第 ${data.seal_offset} 字节开始。`;
    grid(['首键', '末键', '载荷偏移', '存储 / 展开', '条数'], data.blocks.map(row => [row.first, row.last, row.payload_offset, `${row.stored} / ${row.expanded}`, row.count]));
  } else if (op === 'compare') {
    const labels = {added: '新增', removed: '移除', changed: '修改', identical: '相同'};
    message = `${data.identical ? '词义身份一致。' : '词义身份不同。'}${data.language_contract_changed ? '语言契约有变。' : ''} ${Object.entries(data.totals).map(([key, value]) => `${labels[key]} ${value}`).join(' · ')}`;
    grid(['术语键', '变化'], data.changes.map(row => [row.key, labels[row.kind]]));
  } else if (op === 'receive') {
    message = `已逐件判断 ${data.members.length} 份输入。`;
    grid(['次序', '结论', '说明'], data.members.map((item, i) => [i + 1, item.accepted ? '放行' : '拒绝', item.accepted ? `${item.bundle.rows} 个术语` : errorText(item.error)]));
  } else if (op === 'rollout') {
    message = data.plan.complete ? `存在完整合法顺序，共 ${data.plan.step_count} 步。` : `无全量合法顺序，可推进 ${data.plan.step_count} 步，${data.pending.length} 台设备待处理。`;
    renderRollout(data);
  } else {
    save(data, op === 'csv' ? 'projection.csv' : op === 'compile' ? 'compiled.lxm' : 'repacked.lxm');
    message = `开始下载 ${data.size} 字节。`;
  }
  status(get('message'), message);
}

async function operate(event) {
  event.preventDefault();
  const id = ++actionId;
  const revision = epoch;
  const op = event.submitter?.value || event.target.querySelector('button').value;
  const form = new FormData(event.target);
  const input = source;
  get('result').replaceChildren();
  status(get('message'), '正在处理…');
  try {
    const data = {input};
    if (!input && !['compile', 'receive', 'rollout'].includes(op)) throw new Error('请选用一个通过核验的词包。');
    if (op === 'rollout') {
      const custom = form.get('rosterJson').trim();
      data.roster = custom ? JSON.parse(custom) : rolloutPreset(form.get('preset'));
    }
    if (op === 'compare') {
      data.left = input;
      const file = form.get('peerFile');
      data.right = file?.size ? await fileInput(file) : {sample: form.get('peer')};
    }
    if (['lookup', 'csv'].includes(op)) data.language = form.get('language');
    if (op === 'lookup') data.key = form.get('key');
    if (op === 'browse') data.prefix = form.get('prefix');
    if (op === 'receive') data.members = form.getAll('member').map(sample => ({sample}));
    if (['compile', 'repack'].includes(op)) Object.assign(data, {version: Number(form.get('version')), width: Number(form.get('width')), mode: form.get('mode')});
    if (op === 'compile') {
      try { data.manifest = JSON.parse(form.get('manifest')); }
      catch { throw new Error('术语清单应为有效的 JSON。'); }
    }
    const result = await call(op, data);
    if (id === actionId && revision === epoch) render(op, result);
  } catch (error) {
    if (id === actionId && revision === epoch) status(get('message'), errorText(error), true);
  }
}

async function start() {
  for (const wrapper of document.querySelectorAll('[data-packing]')) wrapper.append(get('packing').content.cloneNode(true));
  for (const form of document.querySelectorAll('form')) form.addEventListener('submit', operate);
  get('sample').addEventListener('change', () => { get('upload').value = ''; inspect(); });
  get('upload').addEventListener('change', inspect);
  for (const tab of get('tabs').querySelectorAll('button')) tab.addEventListener('click', () => {
    for (const peer of get('tabs').querySelectorAll('button')) peer.setAttribute('aria-pressed', peer === tab);
    for (const panel of document.querySelectorAll('[data-panel]')) panel.hidden = ![tab.dataset.view, tab.dataset.view === 'lookup' ? 'browse' : ''].includes(panel.dataset.panel);
  });
  try {
    const catalogue = await call('examples');
    for (const select of [get('sample'), ...document.querySelectorAll('[data-samples]')]) {
      select.append(...Object.entries(catalogue.samples).map(([id, label]) => option(id, label)));
    }
    document.querySelector('[data-samples]').value = 'revision';
    for (const id of ['workshop', 'legacy', 'prefix', 'short']) {
      const input = document.createElement('input');
      Object.assign(input, {type: 'checkbox', name: 'member', value: id, checked: id !== 'short'});
      const label = document.createElement('label');
      label.append(input, catalogue.samples[id]);
      get('batch').append(label);
    }
    get('manifest').value = JSON.stringify(catalogue.manifest, null, 2);
    await inspect();
  } catch (error) {
    status(get('verdict'), errorText(error), true);
  }
}
start();

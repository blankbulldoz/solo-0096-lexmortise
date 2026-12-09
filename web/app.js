const api = '/lexmortise/api/';
const get = id => document.getElementById(id);
const names = {prefix_span:'块内前缀越界', seal_mismatch:'末尾完整性校验失败', alias_cycle:'别名成环', alias_missing:'别名目标缺失', requested_language:'词包未声明该语言', short_input:'字节未收齐', packing_options:'存储模式与版本不兼容', input_capacity:'输入超过 4 MiB', key_syntax:'术语键格式不正确', block_capacity:'块超出容量', block_count:'块数量超出容量', route_missing:'入口不存在', browse_options:'前缀或每页条数不合法', review_record:'审阅记录格式无效', review_record_missing:'找不到审阅记录', review_cursor_missing:'确认位置在新词包中不存在', review_key_missing:'审阅键在词包中缺失'};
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
    if (!input && !['compile', 'receive'].includes(op)) throw new Error('请选用一个通过核验的词包。');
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

// ---- 术语审阅续读：确认记录、跨版本核对与换客户端交接 ----
let reviewRecord = null;
const reviewChangeLabels = {inserted: '区间新增', deleted: '区间删除', changed: '实际查读变化', language: '语言契约变化'};
const reviewReasonLabels = {text_changed: '实际文本变化', language_changed: '实际语言变化', terminal_changed: '终点变化', inserted: '新增键', removed: '删除键', language_contract: '审阅语言契约变化'};

function reviewRow(row) {
  return [row.key, row.terminal ?? '—', row.language ?? '—', row.text ?? '—',
    row.fallback ? '回退至源语言' : '命中请求语言'];
}

function reviewResult(message, bad = false) {
  get('result').replaceChildren();
  status(get('message'), message, bad);
}

function reviewHeading(text, bad = false) {
  const heading = document.createElement('h3');
  heading.textContent = text;
  if (bad) heading.classList.add('bad');
  get('result').append(heading);
}

function reviewTable(headings, rows) {
  const table = document.createElement('table');
  const head = table.createTHead().insertRow();
  for (const title of headings) {
    const cell = document.createElement('th');
    cell.textContent = title;
    head.append(cell);
  }
  const body = table.createTBody();
  for (const values of rows) {
    const row = body.insertRow();
    for (const value of values) {
      const cell = document.createElement('td');
      cell.textContent = value === null || value === undefined ? '—' : String(value);
      row.append(cell);
    }
  }
  get('result').append(table);
}

function reviewState() {
  const node = get('reviewState');
  if (!reviewRecord) {
    node.textContent = '还没有审阅记录：先在上方接收并核验词包，再选定前缀与审阅语言开始。记录会落地到工位状态目录，也可导出交给另一个客户端。';
    node.classList.remove('bad');
    return;
  }
  const cursor = reviewRecord.cursor;
  const wire = reviewRecord.baseline && reviewRecord.baseline.wire_id ? reviewRecord.baseline.wire_id.slice(0, 12) : '—';
  node.textContent = `记录 ${reviewRecord.id} · 前缀「${reviewRecord.prefix || '（空）'}」· 审阅语言 ${reviewRecord.language} · 已确认 ${reviewRecord.confirmed.length} 键`
    + (cursor ? ` · 确认位置 ${cursor.last_key}` : ' · 尚未确认页') + ` · 基线字节身份 ${wire}`;
  node.classList.remove('bad');
}

function reviewRenderObservations(title, rows) {
  if (!rows || !rows.length) return;
  reviewHeading(title);
  reviewTable(['键', '终点', '实际语言', '实际显示文字', '回退'], rows.map(reviewRow));
}

async function reviewApiGet(path) {
  const response = await fetch(api + path);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw data.error || new Error(`请求失败（${response.status}）`);
  return data;
}

async function reviewGuard(action) {
  try {
    await action();
  } catch (error) {
    status(get('message'), errorText(error), true);
  }
}

function reviewRequireBundle() {
  if (!source) throw {code: 'input_spec'};
}

async function reviewStart() {
  reviewRequireBundle();
  const prefix = get('reviewPrefix').value;
  const language = get('reviewLanguage').value;
  const limit = Number(get('reviewLimit').value);
  if (!Number.isInteger(limit) || limit < 1 || limit > 200) throw {code: 'browse_options'};
  reviewResult('正在按前缀取首页并做实际查读…');
  const data = await call('review/start', {input: source, prefix, language, limit});
  reviewRecord = data.record;
  reviewState();
  reviewResult(`前缀「${prefix || '（空）'}」共 ${data.count} 个匹配键，本页 ${data.page.length} 个；核对无误后点“确认本页”。`);
  reviewRenderObservations(`首页（${data.page.length} 键）`, data.page);
  if (data.has_more) reviewHeading(`首页之后还有 ${data.count - data.page.length} 键。`);
}

async function reviewConfirm() {
  if (!reviewRecord) throw new Error('请先开始或导入一份审阅记录。');
  reviewRequireBundle();
  reviewResult('正在确认本页并从确认位置读取下一页…');
  const data = await call('review/confirm', {record: reviewRecord, input: source});
  reviewRecord = data.record;
  reviewState();
  reviewResult(`已确认 ${data.record.confirmed.length} 键，确认位置 ${data.cursor ? data.cursor.last_key : '—'}。`);
  reviewRenderObservations('本次确认页（实际查读证据已入记录）', data.confirmed_page);
  if (data.next_page && data.next_page.length) reviewRenderObservations('下一页（当前词包）', data.next_page);
  else reviewHeading('该前缀下已到末尾。');
}

async function reviewResume() {
  if (!reviewRecord) throw new Error('请先开始或导入一份审阅记录。');
  reviewRequireBundle();
  reviewResult('正在把全部已确认证据放到当前词包上重新查读，并核对已审区间…');
  const data = await call('review/resume', {record: reviewRecord, input: source});
  if (data.status === 'current') {
    reviewResult(`已审 ${data.verified.confirmed} 键的实际显示文字、实际语言与终点全部相同，从 ${data.cursor ? data.cursor.last_key : '起始'} 之后继续；新版剩余 ${data.next_page.length} 键。`, false);
    reviewRenderObservations(`新版剩余项目（自确认位置之后，${data.next_page.length} 键）`, data.next_page);
  } else {
    reviewResult(`已审范围存在插入、删除或实际查读变化：最早受影响键是 ${data.earliest_affected_key}，请从该键重新检查；记录位置未推进。`, true);
    reviewHeading(`最早受影响键：${data.earliest_affected_key}（${data.reason || 'review_changed'}）`, true);
    reviewTable(['键', '变化', '原因', '确认时 终点/语言/文字', '当前 终点/语言/文字'], data.changes.map(change => [
      change.key,
      reviewChangeLabels[change.kind] || change.kind,
      (change.reasons || []).map(reason => reviewReasonLabels[reason] || reason).join('、'),
      change.old ? `${change.old.terminal} / ${change.old.language} / ${change.old.text}` : '—',
      change.new ? `${change.new.terminal ?? '—'} / ${change.new.language ?? '—'} / ${change.new.text ?? '—'}` : '键已缺失',
    ]));
    reviewRenderObservations('从最早受影响键开始的复查页', data.restart_page);
  }
}

async function reviewVerify() {
  if (!reviewRecord) throw new Error('请先开始或导入一份审阅记录。');
  reviewResult('正在复核记录中的已确认内容…');
  const body = {record: reviewRecord};
  if (source) body.input = source;
  const data = await call('review/verify', body);
  reviewRecord = data.record;
  reviewState();
  if (!data.recheck) {
    reviewResult(`记录结构有效：已确认 ${data.confirmed} 键。在上方接收同一份词包后可逐条复核实际查读。`);
    reviewRenderObservations('记录中的已确认内容', reviewRecord.confirmed);
    return;
  }
  if (data.recheck.ok) {
    reviewResult(`复核通过：${data.recheck.matched}/${data.recheck.total} 条已确认证据与当前词包逐字一致（字节身份 ${data.recheck.wire_id.slice(0, 16)}…）。`);
    reviewRenderObservations('已确认内容（复核一致）', reviewRecord.confirmed);
  } else {
    reviewResult(`复核发现 ${data.recheck.mismatches.length} 条已确认内容与当前词包不一致。`, true);
    reviewTable(['键', '确认时', '当前实际查读'], data.recheck.mismatches.map(item => [
      item.key,
      `${item.expected.terminal} / ${item.expected.language} / ${item.expected.text}`,
      item.actual ? `${item.actual.terminal} / ${item.actual.language} / ${item.actual.text}` : '键缺失',
    ]));
  }
}

function reviewExport() {
  if (!reviewRecord) throw new Error('没有可导出的审阅记录。');
  const blob = new Blob([JSON.stringify(reviewRecord, null, 2)], {type: 'application/json'});
  save(blob, `review-record-${reviewRecord.id}.json`);
  status(get('message'), `审阅记录 ${reviewRecord.id} 已导出为 JSON，另一个客户端可导入后用同一份记录继续。`);
}

async function reviewImportFile(file) {
  const document = JSON.parse(await file.text());
  if (document.schema !== 'lexmortise.review-record/1' || !Array.isArray(document.confirmed)
      || typeof document.id !== 'string' || typeof document.prefix !== 'string') {
    throw {code: 'review_record'};
  }
  reviewRecord = document;
  reviewState();
  reviewResult(`已导入记录 ${document.id}：前缀「${document.prefix}」· 语言 ${document.language} · ${document.confirmed.length} 个已确认键。接收对应词包后可“复核”或“核对续读”。`);
  reviewRenderObservations('记录中的已确认内容', document.confirmed);
}

async function reviewLoadById() {
  const id = get('reviewRecordId').value.trim();
  if (!id) throw new Error('请输入记录号。');
  reviewResult(`正在从工位状态目录读取记录 ${id}…`);
  reviewRecord = await reviewApiGet('review/records/' + encodeURIComponent(id));
  reviewState();
  reviewResult(`已读取记录 ${reviewRecord.id}：${reviewRecord.confirmed.length} 个已确认键。`);
  reviewRenderObservations('记录中的已确认内容', reviewRecord.confirmed);
}

function initReview() {
  get('reviewStartBtn').addEventListener('click', () => reviewGuard(reviewStart));
  get('reviewConfirmBtn').addEventListener('click', () => reviewGuard(reviewConfirm));
  get('reviewResumeBtn').addEventListener('click', () => reviewGuard(reviewResume));
  get('reviewVerifyBtn').addEventListener('click', () => reviewGuard(reviewVerify));
  get('reviewExportBtn').addEventListener('click', () => reviewGuard(async () => reviewExport()));
  get('reviewLoadBtn').addEventListener('click', () => reviewGuard(reviewLoadById));
  get('reviewImport').addEventListener('change', event => {
    const file = event.target.files[0];
    if (file) reviewGuard(() => reviewImportFile(file));
    event.target.value = '';
  });
  reviewState();
}

async function start() {
  for (const wrapper of document.querySelectorAll('[data-packing]')) wrapper.append(get('packing').content.cloneNode(true));
  for (const form of document.querySelectorAll('form')) form.addEventListener('submit', operate);
  initReview();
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

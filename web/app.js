const api = '/lexmortise/api/';
const get = id => document.getElementById(id);
const names = {prefix_span:'块内前缀越界', seal_mismatch:'末尾完整性校验失败', alias_cycle:'别名成环', alias_missing:'别名目标缺失', requested_language:'词包未声明该语言', short_input:'字节未收齐', packing_options:'存储模式与版本不兼容', input_capacity:'输入超过 4 MiB', key_syntax:'术语键格式不正确', block_capacity:'块超出容量', block_count:'块数量超出容量', route_missing:'入口不存在', text_shape:'文案长度不在 1–1024 之间', text_character:'文案含控制字符', text_size:'文案超出 1024 字节', reverse_options:'反查选项不正确'};
let source = null;
let epoch = 0;
let actionId = 0;
let manifests = {};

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

function table(headings, rows) {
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
  return table;
}

function grid(headings, rows) {
  get('result').replaceChildren(table(headings, rows));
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
  } else if (op === 'reverse') {
    const total = data.groups.reduce((sum, group) => sum + group.endpoints.length, 0);
    const collisions = data.groups.filter(group => group.endpoints.length > 1).length;
    message = total ? `命中 ${total} 个终点，分 ${data.groups.length} 组${collisions ? `，其中 ${collisions} 组为同句碰撞` : ''}。` : '请求合法，没有命中的文案。';
    for (const group of data.groups) {
      const title = document.createElement('h3');
      title.textContent = group.fallback ? `实际语言 ${group.language} · 源语言回退` : `实际语言 ${group.language} · 实译`;
      get('result').append(title, table(['终点', '可命中的键', '词包原文'], group.endpoints.map(hit => [hit.terminal, hit.keys.join('、'), hit.text])));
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
    if (['lookup', 'csv', 'reverse'].includes(op)) data.language = form.get('language');
    if (op === 'lookup') data.key = form.get('key');
    if (op === 'reverse') {
      data.text = form.get('text');
      data.fallback = form.get('fallback') === '1';
    }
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
  get('sample').addEventListener('change', () => {
    get('upload').value = '';
    const editable = manifests[get('sample').value];
    if (editable) get('manifest').value = JSON.stringify(editable, null, 2);
    inspect();
  });
  get('upload').addEventListener('change', inspect);
  for (const tab of get('tabs').querySelectorAll('button')) tab.addEventListener('click', () => {
    for (const peer of get('tabs').querySelectorAll('button')) peer.setAttribute('aria-pressed', peer === tab);
    const views = tab.dataset.view === 'lookup' ? ['lookup', 'browse', 'trace'] : [tab.dataset.view];
    for (const panel of document.querySelectorAll('[data-panel]')) panel.hidden = !views.includes(panel.dataset.panel);
  });
  try {
    const catalogue = await call('examples');
    manifests = catalogue.manifests || {};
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

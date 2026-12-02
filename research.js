'use strict';
const byId = id => document.getElementById(id);
const {items, number, pair, crosses, replay, quoteHistory, quoteBasis} = window.QQQ_TOOLS;
const data = window.QQQ_RESEARCH_DATA || {};
const svgNS = 'http://www.w3.org/2000/svg';
const colors = ['#83e3ce', '#f0c987', '#a6bdff'];
const sources = {
  world: ['WorldPEratio', 'https://worldperatio.com/index/nasdaq-100/', '月度历史估算 P/E'],
  siblis: ['Siblis Research', 'https://siblisresearch.com/api/v1/NDX/pe-trailing?format=csv', '免费样本 · 整体 PE TTM'],
  archive: ['Chart in Motion', 'https://chartinmotion.com/markets/nasdaq-100-pe/', '调整后 PE TTM · 站内存档'],
};

function svgNode(tag, attributes, value) {
  const node = document.createElementNS(svgNS, tag);
  for (const [name, attribute] of Object.entries(attributes)) node.setAttribute(name, attribute);
  if (value !== undefined) node.textContent = value;
  return node;
}

function plot(svg, rows, lineCount) {
  svg.replaceChildren();
  const width = Math.max(310, Math.round(svg.clientWidth));
  const height = Math.round(svg.clientHeight) || 234;
  svg.setAttribute('viewBox', '0 0 ' + width + ' ' + height);
  if (!rows.length) {
    svg.append(svgNode('text', {x: 12, y: 32}, '暂无可用的同口径观测值'));
    return;
  }
  const values = rows.flatMap(row => row.slice(1, lineCount + 1));
  const span = Math.max(...values) - Math.min(...values) || 4;
  const min = Math.min(...values) - span * .06;
  const max = Math.max(...values) + span * .06;
  const startTime = Date.parse(rows[0][0]);
  const timeRange = Date.parse(rows.at(-1)[0]) - startTime || 1;
  const left = 56, right = width - 15, top = 10, bottom = height - 27;
  const x = stamp => rows.length === 1 ? (left + right) / 2 : left + (Date.parse(stamp) - startTime) / timeRange * (right - left);
  const y = value => bottom - (value - min) / (max - min) * (bottom - top);
  for (let index = 0; index <= 4; index++) {
    const level = min + (max - min) * index / 4;
    svg.append(svgNode('line', {x1: left, x2: right, y1: y(level), y2: y(level)}),
      svgNode('text', {x: 3, y: y(level) + 4}, level.toFixed(Math.abs(level) > 99 ? 0 : 1)));
  }
  for (let index = 0; index < lineCount; index++) {
    const points = rows.map(row => x(row[0]) + ',' + y(row[index + 1])).join(' ');
    const latest = rows.at(-1);
    svg.append(svgNode('polyline', {points, fill: 'none', stroke: colors[index], 'stroke-width': 2}),
      svgNode('circle', {cx: x(latest[0]), cy: y(latest[index + 1]), r: 3.5, fill: colors[index]}));
  }
  svg.append(svgNode('text', {x: left, y: height - 7}, rows[0][0]));
  if (rows.length > 1) svg.append(svgNode('text', {x: right, y: height - 7, 'text-anchor': 'end'}, rows.at(-1)[0]));
}

const marker = byId('valuation-point');
let activeRows = [];
function showPoint() {
  const row = activeRows[Number(marker.value)];
  if (!row) {
    byId('valuation-detail').textContent = '未取得可用估值。';
    return;
  }
  const [date, pe, price, priceDate] = row;
  const grouped = activeRows.filter(item => item[0] <= date);
  const message = Number.isFinite(price) ? ' · NDX 收盘 ' + number(price) + '（' + priceDate +
    '） · 隐含盈利 ' + number(price / pe) : '';
  byId('valuation-detail').textContent = date + ' · P/E ' + number(pe) + ' 倍' + message +
    (grouped.length < 12 ? ' · 选中日期前的样本较少' : '');
}

function showValuation() {
  const id = byId('source').value, years = Number(byId('window').value);
  const [label, url, description] = sources[id];
  byId('valuation-source').textContent = label + ' 原始来源';
  byId('valuation-source').href = url;
  const samples = id === 'archive' ? [...new Map((data.observedPE || []).concat(
    items.filter(r => r.valuationDate && Number.isFinite(r.trailingPE))
      .map(r => [r.valuationDate, r.trailingPE])
  ).map(row => [row[0], row])).values()].sort((a, b) => a[0].localeCompare(b[0]))
    .map(row => [...row, ...(data.archivePrices?.[row[0]] || [])]) : data[id] || [];
  const latest = samples.at(-1);
  const end = new Date((latest?.[0] || '2026-12-02') + 'T12:00:00Z');
  const cut = new Date(end);
  cut.setUTCFullYear(cut.getUTCFullYear() - years);
  const cutoff = cut.toISOString().slice(0, 10);
  const start = cutoff.slice(0, 7);
  activeRows = samples.filter(row => row[0].slice(0, 7) >= start);
  const enough = activeRows.length >= 24 && samples[0]?.[0].slice(0, 7) <= start;
  const position = enough ? activeRows.filter(row => row[1] < latest[1]).length / activeRows.length * 100 : null;
  byId('valuation-status').textContent = description + (latest ? ' · 最新 ' + latest[0] + ' · ' + number(latest[1]) +
    ' 倍 · ' + activeRows.length + ' 个样本 · ' + (enough ? '窗口分位约 ' + number(position, 1) + '%' :
      '历史样本不足，未计算 ' + years + ' 年分位') : ' · 数据未核实');
  marker.max = Math.max(0, activeRows.length - 1);
  marker.value = marker.max;
  marker.disabled = activeRows.length < 2;
  showPoint();
  plot(byId('valuation-chart'), activeRows, 1);
  const joined = activeRows.filter(row => Number.isFinite(row[2]));
  const base = joined[0];
  const normalized = joined.map(([stamp, pe, price]) => [
    stamp, 100 * price / base[2], 100 * (price / pe) / (base[2] / base[1]), 100 * pe / base[1]
  ]);
  plot(byId('drivers-chart'), normalized, 3);
}

const strategy = byId('backtest-form');
strategy.elements.end.value = quoteHistory.at(-1)?.[0] || '2026-12-01';
const money = value => value.toLocaleString('en-US', {style: 'currency', currency: 'USD'});
function showBacktest() {
  const raw = Object.fromEntries(new FormData(strategy));
  const values = {...raw, initial: Number(raw.initial), budget: Number(raw.budget), threshold: Number(raw.threshold)};
  const result = raw.start <= raw.end && replay(values);
  const summary = byId('replay-status'), body = byId('replay-results');
  body.replaceChildren();
  if (!result) {
    summary.textContent = '该区间没有可用收盘记录，请检查日期。';
    plot(byId('replay-chart'), [], 2);
    return;
  }
  const first = result.points[0][0], last = result.points.at(-1)[0];
  summary.textContent = first + ' 至 ' + last + ' · ' + result.coverage + ' 个收盘观测 · 使用已发布信号 ' +
    result.used + ' 次 · 收盘序列 ' + quoteBasis + ' · 两组总投入均为 ' + money(result.paid) +
    (result.coverage < 20 ? '。当前样本很短。' : '。');
  for (const [label, [value, cash, risk]] of [['固定定投',result.fixed], ['估值加权',result.tilted]]) {
    const row = body.insertRow();
    for (const entry of [label, money(value), money(cash), number(risk) + '%']) row.insertCell().textContent = entry;
  }
  plot(byId('replay-chart'), result.points, 2);
}
strategy.addEventListener('submit', event => {
  event.preventDefault();
  showBacktest();
});

const rulesStorage = 'qqq-alert-rules-v1';
const alertLabels = {pe5:'StockCheck 五年 PE 分位', ma200:'QQQ 距 MA200', rsi:'QQQ RSI(14)', rates:'10 年期美债'};
const descriptions = rule => alertLabels[rule.metric] + ' ' + (rule.direction === 'below' ? '跌破 ' : '升破 ') + rule.threshold;
function getRules() {
  try { return JSON.parse(localStorage.getItem(rulesStorage) || '[]'); } catch { return []; }
}
function saveRules(rules) {
  try { localStorage.setItem(rulesStorage, JSON.stringify(rules)); return true; }
  catch { byId('alert-status').textContent = '浏览器无法写入本机提醒设置。'; return false; }
}
function updateRules() {
  const list = byId('alert-list');
  list.replaceChildren();
  const rules = getRules();
  if (!rules.length) {
    const cell = list.insertRow().insertCell();
    cell.colSpan = 3;
    cell.textContent = '还没有提醒规则';
    return;
  }
  for (const rule of rules) {
    const latestReport = items.at(-1);
    const [current, previous] = pair(latestReport, rule.metric);
    const transition = previous && current[3] > previous[3] &&
      crosses(previous[2], current[2], rule.direction, rule.threshold);
    const row = list.insertRow();
    row.insertCell().textContent = descriptions(rule);
    row.insertCell().textContent = transition ? '发生穿越 · ' + current[3] :
      Number.isFinite(current[2]) ? '最新 ' + number(current[2]) + ' · ' + current[3] : '未取得可核实数据';
    const remove = document.createElement('button');
    remove.type = 'button';
    remove.textContent = '删除';
    remove.setAttribute('aria-label', '删除 ' + descriptions(rule));
    remove.addEventListener('click', () => {
      if (saveRules(getRules().filter(r => r.id !== rule.id))) updateRules();
    });
    row.insertCell().append(remove);
  }
}
byId('alert-form').addEventListener('submit', event => {
  event.preventDefault();
  const input = Object.fromEntries(new FormData(event.currentTarget));
  const threshold = Number(input.threshold);
  if ((input.metric === 'pe5' || input.metric === 'rsi') && threshold < 0) {
    byId('alert-status').textContent = '该指标的门槛应介于 0 和 100。';
    return;
  }
  const rule = {metric: input.metric, direction: input.direction, threshold,
    id: [input.metric,input.direction,threshold].join('-')};
  const existing = getRules();
  if (existing.some(item => item.id === rule.id)) {
    byId('alert-status').textContent = '该规则已存在。';
  } else if (saveRules(existing.concat(rule))) {
    byId('alert-status').textContent = '规则已保存在此设备。';
    updateRules();
  }
});
byId('copy-rules').addEventListener('click', async () => {
  const value = JSON.stringify(getRules().map(({metric,direction,threshold}) => ({metric,direction,threshold})),null,2);
  const field = byId('rule-export');
  field.value = value;
  field.hidden = false;
  field.select();
  try {
    await navigator.clipboard.writeText(value);
    byId('alert-status').textContent = '规则 JSON 已复制。';
  } catch {
    byId('alert-status').textContent = '请复制已选中的规则 JSON。';
  }
});
function onlineStatus() {
  const latest = items.at(-1);
  byId('offline-status').textContent = navigator.onLine ? '' : '离线浏览 · 已缓存报告 ' + (latest?.date || '日期未核实');
}
window.addEventListener('online', onlineStatus);
window.addEventListener('offline', onlineStatus);
byId('source').addEventListener('change', showValuation);
byId('window').addEventListener('change', showValuation);
marker.addEventListener('input', showPoint);
window.addEventListener('resize', () => {
  const index = marker.value;
  showValuation();
  marker.value = index;
  showPoint();
  showBacktest();
});
onlineStatus();
showValuation();
showBacktest();
updateRules();

if ('serviceWorker' in navigator && location.protocol === 'https:') {
  navigator.serviceWorker.ready.then(() => {
    byId('cache-status').textContent = '离线缓存已就绪。关闭网络后，仍可查看此前缓存的报告和研究页。';
  });
}

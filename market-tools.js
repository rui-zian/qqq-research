(() => {
  'use strict';
  const items = (window.QQQ_RESEARCH_DATA?.archiveSeed || []).concat(window.QQQ_REPORTS || [])
    .sort((a, b) => a.date.localeCompare(b.date));
  const number = (value, digits = 2) => Number.isFinite(value) ? value.toFixed(digits) : '未核实';
  const delta = (value, digits = 2) => (value > 0 ? '+' : '') + value.toFixed(digits);
  const percent = (value, prior) => (value / prior - 1) * 100;
  const basis = report => report.marketSource?.includes('stooq.com') ? 'Stooq' : 'Yahoo Finance';
  const quoteBasis = basis(items.filter(report => report.marketSource).at(-1) || {});
  const quoteHistory = [...new Map(items.filter(report => basis(report) === quoteBasis)
    .flatMap(r => r.series || [[r.marketDate, r.price]])
    .filter(([date, price]) => date && Number.isFinite(price) && price > 0)).entries()]
    .sort(([a], [b]) => a.localeCompare(b));
  const signals = items.filter(r => Number.isFinite(r.stockcheck?.peP?.[1]))
    .map(r => ({asOf: r.stockcheck.date, published: r.published || r.date, value: r.stockcheck.peP[1]}));

  function observations(report) {
    return [
      ['price', 'QQQ 收盘', report.price, report.marketDate, 'USD'],
      ['rsi', 'RSI(14)', report.rsi, report.marketDate, ''],
      ['ma200', '距 MA200', Number.isFinite(report.ma200) ? percent(report.price, report.ma200) : null, report.marketDate, '%'],
      ['ttm', '纳指 100 调整后 PE TTM', report.trailingPE, report.valuationDate, '倍'],
      ['pe5', 'StockCheck PE 五年分位', report.stockcheck?.peP?.[1], report.stockcheck?.date, '%'],
      ['rates', '10 年期美债', report.rates, report.rateDate, '%'],
      ['flow', 'QQQ 五日净申赎', report.flow?.[1], report.flowDate, '亿美元'],
    ];
  }

  function pair(report, field) {
    const latest = observations(report).find(row => row[0] === field);
    const earlier = items.filter(r => r.date < report.date).reverse();
    if (field === 'price' && latest[3]) {
      const prior = quoteHistory.filter(([date]) => date < latest[3]).at(-1);
      if (prior) return [latest, [field, latest[1], prior[1], prior[0], latest[4]]];
    }
    const candidates = earlier.map(r => observations(r).find(row => row[0] === field));
    const distinct = candidates.find(row => row[3] && row[3] < latest[3] && Number.isFinite(row[2]));
    const last = candidates.find(row => row[3] && Number.isFinite(row[2]));
    return [latest, last?.[3] === latest[3] ? last : distinct];
  }

  function crosses(previous, current, direction, threshold) {
    if (!Number.isFinite(previous) || !Number.isFinite(current)) return false;
    return direction === 'below' ? previous >= threshold && current < threshold :
      previous <= threshold && current > threshold;
  }

  function changeNote(current, prior) {
    if (!Number.isFinite(current[2])) return '本期未核实';
    if (!prior) return '待积累可比较的记录';
    if (current[3] === prior[3]) return '沿用同一观测日';
    if (current[3] < prior[3]) return '数据日期待复核';
    const d = current[2] - prior[2];
    if (current[0] === 'ma200' && crosses(prior[2], current[2], 'above', 0)) return '收盘重回 MA200 上方';
    if (current[0] === 'ma200' && crosses(prior[2], current[2], 'below', 0)) return '收盘跌至 MA200 下方';
    if (current[0] === 'price') return delta(percent(current[2], prior[2])) + '% · 较前一收盘';
    const unit = current[4] === '%' ? ' 个百分点' : current[4] ? ' ' + current[4] : '';
    return d === 0 ? '较可比上期持平' : delta(d) + unit + ' · 较 ' + prior[3];
  }

  function replay({start, end, initial, budget, cadence, threshold}, prices = quoteHistory, confirmed = signals) {
    const rows = prices.filter(([stamp]) => stamp >= start && stamp <= end);
    if (!rows.length) return null;
    let cashFixed = 0, cashTilt = 0, unitsFixed = 0, unitsTilt = 0;
    let unitFixed = 1, unitTilt = 1, highFixed = 1, highTilt = 1, ddFixed = 0, ddTilt = 0;
    let paid = initial, used = 0, lastPeriod, preceding;
    const points = [];
    for (const [stamp, price] of rows) {
      if (preceding) {
        const affix = (shares, cash) => {
          const before = shares * preceding + cash;
          return before ? (shares * price + cash) / before : 1;
        };
        unitFixed *= affix(unitsFixed, cashFixed);
        unitTilt *= affix(unitsTilt, cashTilt);
        highFixed = Math.max(highFixed, unitFixed);
        highTilt = Math.max(highTilt, unitTilt);
        ddFixed = Math.min(ddFixed, percent(unitFixed, highFixed));
        ddTilt = Math.min(ddTilt, percent(unitTilt, highTilt));
      } else {
        unitsFixed = unitsTilt = initial / price;
      }
      const when = new Date(stamp + 'T12:00:00Z');
      const day = when.getUTCDay();
      when.setUTCDate(when.getUTCDate() - (day + 6) % 7);
      const period = cadence === 'week' ? when.toISOString().slice(0, 10) : stamp.slice(0, 7);
      if (period !== lastPeriod) {
        const prior = confirmed.filter(s => s.published < stamp && s.asOf < stamp).at(-1);
        const age = prior ? (Date.parse(stamp) - Date.parse(prior.asOf)) / 86400000 : Infinity;
        const observed = prior && age <= 14;
        if (observed) used += 1;
        paid += budget;
        cashFixed += budget;
        cashTilt += budget;
        const invest = observed ? Math.min(cashTilt, budget * (prior.value < threshold ? 1.75 : 0.75)) : budget;
        unitsFixed += budget / price;
        unitsTilt += invest / price;
        cashFixed -= budget;
        cashTilt -= invest;
        lastPeriod = period;
      }
      preceding = price;
      points.push([stamp, unitsFixed * price + cashFixed, unitsTilt * price + cashTilt]);
    }
    return {points, paid, used, coverage: rows.length, fixed: [points.at(-1)[1], cashFixed, ddFixed],
      tilted: [points.at(-1)[2], cashTilt, ddTilt]};
  }

  window.QQQ_TOOLS = {items, number, delta, observations, pair, crosses, changeNote, quoteHistory, quoteBasis, replay};

  if (location.protocol === 'https:' && navigator.serviceWorker) {
    navigator.serviceWorker.register('./service-worker.js').catch(() => {});
  }
  const board = document.getElementById('daily-changes');
  if (!board) return;
  const requested = new URLSearchParams(location.search).get('date');
  const picked = window.QQQ_REPORTS?.find(r => r.date === requested) || window.QQQ_REPORTS?.[0];
  if (!picked) return;
  const tiles = document.createDocumentFragment();
  for (const [key] of observations(picked)) {
    const [current, previous] = pair(picked, key);
    const card = document.createElement('div');
    card.className = 'change-tile';
    const [label, value, details] = ['span', 'strong', 'small'].map(tag => document.createElement(tag));
    label.textContent = current[1];
    value.textContent = number(current[2]) + (Number.isFinite(current[2]) && current[4] ? ' ' + current[4] : '');
    details.textContent = changeNote(current, previous) + (current[3] ? ' · 数据日 ' + current[3] : '');
    card.append(label, value, details);
    tiles.append(card);
  }
  board.replaceChildren(tiles);
})();

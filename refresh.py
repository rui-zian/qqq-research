"""Build the portable site and refresh daily reports from public market sources."""
import argparse
import csv
import io
import json
import math
import re
import shutil
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta
from html.parser import HTMLParser
from pathlib import Path
from zoneinfo import ZoneInfo

from research_data import DATA, refresh_data

ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT / 'reports.json'
BEIJING = ZoneInfo('Asia/Shanghai')
EASTERN = ZoneInfo('America/New_York')
YAHOO = 'https://finance.yahoo.com/quote/QQQ/history/'
STOOQ = 'https://stooq.com/q/d/l/?s=qqq.us&i=d'
VALUATION = 'https://chartinmotion.com/markets/nasdaq-100-pe/'
STOCKCHECK = 'https://www.getstockcheck.com/en/index/NDX.GI/'
FLOW = 'https://www.privatewealthdaily.com/etf/QQQ?r=1m'
SIBLIS = 'https://siblisresearch.com/data/nasdaq-100-pe-ratio/'
MONTHS = {name: i for i, name in enumerate('Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(), 1)}
MONTHS.update({name: i for i, name in enumerate(
    'January February March April May June July August September October November December'.split(), 1)})


def get(url):
    request = urllib.request.Request(url, headers={'User-Agent': 'QQQ-Research-Dashboard/1.0', 'Accept': '*/*'})
    with urllib.request.urlopen(request, timeout=14) as response:
        raw = response.read(8_000_001)
    if len(raw) > 8_000_000:
        raise ValueError('source response exceeded read limit')
    return raw.decode('utf-8', errors='replace')


def csv_rows(data):
    return list(csv.DictReader(io.StringIO(data)))


class Document(HTMLParser):
    def __init__(self, source):
        super().__init__(convert_charrefs=True)
        self.words, self.rows, self.row, self.cell = [], [], None, None
        self.skipping = None
        self.feed(source)

    def handle_starttag(self, tag, _):
        if tag in ('script', 'style'):
            self.skipping = tag
        if tag == 'tr':
            self.row = []
        if tag in ('td', 'th') and self.row is not None:
            self.cell = []

    def handle_endtag(self, tag):
        if tag == self.skipping:
            self.skipping = None
        if tag in ('td', 'th') and self.cell is not None:
            self.row.append(' '.join(' '.join(self.cell).split()))
            self.cell = None
        if tag == 'tr' and self.row is not None:
            self.rows.append(self.row)
            self.row = None

    def handle_data(self, data):
        if self.skipping:
            return
        self.words.append(data)
        if self.cell is not None:
            self.cell.append(data)

    @property
    def text(self):
        return ' '.join(' '.join(self.words).split())


def yahoo_history():
    args = urllib.parse.urlencode({'range': '2y', 'interval': '1d', 'includePrePost': 'false'})
    obj = json.loads(get('https://query1.finance.yahoo.com/v8/finance/chart/QQQ?' + args))['chart']['result'][0]
    if obj['meta']['symbol'] != 'QQQ' or obj['meta']['currency'] != 'USD':
        raise ValueError('unexpected symbol or currency')
    quote = obj['indicators']['quote'][0]
    return [
        (datetime.fromtimestamp(ts, EASTERN).date(), close, volume)
        for ts, close, volume in zip(obj['timestamp'], quote['close'], quote['volume'], strict=True)
        if close is not None
    ]


def stooq_history():
    return [(date.fromisoformat(row['Date']), float(row['Close']), int(row['Volume']))
            for row in csv_rows(get(STOOQ)) if row.get('Date') and row.get('Close') and row.get('Volume')]


def pct(new, old):
    return (new / old - 1) * 100


def rsi14(values):
    changes = [right-left for left, right in zip(values, values[1:])]
    if len(changes) < 14:
        return None
    gain = sum(max(delta, 0) for delta in changes[:14]) / 14
    loss = sum(max(-delta, 0) for delta in changes[:14]) / 14
    for delta in changes[14:]:
        gain = (gain * 13 + max(delta, 0)) / 14
        loss = (loss * 13 + max(-delta, 0)) / 14
    return 100 - 100 / (1 + gain/loss) if loss else (100 if gain else 50)


def market_data(now, previous):
    ny = now.astimezone(EASTERN)
    minimum = date.fromisoformat(previous['marketDate']) if previous.get('marketDate') else date.min
    for provider, fetch in [(YAHOO, yahoo_history), (STOOQ, stooq_history)]:
        rows = attempt(provider, fetch)
        if not rows:
            continue
        rows = sorted({row[0]: row for row in rows if math.isfinite(row[1]) and row[1] > 0
                       and (row[0] < ny.date() or (row[0] == ny.date() and ny.time() >= time(16)))}.values())
        if len(rows) < 201 or rows[-1][0] < minimum or (ny.date() - rows[-1][0]).days > 7:
            continue
        prices = [row[1] for row in rows]
        d, price, volume = rows[-1]
        def calendar_ret(days):
            reference = next((v for day, v, _ in reversed(rows) if day <= d-timedelta(days=days)), None)
            return pct(price, reference) if reference else None
        volumes = [row[2] for row in rows[-21:-1]]
        volume_ratio = volume / (sum(volumes) / len(volumes)) if volume and all(volumes) else None
        return {'marketDate':d.isoformat(),'price':price,'change':pct(price,prices[-2]),
                'week':calendar_ret(7),'month':calendar_ret(30),'ma50':sum(prices[-50:])/50,
                'ma200':sum(prices[-200:])/200,'rsi':rsi14(prices),'volume':volume,'volumeRatio':volume_ratio,
                'drawdown':pct(price,max(prices[-252:])), 'marketSource':provider,
                'series':[[str(day),value] for day, value, _ in rows[-30:]]}
    return {key:previous[key] for key in ('marketDate','price','series') if key in previous}


def fred(code, today, yoy=False):
    url = 'https://fred.stlouisfed.org/series/' + code
    start = today - timedelta(days=550 if yoy else 65)
    args = urllib.parse.urlencode({'id':code,'cosd':start.isoformat()})
    rows = csv_rows(get('https://fred.stlouisfed.org/graph/fredgraph.csv?' + args))
    values = {}
    for row in rows:
        raw_date = row.get('observation_date') or row.get('DATE')
        value = row.get(code, '.')
        if raw_date and raw_date <= today.isoformat() and re.fullmatch(r'-?\d+(?:\.\d+)?', value):
            values[raw_date] = float(value)
    if not values:
        return None
    day = max(values)
    v = values[day]
    if yoy:
        prior = str(int(day[:4])-1) + day[4:]
        v = pct(v,values[prior]) if values.get(prior) else None
    return (v,day,url) if v is not None else None


def chart_valuation(today):
    txt = Document(get(VALUATION)).text
    found = re.search(r'(\d+(?:\.\d+)?)\s+PE ratio,\s+(\d{1,2})\s+([A-Za-z]+)\s+(\d{4})', txt)
    if not found:
        return None
    multiple,d,m,y = found.groups()
    stamp = date(int(y), MONTHS[m], int(d))
    if stamp > today:
        return None
    fwd = re.search(r'(\d+(?:\.\d+)?)\s+Forward PE,\s+' + re.escape(f'{d} {m} {y}'),txt)
    return {'trailingPE':float(multiple),'forwardPE':float(fwd[1]) if fwd else None,'valuationDate':str(stamp)}


def stockcheck(today):
    doc = Document(get(STOCKCHECK))
    found = re.search(r'As of (\d{4}-\d{2}-\d{2}), NASDAQ 100',doc.text,re.I)
    if not found or found[1] > today.isoformat():
        return None
    result = {'date':found[1]}
    for label in ('P/E','P/B'):
        row = next((r for r in doc.rows if len(r)==6 and r[0]==label and all(x.endswith('%') for x in r[2:])), None)
        if not row:
            return None
        prefix = 'pe' if label=='P/E' else 'pb'
        result[prefix] = float(row[1].rstrip('x'))
        result[prefix+'P'] = [float(cell.rstrip('%')) for cell in row[2:]]
    return result


def usd_billions(value):
    match = re.fullmatch(r'([−-]?)\$([\d.,]+)([BMK]?)', value.strip())
    if not match:
        raise ValueError('Unexpected series unit')
    sign, number, unit = match.groups()
    return (-1 if sign else 1)*float(number.replace(',',''))*{'B':1,'M':0.001,'K':0.000001,'':1e-9}[unit]


def fund_flows(today):
    doc = Document(get(FLOW))
    date_hint = re.search(r'Flows through ([A-Za-z]+) (\d{1,2}), (\d{4})',doc.text)
    if not date_hint:
        return None
    m,d,y = date_hint.groups()
    cutoff = date(int(y),MONTHS[m],int(d))
    if cutoff > today:
        return None
    rows = {}
    for row in doc.rows:
        if len(row) != 2:
            continue
        dt = re.fullmatch(r'([A-Za-z]+) (\d{1,2})',row[0])
        if not dt or dt[1] not in MONTHS:
            continue
        month = MONTHS[dt[1]]
        event = date(cutoff.year - (month > cutoff.month), month, int(dt[2]))
        if cutoff-timedelta(days=40) <= event <= cutoff:
            rows[event] = usd_billions(row[1])
    dates = sorted(rows)
    if not dates or dates[-1] != cutoff:
        return None
    flows = [round(sum(rows[d] for d in dates[-n:])*10,2) if len(dates)>=n else None for n in (1,5,20)]
    return {'flow':flows,'flowDate':cutoff.isoformat()}


def attempt(label, action):
    try:
        return action()
    except (OSError, ssl.SSLError, ValueError, KeyError, IndexError, TypeError) as exc:
        print(f'{label}: {type(exc).__name__}',file=sys.stderr)
        return None


def text_number(value, suffix='', digits=2):
    return f'{value:.{digits}f}{suffix}' if value is not None else '未核实'


def sign(value):
    return f'{value:+.2f}%' if value is not None else '未核实'


def linked(label, url):
    return f'[{label}]({url})'


def carry(prev,new,keys):
    values = {key:prev[key] for key in keys if key in prev}
    values.update(new or {})
    return values


def report(now, archive):
    p = archive[0]
    local = now.astimezone(BEIJING)
    today = local.date()
    with ThreadPoolExecutor(max_workers=8) as pool:
        tasks = {
            'market':pool.submit(market_data,now,p),
            'val':pool.submit(attempt,'PE TTM',lambda:chart_valuation(today)),
            'stock':pool.submit(attempt,'StockCheck',lambda:stockcheck(today)),
            'flow':pool.submit(attempt,'QQQ creation/redemption',lambda:fund_flows(today)),
        }
        for key,c,yoy in [('rates','DGS10',False),('vix','VIXCLS',False),('vxn','VXNCLS',False),
                          ('cpi','CPIAUCSL',True),('pce','PCEPILFE',True),
                          ('fedLow','DFEDTARL',False),('fedHigh','DFEDTARU',False)]:
            tasks[key] = pool.submit(attempt,c,lambda c=c,yoy=yoy:fred(c,today,yoy))
        s = {k:f.result() for k,f in tasks.items()}
    m = s['market'] or {}
    market_ok = 'marketSource' in m
    r = {'date':today.isoformat(),'updated':local.isoformat(timespec='seconds'),**m}
    r.update(carry(p,s['val'],('valuationDate','trailingPE','forwardPE')))
    r.update(carry(p,s['flow'],('flowDate','flow')))
    r['stockcheck'] = s['stock'] or p.get('stockcheck')
    for field in ('rates','vix','vxn','cpi','pce','fedLow','fedHigh'):
        key = 'rateDate' if field == 'rates' else field+'Date'
        item = s[field]
        r[field],r[key] = item[:2] if item else (p.get(field),p.get(key))

    market_date = r.get('marketDate','未核实')
    note = '最近已完成交易日。' if market_ok else '本次行情接口未取得有效数据。价格与图表沿用此前已核实日期，技术指标本期留空。'
    if market_ok and market_date == p.get('marketDate'):
        note = '对应最近已完成交易日，本期沿用同一场行情。'
    if market_ok:
        title = ('收盘低于两条均线' if r['price'] < min(r['ma50'],r['ma200']) else
                 '收盘高于两条均线' if r['price'] > max(r['ma50'],r['ma200']) else '收盘位于两条均线之间')
        summary = f"QQQ 收于 {r['price']:.2f} 美元，单日 {sign(r['change'])}，{title}。"
        trend = f"QQQ 收盘较 50 日均线 {sign(pct(r['price'],r['ma50']))}，较 200 日均线 {sign(pct(r['price'],r['ma200']))}。"
    else:
        title,summary,trend = '行情核验暂缺',note,'本次无法重算技术指标。'
    r['title'],r['summary'] = title,summary
    market_source = linked('QQQ 行情',r.get('marketSource',YAHOO))
    valuation_status = '本次已查询' if s['val'] else '本次接口不可用，沿用上一期可核实值'
    flow_status = '本次已查询' if s['flow'] else '本次接口不可用，沿用上一期可核实值'
    stock_status = '本次已查询' if s['stock'] else '本次接口不可用，沿用上一期可核实值'
    sc = r['stockcheck'] or {}
    flows = r.get('flow') or [None,None,None]
    def sourceseries(field,code,suffix='%'):
        key = 'rateDate' if field == 'rates' else field+'Date'
        freshness = '' if s[field] or r.get(field) is None else '（沿用）'
        return f'{text_number(r.get(field),suffix)} · {r.get(key) or "日期未核实"}{freshness} · '+linked('FRED','https://fred.stlouisfed.org/series/'+code)
    def metric(name,val,stamp,src):
        return f'| {name} | {val} | {stamp or "未核实"} | {src} |'
    rows = ['| 指标 | 最新可核实值 | 数据日 | 来源 |','|---|---|---|---|']
    rows += [
      metric('纳指 100 调整后 PE TTM／Forward PE',text_number(r.get('trailingPE'),' 倍',1)+'／'+text_number(r.get('forwardPE'),' 倍',1),r.get('valuationDate'),linked('Chart in Motion',VALUATION)),
      metric('同源未来 12 个月 EPS 修正','未核实',None,linked('估值模型',VALUATION)),
      metric('美国 10 年国债收益率',sourceseries('rates','DGS10'),r.get('rateDate'),'美国联储数据服务'),
      metric('QQQ MA50／MA200',text_number(r.get('ma50'),' 美元')+'／'+text_number(r.get('ma200'),' 美元'),market_date,market_source),
      metric('美国 CPI／核心 PCE 同比',sourceseries('cpi','CPIAUCSL')+'／'+sourceseries('pce','PCEPILFE'),r.get('cpiDate'),'季调指数及同月同比'),
      metric('QQQ RSI(14)',text_number(r.get('rsi'),digits=1),market_date,market_source),
      metric('VIX／VXN',sourceseries('vix','VIXCLS','')+'／'+sourceseries('vxn','VXNCLS',''),r.get('vixDate'),'Cboe 指标'),
      metric('Fed 利率目标区间',sourceseries('fedLow','DFEDTARL')+'–'+sourceseries('fedHigh','DFEDTARU'),r.get('fedLowDate'),linked('FOMC','https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm')),
      metric('纳指 100 成分股 MA50 广度','未核实',None,linked('广度参考','https://stockcurry.com/dashboard.php?index=Nasdaq100')),
      metric('QQQ 20 日量比／距 252 场收盘高点',text_number(r.get('volumeRatio'),' 倍')+'／'+sign(r.get('drawdown')),market_date,market_source),
    ]
    blocks = [
      '# 30 秒摘要',summary+' '+note,
      '# 1 资产概览',f"美股原生 Invesco QQQ 跟踪 Nasdaq-100。近 7 天 {sign(r.get('week'))}，近 30 天 {sign(r.get('month'))}。同日基金 PE TTM、官方 NAV 及折溢价未核实。 "+market_source+' · '+linked('基金资料','https://www.invesco.com/qqq-etf/en/about.html'),
      '# 2 看多逻辑',('两条均线的位置和 RSI 可用于观察趋势，需后续收盘、市场广度和盈利修正共同确认。' if market_ok else note),
      '# 3 看空风险',trend+' 长债利率上冲、盈利下修或大型持仓集中可加重回撤。若盈利下降 10% 且估值倍数下降 10%，两者相乘的情景跌幅为 19%。该例忽略汇率、费率和分红。',
      '# 4 新闻 市场情绪与资金流',
      f"QQQ 净申赎（近 1／5／20 个交易日）为 {'／'.join(text_number(v,' 亿美元') for v in flows)}，截止 {r.get('flowDate') or '未核实'}。{flow_status}。根据同一来源的逐日公布值加总，受原表舍入影响。 "+linked('逐日基金净流量',FLOW),
      '宏观和事件日期请查原始发布表。通胀刊期与行情日分开。 '+linked('BLS 经济日历','https://www.bls.gov/schedule/')+' · '+linked('BEA 经济日历','https://www.bea.gov/news/schedule')+' · '+linked('Fed 会议日历','https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm'),
      '# 5 技术面与关键投资指标','\n'.join(rows),
      '## 整体 PE TTM 与历史分位',
      f"{valuation_status}。Chart in Motion 按自由流通权重与过去四季调整后盈利计算。该序列同口径分位未核实。 "+linked('Chart in Motion',VALUATION)+' · '+linked('Siblis 同源长期分位',SIBLIS),
      '## StockCheck 历史估值分位',
      f"基准日 {sc.get('date','未核实')}。{stock_status}。第三方指数 PE 计算口径披露有限。 "+linked('StockCheck 原始分位表',STOCKCHECK),
    ]
    if sc.get('peP') and sc.get('pbP'):
        blocks.append('| 指标 | 数值 | 3 年 | 5 年 | 10 年 | 20 年 |\n|---|---|---|---|---|---|\n'+'\n'.join(
            f"| {label.upper()} | {text_number(sc.get(label),' 倍')} | "+' | '.join(text_number(v,'%') for v in sc[label+'P'])+' |'
            for label in ('pe','pb')))
    blocks += [
      '# 6 结论与策略观察',trend+' 观察长债利率、均线位置和下一次宏观发布。资金流数字依据基金创建与赎回记录。定投与加仓情景须考虑回撤能力、美元汇率及资金期限。',
      '# 数据核验',f"更新时间 {local:%Y-%m-%d %H:%M}（北京时间）。行情序列使用来源公布的收盘数据，技术指标基于同一序列计算。可核实的低频数据保留原日期。市场广度、当日同源 EPS 修正、基金 NAV 和基金自身 PE 如缺数据标记为未核实。",
    ]
    r['sections']=blocks
    return r


def build(archive, output):
    output.mkdir(parents=True,exist_ok=True)
    for filename in ('index.html','simulator.html','leverage.html','report-2026-11-29.html','qqq-report-2026-11-29.pdf',
                     'research.html','research.js','market-tools.js','research.css',
                     'manifest.webmanifest','service-worker.js','app-icon.png','app-icon-512.png'):
        shutil.copyfile(ROOT/filename,output/filename)
    payload = json.dumps(archive,ensure_ascii=False,allow_nan=False).replace('<','\\u003c').replace('\u2028','\\u2028').replace('\u2029','\\u2029')
    (output/'reports.js').write_text('window.QQQ_REPORTS = '+payload+';\n',encoding='utf-8')
    research = json.loads(DATA.read_text())
    research_payload = json.dumps(research,ensure_ascii=False,allow_nan=False).replace('<',chr(92)+'u003c')
    (output/'research-data.js').write_text('window.QQQ_RESEARCH_DATA = '+research_payload+';\n',encoding='utf-8')
    (output/'.nojekyll').touch()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--refresh',action='store_true')
    parser.add_argument('--build',type=Path)
    args = parser.parse_args()
    archive = json.loads(ARCHIVE.read_text())
    if not archive:
        raise ValueError('archive must contain its initial report')
    if args.refresh:
        now = datetime.now(BEIJING)
        if now.date().isoformat() >= archive[0]['date']:
            next_report = report(now,archive)
            old = next((item for item in archive if item['date']==next_report['date']),None)
            if old and (not next_report.get('marketSource') or not old.get('marketSource')):
                print('Keeping the verified same-date archive entry.')
            else:
                updates = [next_report]+[item for item in archive if item['date']!=next_report['date']]
                temporary = ARCHIVE.with_suffix('.tmp')
                temporary.write_text(json.dumps(updates,ensure_ascii=False,indent=2,allow_nan=False)+'\n')
                temporary.replace(ARCHIVE)
                archive = updates
        refresh_data(now.astimezone(EASTERN).date(), get, attempt)
    if args.build:
        build(archive,args.build.resolve())


if __name__=='__main__':
    main()

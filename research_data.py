"""Update the site-owned valuation snapshots from public sources."""
import csv
import io
import json
import re
from bisect import bisect_right
from datetime import date, datetime, timedelta
from pathlib import Path

WORLD = 'https://worldperatio.com/index/nasdaq-100/'
SIBLIS = 'https://siblisresearch.com/api/v1/NDX/pe-trailing?format=csv'
FRED = 'https://fred.stlouisfed.org/graph/fredgraph.csv?id=NASDAQ100&cosd='
DATA = Path(__file__).with_name('research-data.json')


def world_values(source, today):
    match = re.search(r'\bdetailPE_data\s*=\s*\[(.*?)\];', source, re.S)
    if not match:
        raise ValueError('WorldPEratio series is unavailable')
    rows = []
    for year, month, day, value in re.findall(
        r'\[Date\.UTC\((\d{4}),\s*(\d{1,2}),\s*(\d{1,2})\),\s*(\d+(?:\.\d+)?)\]', match[1]
    ):
        stamp = date(int(year), int(month)+1, int(day))
        if today-timedelta(days=3660) <= stamp <= today and float(value)>0:
            rows.append([str(stamp),float(value)])
    if len(rows)<24:
        raise ValueError('WorldPEratio series is incomplete')
    return rows


def siblis_values(source, today):
    return [[row['trading_day (EOD)'],float(row['pe_trailing'])]
            for row in csv.DictReader(io.StringIO(source))
            if row['ticker']=='NDX' and date.fromisoformat(row['trading_day (EOD)']) <= today]


def ndx_prices(source):
    return {row.get('observation_date',row.get('DATE')):float(row['NASDAQ100'])
            for row in csv.DictReader(io.StringIO(source))
            if re.fullmatch(r'\d+(?:\.\d+)?', row.get('NASDAQ100',''))}


def pair_prices(rows, quotes):
    dates = sorted(quotes)
    paired = []
    for stamp, multiple, *_ in rows:
        index = bisect_right(dates,stamp)-1
        if index>=0 and (date.fromisoformat(stamp)-date.fromisoformat(dates[index])).days<=4:
            day = dates[index]
            paired.append([stamp,multiple,quotes[day],day])
        else:
            paired.append([stamp,multiple])
    return paired


def refresh_data(today, get, attempt):
    data = json.loads(DATA.read_text())
    quotes = attempt('FRED NASDAQ100', lambda: ndx_prices(get(FRED+str(today-timedelta(days=3665)))))
    for label, url, parse in [('world',WORLD,world_values),('siblis',SIBLIS,siblis_values)]:
        result = attempt(label, lambda url=url, parse=parse: parse(get(url),today))
        existing = data[label]
        if result and (not existing or max(row[0] for row in result)>=max(row[0] for row in existing)):
            if quotes:
                data[label] = pair_prices(result,quotes)
            else:
                old = {row[0]:row[2:] for row in existing}
                data[label] = [[*row,*old.get(row[0],[])] for row in result]
    if quotes:
        report_dates = {report.get('valuationDate') for report in json.loads(DATA.with_name('reports.json').read_text())}
        report_dates.update(row[0] for row in data.get('observedPE', []))
        data['archivePrices'].update({stamp:[quotes[stamp],stamp] for stamp in report_dates if stamp in quotes})
    save_data(data)


def save_data(data):
    temporary = DATA.with_suffix('.tmp')
    temporary.write_text(json.dumps(data, ensure_ascii=False, separators=(',',':'))+'\n')
    temporary.replace(DATA)

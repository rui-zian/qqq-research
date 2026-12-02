"""Send an optional threshold-crossing digest using private GitHub Actions secrets."""
import json
import math
import os
import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

URL = 'https://rui-zian.github.io/qqq-research/research.html#alerts'
LABELS = {'pe5': 'StockCheck 五年 PE 分位', 'ma200': 'QQQ 距 MA200', 'rsi': 'QQQ RSI(14)', 'rates': '10 年期美债'}
ROOT = Path(__file__).resolve().parent


def observation(report, metric):
    if metric == 'pe5':
        stock = report.get('stockcheck') or {}
        percentiles = stock.get('peP') or []
        return stock.get('date'), percentiles[1] if len(percentiles)>1 else None
    if metric == 'rates':
        return report.get('rateDate'), report.get('rates')
    if metric == 'rsi':
        return report.get('marketDate'), report.get('rsi')
    price, average = report.get('price'), report.get('ma200')
    return report.get('marketDate'), (price/average-1)*100 if price is not None and average else None


def crossings(reports, rules):
    latest, *past = reports
    results, seen = [], set()
    for rule in rules:
        metric, direction, threshold = rule['metric'],rule['direction'],rule['threshold']
        key = (metric,direction,threshold)
        if key in seen:
            continue
        seen.add(key)
        stamp, value = observation(latest,metric)
        earlier = [observation(report,metric) for report in past]
        prior = next(((old_date, old) for old_date,old in earlier if old_date and old is not None),None)
        if not stamp or value is None or not prior or prior[0]>=stamp:
            continue
        old = prior[1]
        crossing = old>=threshold>value if direction=='below' else old<=threshold<value
        if crossing:
            action = '跌破' if direction=='below' else '升破'
            results.append(f'{LABELS[metric]} {action} {threshold:g}（{prior[0]} {old:.2f} → {stamp} {value:.2f}）')
    return results


def main():
    env = os.environ
    names = ('QQQ_ALERT_RULES','QQQ_EMAIL_SMTP_USER','QQQ_EMAIL_SMTP_PASSWORD','QQQ_EMAIL_TO')
    if not all(env.get(name) for name in names):
        print('QQQ email alerts are disabled. Complete the four repository secrets to enable them.')
        return
    try:
        rules = json.loads(env[names[0]])
        if not isinstance(rules,list) or len(rules)>50:
            raise ValueError()
        for rule in rules:
            limit = rule['threshold']
            if rule['metric'] not in LABELS or rule['direction'] not in ('below','above') or not math.isfinite(limit) or not -100<=limit<=100:
                raise ValueError()
    except (KeyError, TypeError, ValueError):
        raise SystemExit('QQQ email rule configuration is invalid.') from None
    reports = json.loads((ROOT/'reports.json').read_text())
    reports += json.loads((ROOT/'research-data.json').read_text()).get('archiveSeed',[])
    reports.sort(key=lambda report: report['date'],reverse=True)
    events = crossings(reports,rules)
    if not events:
        print('No QQQ threshold crossings to deliver.')
        return
    note = EmailMessage()
    note['From'] = env[names[1]]
    note['To'] = env[names[3]]
    note['Subject'] = 'QQQ 指标提醒 · '+reports[0]['date']
    note.set_content('\n'.join([*events,'','数据与规则：'+URL]))
    try:
        with smtplib.SMTP_SSL('smtp.gmail.com',465,timeout=20,context=ssl.create_default_context()) as smtp:
            smtp.login(env[names[1]],env[names[2]])
            refused = smtp.send_message(note)
            if refused:
                raise smtplib.SMTPRecipientsRefused(refused)
    except (OSError,smtplib.SMTPException):
        raise SystemExit('QQQ alert email delivery failed. Verify the Gmail app password and recipient settings.') from None
    print('QQQ threshold-crossing digest sent.')


if __name__=='__main__':
    main()

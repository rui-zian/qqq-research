# QQQ 研究工作台

网站用普通浏览器访问，页面和行情更新均无 ChatGPT 依赖。内容以原生 Invesco QQQ 为核心。纳斯达克 100 估值与 QQQ 基金估值采用各自口径。

## 本地运行

运行 `python3 refresh.py --build site`，打开 `site/index.html`。网页、现有报告、历史 PDF、定投模拟和杠杆对照可离线使用。离线数据截止到下载时的版本。

要从公开数据源尝试更新，联网运行 `python3 refresh.py --refresh --build site`。脚本会按北京时间日期保存快照。行情抓取失败时，保留原行情的日期，并在新一期标注技术指标未核实。宏观、资金流与估值各有独立日期。

## 自动发布

仓库的 Pages source 选 GitHub Actions。工作流在北京时间每天 08:00 触发，GitHub 可能延迟启动。Actions 中也可手动运行并选择是否更新数据。归档保存在 reports.json。行情使用 Yahoo Finance 或 Stooq，宏观及波动率读取 FRED，估值和资金流采用相应公开数据页。综合正文为固定规则生成，缺少可验证数据时会标记，网站内显示逐项来源与日期。


## 研究图表和回放

研究页有 3、5、10 年估值窗口。WorldPEratio 的历史月度 P/E、Siblis Research 官方公开接口的 TTM 样本、以及站内 Chart in Motion 调整后 TTM 存档分别显示。NDX 价格来自 FRED 的 NASDAQ100 序列。隐含盈利等于用于对照的 NDX 收盘除以对应估值。数据日期、样本数及覆盖不足均公开标注。

估值定投对照只使用交易日前已入档的信号，因而可用样本会随日报增加。当前历史回放起点为 2026 年 11 月末。两种策略每期投入预算相同，估值策略的买入额受可用现金限制。

## 邮件提醒

网站可以直接保存和查看本机规则。要在网页关闭后通过电子邮件收到门槛提醒，在 [GitHub Actions Secrets](https://github.com/rui-zian/qqq-research/settings/secrets/actions) 建立四个仓库 Secrets。

| Secret | 内容 |
| --- | --- |
| QQQ_ALERT_RULES | 研究页点击「复制规则 JSON」得到的内容 |
| QQQ_EMAIL_SMTP_USER | 用于发信的 Gmail 地址 |
| QQQ_EMAIL_SMTP_PASSWORD | 发信账号的 [Google 应用专用密码](https://support.google.com/accounts/answer/185833) |
| QQQ_EMAIL_TO | 接收提醒的邮箱 |

GitHub 任务只在新的日报写入且指标跨过阈值时发送提醒。发送失败会在任务日志中报告，网页仍可发布。设置完成前网页本机提醒可用，邮件保持关闭。

## iPhone

用 Safari 打开首页，从分享菜单选「加入主画面」。主屏幕版首次也要联网打开，以缓存看板和数据。离线可读先前的缓存报告。

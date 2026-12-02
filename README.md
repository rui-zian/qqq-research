# QQQ 研究工作台

网站用普通浏览器访问，页面和行情更新均无 ChatGPT 依赖。内容以原生 Invesco QQQ 为核心。纳斯达克 100 估值与 QQQ 基金估值采用各自口径。

## 本地运行

运行 `python3 refresh.py --build site`，打开 `site/index.html`。网页、现有报告、历史 PDF、定投模拟和杠杆对照可离线使用。离线数据截止到下载时的版本。

要从公开数据源尝试更新，联网运行 `python3 refresh.py --refresh --build site`。脚本会按北京时间日期保存快照。行情抓取失败时，保留原行情的日期，并在新一期标注技术指标未核实。宏观、资金流与估值各有独立日期。

## 自动发布

仓库的 Pages source 选 GitHub Actions。工作流在北京时间每天 08:00 触发，GitHub 可能延迟启动。Actions 中也可手动运行并选择是否更新数据。归档保存在 reports.json。行情使用 Yahoo Finance 或 Stooq，宏观及波动率读取 FRED，估值和资金流采用相应公开数据页。综合正文为固定规则生成，缺少可验证数据时会标记，网站内显示逐项来源与日期。

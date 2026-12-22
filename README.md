# QQ Chat Report

在本机分析 QQ 群聊记录，并把它做成可以离线分享的群聊回顾。

- **分析工作台**：从一个高峰、一个梗或一段记忆出发，下钻到原文。包含热力图与月历、成员画像、互动网络、热词与新词、事件回放、媒体与表情、全文检索、两时段对比。
- **回顾工坊**：选主题、排模块、预览、冻结，导出单文件 HTML、静态站 ZIP、PNG 海报和关系网 PNG。
- **可选 AI**：默认关闭。开启后，每次发送前都能看到脱敏后的实际请求，确认后才会发出。

所有数据保存在本机。不接入 QQ 客户端，不采集消息，只读取你已经导出的文件。

## 支持的输入

[qq-chat-exporter](https://github.com/shuakami/qq-chat-exporter)（下文简称 QCE）导出的**群聊** JSON：

- 分片目录：`manifest.json` 加 `chunks/*.jsonl`，可带 `resources/`
- 单个 `.json` 文件

私聊、临时会话、TXT 和其他软件的记录会被拒绝。

## 快速开始

需要 Python 3.11 以上、Node.js 和 pnpm。

```bash
python3 -m venv backend/.venv
```

```bash
backend/.venv/bin/pip install -e "backend[dev]"
```

```bash
pnpm --dir frontend install
```

```bash
npm --prefix frontend run build
```

最后一步会生成离线报告的模板，导出 HTML 和 ZIP 时要用到。

然后在两个终端里分别启动后端和前端：

```bash
cd backend && .venv/bin/python -m app.main
```

```bash
npm --prefix frontend/apps/workbench run dev
```

打开 <http://127.0.0.1:5173>，在“导入与数据集”里填入导出目录或文件的路径。

## 文档

| 文档 | 内容 |
| --- | --- |
| [使用指南](docs/使用指南.md) | 导入、分析、对比、制作回顾、使用 AI |
| [系统架构](docs/系统架构.md) | 数据流、分层、存储、检索、缓存、接口 |
| [指标口径](docs/指标口径.md) | 每个数字怎么算、分母是什么、缺数据怎么办 |
| [隐私与安全](docs/隐私与安全.md) | 哪些数据会保存、会分享、会发送 |
| [开发指南](docs/开发指南.md) | 目录、分层规则、测试、质检、提交要求 |
| [决策记录](docs/adr/) | 算法参数与关键设计的依据 |

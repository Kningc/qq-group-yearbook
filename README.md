# QQ Group Yearbook

**QQ 群年鉴**：在本机分析 QQ 群聊记录，做成可以离线分享的群聊回顾。

- **分析工作台**：从一个高峰、一个梗或一段记忆出发，下钻到原文。包含热力图与月历、成员画像、互动网络、热词与新词、事件回放、媒体与表情、全文检索、两时段对比。
- **回顾工坊**：选主题、排模块、预览、冻结，导出单文件 HTML、静态站 ZIP、PNG 海报和关系网 PNG。
- **可选 AI**：默认关闭。每个群授权一次，内容脱敏后发到你自己填写的模型服务，发送过的都能查看。

![回顾工坊，图中为合成数据](docs/images/studio.png)

所有数据保存在本机。不接入 QQ 客户端，不采集消息，只读取你已经导出的文件。

## 支持的输入

[qq-chat-exporter](https://github.com/shuakami/qq-chat-exporter)（下文简称 QCE）导出的**群聊** JSON：

- 分片目录：`manifest.json` 加 `chunks/*.jsonl`，可带 `resources/`
- 单个 `.json` 文件

私聊、临时会话、TXT 和其他软件的记录会被拒绝。

## 快速开始

需要 Python 3.11 以上、Node.js 22 以上和 [pnpm](https://pnpm.io/zh/installation)。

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
npm --prefix frontend run dev
```

打开 <http://127.0.0.1:5173>，在“导入与数据集”里点“浏览”，选中导出目录或文件。

## 数据与隐私

- 后端只监听 `127.0.0.1`，数据保存在启动目录下的 `data/`。
- 解析时就丢弃好友备注，不写入数据库。
- 分享文件不含账号和内部编号，隐藏的成员会改为匿名代号。

导出的报告仍可能含有群友的昵称和原话，分享前请自己通读一遍，并征得对方同意。

## 文档

| 文档 | 内容 |
| --- | --- |
| [使用指南](docs/使用指南.md) | 导入、分析、对比、制作回顾、使用 AI |
| [系统架构](docs/系统架构.md) | 数据流、分层、存储、检索、缓存、接口 |
| [指标口径](docs/指标口径.md) | 每个数字怎么算、分母是什么、缺数据怎么办 |
| [隐私与安全](docs/隐私与安全.md) | 哪些数据会保存、会分享、会发送 |
| [开发指南](docs/开发指南.md) | 目录、分层规则、测试、质检、提交要求 |
| [决策记录](docs/adr/) | 算法参数与关键设计的依据 |

## 开发

```bash
backend/.venv/bin/python scripts/check.py
```

一条命令跑完静态检查、测试和构建。浏览器测试、分层规则和常见改动见[开发指南](docs/开发指南.md)。

## 声明

本项目是非官方工具，与腾讯、QQ 和 qq-chat-exporter 没有隶属关系。

## 许可证

[MIT](LICENSE)

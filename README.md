# Péliane · Hermes Agent Companion Pack

[![License](https://img.shields.io/badge/License-Apache_2.0-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-macOS_%2B_Hermes_Agent-lightgrey.svg)](docs/系统架构.md)
[![Dashboard](https://img.shields.io/badge/Dashboard-2.0.0_Offline_SingleFile-emerald.svg)](docs/前端2.0迭代计划.md)

面向 **macOS + Hermes Agent** 的本地长期陪伴与个人助手扩展套件：集成本地离线 **记忆体系 2.0（实体图谱 + 双时态 + ONNX 语义检索）**、**12 维圆形人物成长与表达状态**、**多通道安全投递（桌面聊天窗 / SnowLuma QQ / 飞书）**，以及零开放端口的 **Swift 原生桌面管理台 & Live3D VRM 悬浮桌宠**。

> 成长手记 2.0 正式版（`~/Applications/Peliane Growth.app`） · [版本日志](CHANGELOG.md) · [系统架构与维护](docs/系统架构.md) · [前端 2.0 迭代计划](docs/前端2.0迭代计划.md)

---

## 核心特性

- **记忆体系 2.0（纯本地 SQLite + 离线 ONNX）**：支持 `人物 / 项目 / 组织 / 地点` 实体档案与别名消歧、双时态事实版本与防复活账本、夜间情景巩固与本地 `bge-small-zh-v1.5` 毫秒级语义召回。
- **动态人格与成长体系**：12 维圆形人物表达状态（左 6 正向 + 右 6 自动回落张力）、自然对话节奏与提问冷却、自主阅读与观点演化、可追溯与一键撤回的表达试调。
- **Dashboard 2.0 & Live3D 悬浮桌宠**：Vite + React 19 + Tailwind CSS v4 编译为单一离线 HTML，由 macOS 原生 `WKWebView` + `NSPanel` 透明桌宠驱动，通过常驻 `NDJSON-over-stdio` 通信（**零开放 TCP 端口**）；支持 `.vrm` 模型热替换、`.vrma` 全身动作库、Push-to-Talk 本地语音识别与双频段口型同步。
- **多通道与最小权限安全**：桌面聊天窗与 QQ 私聊共享 `【换条】` 分泡、连发攒句合并与仿人类打字节奏；所有外部渠道执行主号哈希四插件一致性校验，严格隔离隐私与文件系统写入权限。

---

## 快速开始（Quick Start）

### 1. 环境准备
- **必需**：macOS（Apple Silicon 推荐）、[Hermes Agent](https://github.com/)（`>= 1.0.3`）、Node.js `>= 20`（仅构建前端时需要）、Xcode Command Line Tools（`swiftc`）
- **运行数据隔离**：所有用户数据库、记忆与配置默认保存在 `~/.hermes/`，与本代码仓库完全物理隔离。

### 2. 配置环境变量
复制示例配置按需覆盖本机路径或可选服务：

```zsh
cp .env.example .env
# 按需编辑 HERMES_HOME、HERMES_APP_PAYLOAD、PELIANE_TTS_API 等变量
```

### 3. 测试与构建

```zsh
# 运行完整本机测试与 5 个 Hermes 插件校验（221+ 用例）
make test

# 仅运行离线 Python 单元测试（无需安装 Hermes）
make test-offline

# 构建 Dashboard 2.0 离线单文件前端
make build-web

# 编译并签名原生 macOS 预览包（输出到 /tmp/Peliane Growth Preview.app）
make preview-app

# 隐私与路径自检（确保无硬编码本机路径或密钥）
make check-privacy
```

---

## 可选模块与优雅降级

| 模块 | 默认接入方式 | 未启用时的行为 |
|---|---|---|
| **桌面管理台 & 桌宠** | `~/Applications/Peliane Growth.app` | 核心组件；未放置自定义 `peliane.vrm` 时自动加载内置/示例模型与程序化动作 |
| **本地 TTS 语音播报** | `PELIANE_TTS_API`（默认 `127.0.0.1:9880` GPT-SoVITS） | 留空或服务未启动时自动静默降级为纯文字分泡 |
| **个人 QQ 通道** | `integrations/onebot/snowluma/`（Colima 回环 `127.0.0.1:3001`） | 未启动时不影响桌面聊天窗与本地定时成长 |
| **Apple 日历只读助手** | `make build-calendar` → `~/.hermes/helpers/PelianeCalendar.app` | 未安装时日历视图仅展示记忆待办、互动记录与提醒 |
| **本地 ONNX 向量检索** | `~/.hermes/models/` 下放置量化版 `bge-small-zh-v1.5` | 未安装时自动回退至关键词 + 实体关系召回 |

---

## 目录结构

```text
├── plugins/               # 5 个 Hermes 核心插件（记忆 / 成长 / 主动联系 / 表达 / 双脑路由）
├── dashboard/             # macOS Swift 原生壳（main.swift）、stdio 桥接层（bridge.py）与 React 前端 2.0（web/）
├── integrations/onebot/   # SnowLuma 最小权限转发容器与 QQ 分泡/打字节奏投递逻辑
├── calendar/              # macOS EventKit 只读日历助手源码
├── shared/                # 公共主号校验（owner.py）与语气/提问冷却模块（tone.py）
├── config/                # 角色设定、人格基线与 RSS 阅读源模板
├── scripts/               # 每日成长、主动巡检、插件校验与发布/回退工具
├── tests/                 # 单元测试、集成回归与合成基线夹具
├── docs/                  # 现行架构、接入方案、2.0 迭代计划与验收文档
```

---

## 日常使用与文档导航

[系统架构与维护](docs/系统架构.md) · [个人 QQ 接入方案](docs/个人QQ接入方案.md) · [人格与成长](docs/人格与成长.md) · [记忆系统](docs/记忆系统.md) · [主动联系](docs/主动联系.md) · [版本管理与资源清单](docs/版本管理与资源清单.md) · [记忆体系重塑计划](docs/记忆体系重塑计划.md) · [验收清单](docs/验收清单.md)

| 想做什么 | 从这里开始 |
|---|---|
| 她眼中的我 | 成长手记 → 她眼中的我，或发送「我的画像」「画像帮助」 |
| 调整表达 | 「查看性格调整」「以后讲课先举例」「撤销上次性格调整」 |
| 了解成长 | 打开 Péliane 成长手记（`~/Applications/Peliane Growth.app`），或发送「成长总览」 |
| 暂停自动学习 | 「暂停成长」暂停自动偏好学习、互动标记、反思和阅读。「恢复成长」保留各单项的开关 |
| [社区观察](docs/社区观察.md) | 成长手记 → 社区观察，或发送「社区状态」「社区观察」「社区依据#1」「暂停社区」 |
| 实验与技能 | 成长手记 → 实验与技能，或发送「社区周报」「实验记录」「觅游观察」「技能候选」 |
| 查看自主探索 | 「阅读目标」「观点演化」「观点依据」「每周校准」「成长用量」 |
| 管理私人记忆 | 「记忆帮助」「记忆列表」。跨端用同一个【项目名】前缀 |
| 自主分享 | 「分享候选」「联系反馈」「展开分享#1」。按实际编号查看或撤回反馈 |
| 查看提醒 | 成长手记 → 主动联系、打扰偏好、联系记录。会话可用「主动联系状态」「查看主动预演」「事务状态」 |

---

## 开源参考与许可

本项目采用 [Apache License 2.0](LICENSE) 开源许可，完整第三方声明见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)：

- **[momori777/Artemis](https://github.com/momori777/Artemis)**（Apache 2.0）：桌宠等待期接话（Backchanneling）、分段 TTS 播放队列、Web Audio API 双频段（RMS + 高频共振峰）实时口型同步与本地 GPT-SoVITS HTTP 对接思路参考自该项目。
- **[pixiv/three-vrm](https://github.com/pixiv/three-vrm)**（MIT）：Live3D 舞台采用 `@pixiv/three-vrm` 与 `@pixiv/three-vrm-animation` 驱动 VRM 0.x/1.0 渲染、BlendShape 映射与 `.vrma` 全身动作。
- 前端 2.0 交互设计亦参考了 `Mai-with-u/MaiBot-Dashboard`、`AstrBotDevs/AstrBot`、`OpenTech-Lab/openmemory` 与 `moeru-ai/airi`。

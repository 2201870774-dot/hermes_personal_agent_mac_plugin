# Péliane 成长手记 更新日志

## 2026-12-18 版本 2.0.0（前端 2.0：F1–F3 落地）

### 新增与重构
- **路线 B 离线工程底座（F1）**：新增 `dashboard/web/`（Vite + React 19 + Tailwind CSS v4 + `vite-plugin-singlefile`），打包产出单一离线 HTML（`360 KiB`，零外网 CDN、零运行时 Node 依赖），由 `dashboard/build.sh` 自动编译并打入 `Peliane Growth.app`，运行期保持原生 Swift `WKWebView` + 常驻 `NDJSON-over-stdio`（零开放 TCP 端口）。
- **6 大高内聚工作区（F2）**：融合 `MaiBot-Dashboard` 现代卡片与明暗主题、`Cherry Studio` 极简左侧栏、`AstrBot` 四平行通道状态墙与 `AIRI` 陪伴状态感，整合为：
  1. **近况工作台**（含 `AvatarStagePort` Live2D/3D 预留舞台插槽）
  2. **记忆与图谱**（OpenMemory 时间线 / 思维树大纲 / Obsidian 离线 SVG 关系图谱三视图切换）
  3. **消息与通道**（SnowLuma QQ / 飞书 / Hermes / 桌面聊天窗四平行渠道墙 + Apple 日历状态 + 主动联系/打扰偏好/联系记录）
  4. **互动与画像**（互动与试调 + 她眼中的我）
  5. **探索与成长**（阅读与观点 + 社区观察 + 实验与技能）
  6. **系统与存储**（模块开关 + 用量表 + 本地插件库/水位健康面板）
- **两大预留扩展端口**：落地 `AvatarStagePort`（F5 Live2D/3D 桌宠）与 `DesktopChatPort`（F4 平行本地主聊天窗抽屉）标准契约。
- **后端数据扩展（F3）**：`dashboard/bridge.py` 扩展 `memory_snapshot`（返回 `relations`、`links`、`superseded` 双时态旧值与 `episodes`）及 `system_health` 详情，同时保持默认请求与冻结基线测试 100% 兼容。
- **计划书归档**：同步保存至 `docs/前端2.0迭代计划.md`。
- **桌面聊天窗停靠与暗色首帧优化**：将 `DesktopChatPort` 迁移至左侧任务栏下侧常驻停靠，范围切换移至顶栏；同步初始化暗色模式消除首帧闪烁。
- **自然分泡、连发攒句与仿人类打字节奏（QQ + 桌面聊天窗 / 桌宠统一）**：
  - **入站连发攒句合并（`InboundCoalescer` + 前端防抖队列）**：QQ 私聊在 `adapter.py` 入站分发前新增滑动防抖窗（首条 `2.2s` / 续期 `1.8s` / 硬上限 `6.0s`），自动将短时间连发的多条文本与图片/语音合体为一个上下文交由模型一次理解；`/approve`、`/deny`、`/stop` 及紧急消息 0ms 直通；桌面聊天窗与桌宠文字输入同步启用 `1.8s` 防抖合并（语音 Push-to-Talk 保持即时发送）；
  - **首泡缓冲自动扣减联动**：入站攒句记录首批到达时间戳并透传至出站 `deliver()`，模型推理与攒句合计耗时超过 `2.5s` 时首泡缓冲自动收敛至 `0.3s–0.45s`，避免双倍等待；
  - **安全闲聊自动分泡（`peliane_delivery.py` → `smart_bubbles`）**：保留显式 `【换条】` 最高优先级；对不含 `【换条】` 的纯闲聊短消息（≤160 字，无代码块、Markdown 列表/标题/表格、URL、路径或审批指令），自动按换行、双空格或全角空格拆分为最多 4 条短气泡，代码/列表/长文等正事排版完整保留；
  - **仿人类打字与回复延迟（`typing_delay` + 12 维语速联动）**：QQ 投递按首泡缓冲 + 气泡间字数节奏（`0.6s–3.2s` ± 15% 抖动）分段发送，并随 `agent_profile.json` 倦意/活跃度微调语速；审批/代码/长文自动豁免首泡等待；
  - **桌面端逐泡弹出与「正在输入…」微动效**：新增 `dashboard/web/src/utils/typingPacing.js`，`DesktopChatPort` 与 `PetModeView`（非语音播报态）在多气泡回复时按相同字数节奏逐条弹出并显示「正在输入…」。
- **日常对话节奏优化（抑制连续提问）**：
  - **`SOUL.md` 留白与克制提问准则**：明确日常闲聊默认以接住细节、顺聊看法或轻感叹自然收尾，好奇与关心多用轻猜测、联想和小观察表达，避免采访式连问与问卷式二选一，正事/排错缺信息时保持精准提问，并同步更新 `agent_profile.json` 内核指纹；
  - **`peliane-growth` 提问冷却器（Question Cooldown）**：在 `_tone.py` 与 `__init__.py`（`post_llm_call` / `pre_llm_call`）按会话跟踪助手连续发问轮数（自动忽略 URL 参数问号），上一轮发问后在闲聊态注入轻量 `[节奏提示]` 冷却（正事/排错自动豁免），陈述回复后自动清零；
  - **好奇心/分享欲表达重绑定**：更新 `agent_profile.py` 维度说明与默认协作特质，引导高好奇心/分享欲转化为视角观察与联想而非提高提问频率。
- **F5-5 全身像 Live3D 舞台、无级缩放与 `.vrma` 全身动作管线**：
  - **纯全身构图与 `360×640` 透明悬浮画布**：移除半身模式，`VrmStageCanvas.jsx` 改为基于 `THREE.Box3` 的自动全身构图并配柔和脚底接触阴影；`PetPanel` 升级为 `360×640` 透明悬浮窗，支持 **20%–150% 滚轮无级缩放**，顶部胶囊实时显示比例并保留一键复位 **100%** 快捷档；
  - **主面板可展开全身工作室预览**：`AvatarStagePort.jsx` 改为全身立绘框，支持点击展开至 `288×440` 大视口并开启 **360° 拖拽环绕观察**，同步支持 `.vrma` 动作下拉切换；
  - **`.vrma` 动作库热插拔与全身程序化动作兜底**：引入 `@pixiv/three-vrm-animation`（离线打包），`bridge.py` 新增 `~/.hermes/assets/avatar/animations/*.vrma` 自动发现与 `vrma_load` 安全加载（严格 basename 校验与 20 MiB 上限），支持 `AnimationMixer` 0.35s CrossFade 平滑过渡；未放入 `.vrma` 时自动启用带呼吸、重心微晃、手部摆动与 12 维姿态调制的全身程序化动作；
  - **大动作防越界三层保护**：在 `VrmStageCanvas.jsx` 内置 ① **根位移软限幅**（限制 `hips` 水平漂移在 `±0.16m` 内，防止跑步/大步走出画布）、② **极端骨骼动态自动拉镜**（每帧投影头顶与双手到 NDC 空间，超 `0.86` 安全边界时平滑自动后退机位，最高 `1.45×`，动作回落后自动复位）与 ③ **18% 构图留白 + 20%–150% 手动无级缩放**。
- **F5-4 桌宠实时语音交谈 + 双频段真实口型 + 等待期接话（Backchannel）**：
  - **本机 Push-to-Talk 语音识别（方案 A）**：`dashboard/main.swift` 集成 macOS 原生 `AVAudioEngine` + `SFSpeechRecognizer (zh-CN)` 本地离线语音识别（`build.sh` 补齐麦克风与语音识别权限描述），在 `PetModeView` 中支持点按麦克风实时出字、再点发送并自动打断当前播报；
  - **Perlica TTS 分段播报 + 等待期接话缓存**：`dashboard/bridge.py` 直连本机 `127.0.0.1:9880` Perlica GPT-SoVITS 接口（语速随 12 维 `倦意/活跃` 微调），支持 `【换条】` 气泡分段队列播报与随时打断；新增 `pet_backchannel` 本地短音频缓存，在模型思考 450ms 后零延迟播放自然接话且不污染历史上下文；
  - **Web Audio API 双频段真实口型同步**：新增 `dashboard/web/src/audio/lipSyncPlayer.js`，每帧分析全频段 RMS（`aa`）与 >2kHz 高频能量（`ih`/`ou`）实时驱动 VRM 嘴型；
  - **参考致谢**：等待期接话（Backchanneling）、分段 TTS 播放队列与 Web Audio 双频段口型算法明确参考自开源项目 [momori777/Artemis](https://github.com/momori777/Artemis)（`openclaw_based_ai_girlfriend`，Apache 2.0 协议）。
- **F5-3 桌宠交互打磨与主动轻提醒融合**：
  - **主动桌面轻提醒**（`bridge.py` → `pet_poll` / `pet_whisper_dismiss`）：桌宠直连 `peliane-contact` 分享候选、今日关注与本机轻提醒队列，严格遵守夜间静默与手动静默规则，点「知道了」持久化去重，零新增端口；
  - **触碰反馈与滚轮缩放**（`VrmStageCanvas.jsx` + `PetModeView.jsx`）：接入 Three.js `Raycaster` 识别点击头部/身体，触发 1.8 秒微表情与点头/侧倾动作并弹出贴合当前 12 维状态的自然短气泡；支持滚轮平滑缩放模型景深；
  - **边缘吸附与点击穿透**（`main.swift`）：拖动桌宠靠近屏幕左/右/下边缘自动吸附；悬停胶囊新增「点击穿透」开关（菜单 `⌘T` 随时恢复交互），日常挂机不遮挡底层操作。
- **F5-2 原生透明悬浮桌宠窗口（Swift `NSPanel`）**：
  - `dashboard/main.swift` 新增无边框透明悬浮 `PetPanel`（支持背景拖动、置顶/取消置顶、全桌面空间跟随、自动记忆尺寸切换，并与主窗口共享同一个常驻 `BridgeDaemon`，零新增进程与端口；主窗口关闭时若桌宠仍在运行则保持后台常驻）；
  - 新增 `PetModeView.jsx`：透明背景悬浮展示 3D VRM 模型与 12 维圆形人物微动，悬停呼出极简控制胶囊（快捷对话 / 置顶 / 返回主面板 / 隐藏），展开快捷对话气泡直连 F4 桌面通道（克隆 QQ 分泡与转述规则）；
  - 主面板首页新增「悬浮桌宠」一键入口，macOS 顶部菜单新增 `⌘P` 呼出/隐藏桌宠与 `⌘M` 唤回主窗快捷键。
- **F5-1 Live3D VRM 舞台与热替换接口**：
  - 前端接入 `three` + `@pixiv/three-vrm`（全量离线打包进 `.app`，零外部 CDN），新增 `VrmStageCanvas.jsx` 挂载至首页 `AvatarStagePort`，支持 VRM 0.x/1.0 自动构图、12 维圆形人物状态到面部 BlendShape 的实时映射、程序化呼吸/自然眨眼/鼠标视线跟随/对话口型同步，以及 `静默 / 30fps / 60fps` 三档续航控制与切后台自动暂停渲染；
  - 后端 `dashboard/bridge.py` 与 `main.swift`（升级为 O(N) 管道读取）新增 `~/.hermes/assets/avatar/` 模型自动发现、`avatar_load` 离线 base64 加载（零 TCP 端口）与「替换模型」一键打开目录；已预置标准 `sample_vrm1.vrm` 跑通舞台，后续放入 `peliane.vrm` 即可自动优先热替换。
- **Agent 角色动态档案与 12 维圆形人物表达状态（左 6 正向 / 右 6 张力）**：
  - 新增 `peliane-growth/agent_profile.py`（持久化于 `~/.hermes/plugin-data/peliane-growth/agent_profile.json`，`0600` 权限，Agent 自主读写免审批 + GUI 即时编辑），支持一键同步 `SOUL.md` 内核指纹，彻底解决「设定已变化」卡死；
  - 首页「表达状态」升级为对称 **6+6 双列渐变条**：左列 6 正向（`活跃/亲切/耐心/专注` 4 基准 + `好奇心/分享欲`）、右列 6 负面张力（`倦意/较真/低落/顾虑/小不满与无奈/享乐欲`，4 小时半衰期自动回落、工作态退让），支持滑块校准与一键复位；
  - 顶部 `AvatarStagePort` 展示「今日小记」，「角色资料卡」弹窗升级为可编辑动态档案。
- **技术方向决策与社区调研记录（未来可选实现）**：
  - **AI 动作生成（未来可选）**：评估了 NVIDIA `Kimodo`（0.28B 动作扩散模型）与 `ARDY`（实时自回归骨骼生成）对 F5 3D 动作驱动的参考价值；考虑到 Mac Apple Silicon 本地扩散延迟与 CUDA 生态约束，**当前阶段暂不嵌入**，标注为 F5 后期可选扩展（未来可作为离线 `.vrma` 动作生产线或外接独显实时骨骼驱动源接入 `AvatarStagePort`）。
  - **F5 桌宠与 Live3D 后续演进参考（社区最佳实践调研）**：
    1. **标准 `.vrma` 动作库与混合**（参考 `pixiv/three-vrm`、`semperai/amica`）：引入 `@pixiv/three-vrm-animation` 加载 `~/.hermes/assets/avatar/animations/*.vrma`（含 Mixamo 骨骼重定向），结合 12 维圆形人物状态用 `AnimationMixer` 平滑过渡；
    2. **真实音频驱动音素级口型同步**（参考 `vlapky/three-vrm-lip-sync`、`pixiv/ChatVRM`）：通过 `AudioWorklet` + MFCC 元音分类对接本机 Perlica TTS 音频流，精准驱动 `aa/ih/ou/ee/oh` 嘴型；
    3. **桌宠交互体验打磨（推荐第一优先）**（参考 `KADHIRAVANEG/DesktopCompanion`、`moeru-ai/airi`、`ARPAHLS/avatar`）：实现透明区域鼠标点击穿透（Click-through）、屏幕边缘吸附、滚轮缩放模型，以及 Three.js `Raycaster` 点击模型（头/身）触碰反馈 + SpringBone 物理惯性；
    4. **桌宠语音对话与打断（后期可选）**（参考 `Open-LLM-VTuber`、`semperai/amica`）：结合本机 STT + Perlica TTS 扩展语音陪伴与打断能力；
    5. **后续迭代备选清单（参考 `momori777/openclaw_based_ai_girlfriend` / `Artemis` 调研）**：
       - **桌宠直连 `peliane-contact` 桌面轻提醒**：将悬浮桌宠注册为主动联系的本机气泡出口，人在电脑前时优先桌面轻声提醒、减少手机 QQ 打扰，统一遵守静默时段与额度偏好；
       - **本地多模态动态资源调度**：对本地 GGUF / TTS / 未来 STT 等重型推理服务引入按需拉起与空闲自动卸载，保护 Mac 统一内存与续航；
       - **一键个人档案包导出/导入**：将 `agent_profile.json` + `user_profile.json` + `peliane.vrm` + 音色配置打包为可迁移档案包，实现换机或重装一键无损还原。
- **用户画像资料卡与双列倾向参数（类角色资料卡）**：
  - 新增 `peliane-growth/profile_card.py`（存放在 `~/.hermes/plugin-data/peliane-growth/user_profile.json`，`0600` 权限），支持 Agent 自主读写（无需审批弹窗）与用户在 GUI 内随时直接编辑保存；
  - 「互动与画像 → 她眼中的我」升级为左侧 **8 维双列渐变倾向参数条**（亲近度/信任感/分享欲/愉悦度 + 专注投入/探索欲/松弛感/疲惫压力，编辑态自动切换滑块）+ 右侧 **用户资料卡** + 底部结构化外貌/偏好/备注卡片，原领域画像折叠保留在下方。
- **日历与日程侧边栏板块（类 Google Calendar）**：
  - `dashboard/bridge.py` 新增 `calendar_snapshot()`，聚合四大本地数据源：Apple 日历只读活动（`PelianeCalendar.app`，60 秒缓存）、Memory 2.0 生效待办、值得记录的互动（夜间情景/成长反思/互动标记）及用户提醒与跟进关注（`cron/jobs.json` 过滤内部巡检心跳 + `peliane-contact` 关注项）。
  - 新增 `CalendarView.jsx` 并挂载至左侧导航栏「日历与日程」，支持 **月视图 / 周视图 / 日程流** 切换、四色图层过滤与右侧当日详情面板。
- **F4 桌面主聊天窗接入（克隆 QQ 消息规则）**：
  - `dashboard/bridge.py` 接入 `hermes chat --oneshot --format stream-json --continue peliane-desktop-YYYY-MM-DD --source gui`，复用上海时区 03:00 日切与 QQ 同款安全工具集（`web,vision,tts,file,cronjob,clarify,todo,skills,image_gen`）；
  - 完整复用 `peliane_delivery.py` 的 QQ 呈现规则：`【换条】` 分泡、Hermes 诊断提示静默过滤、以及无 emoji 的 Flash 语境审批转述与自然状态回执；
  - `dashboard/main.swift` 支持 75s 对话超时，`DesktopChatPort.jsx` 启用常驻输入框、回车发送、IME 组合态保护与今日会话气泡持久化。
- **Hermes 消息与权限三层规则修复（F4 前置）**：
  - 层 1：`peliane-memory/__init__.py` 阻断对话中对 `SOUL.md`、`config.yaml`、`USER.md`、`AGENTS.md` 的直接写入（仍允许只读），引导模型走个人记忆体系；
  - 层 2：`~/.hermes/config.yaml` 配置 `platform_toolsets`（`onebot` / `feishu` 移除 `terminal`/`code_execution`/`computer_use`/`desktop_ui`/`browser`，保留识图、语音、文件读取、搜索与原生提醒）；
  - 层 3（策略 B）：`peliane_delivery.py` 自动将 Hermes 英文审批弹窗与确认回执转译为简洁中文，保留 `/approve` 与 `/deny` 远程审批能力。

### 验收与发布
- 2026-12-18 19:57（上海时间）全量单元测试 **209/209 通过（`OK`）**。
- 已安装 `~/Applications/Peliane Growth.app`（`2.0.0`），WKWebView `--smoke` 全 6 工作区冒烟与零孤儿进程检查通过；旧版应用快照保留在 `~/.hermes/backups/dashboard-2.0-pre-*`。

---

## 2026-12-18 版本 1.2.0（SnowLuma QQ 闭环 · 记忆 2.0 · 存储加固 · 前端整合）

### 1. SnowLuma 个人 QQ 通道闭环与多模态验证
- 升级 `onebot_forwarder.py` 与 `onebot-platform/adapter.py`：支持本人最小权限范围的引用消息（`get_msg` 跨联系人过滤）、图片/表情识图（`get_image`）、语音 STT 与 Perlica TTS（`get_record`）、私聊文件接收（`get_file` / `get_private_file_url`）及防外泄校验（`upload_private_file`），修复 `adapter.py` 变量遮蔽问题。
- 配置 Colima + 双容器开机自启（`local.peliane.colima.plist` + `ensure_runtime.sh`），完成实机文本、`【换条】` 分泡、记忆写入、引用回复、识图、语音、PDF 接收、Q06 授权主动联系及 4 小时稳定性验证。
- 脱敏同步至 `integrations/onebot/snowluma/` 并更新 `peliane-contact/transport.py`、`scripts/peliane_tick.py` 与验收文档。

### 2. 记忆体系 2.0（M1–M4）重塑与部署
- **M1 实体与人脉图谱**：新增 `peliane-memory/entities.py`，支持 `人物 / 项目 / 组织 / 地点` 四类实体档案、别名绑定、同名 `qualifier` 消歧、1-hop 关系召回、精确主题/实体切点与 `guard.entity_revoked` 防复活账本。
- **M2 本地离线 ONNX 语义检索与双时态**：引入量化版 `bge-small-zh-v1.5` ONNX（`23 MiB`，零联网，查询延迟 `1.1–2.1 ms`），新增 `peliane-memory/vectors.py` 与 `notes` 双时态字段（`status=0/1/2`、`valid_from/valid_to/superseded_by`、`confidence`、`hit_count`）。
- **M3 夜间巩固**：新增 `episodes` 情景索引表与 `status=0` 候选池（14 天过期），接入 `peliane-growth/qq_day.py` 每日归档同步。
- **M4 面板集成**：`dashboard/bridge.py` 切换 QQ 状态至 SnowLuma `relay/status.json`，`dashboard/index.html` 新增「记忆与人脉」页面。

### 3. 存储与缓存长期防溢出加固（盲区 1–5）
- **盲区 1（Memory 2.0 表封顶）**：`store.tidy()` 限制 `status=2` 历史旧值（每标题最多 3 版且 180 天过期，更正时同步清除旧向量）、`episodes` 180 天滚动、`guard.seen` 保留 200 条、`guard.topic_cuts` 365 天/500 条封顶；`guard.revoked` 与 `guard.entity_revoked` 永久保留。
- **盲区 2（僵尸待办与向量封顶）**：90 天未确认 `待办` 自动压缩并降级为 `stage=1`（排序让位但按标题仍可召回，可 `恢复记忆`）；`vectors.search_similar()` 强制 `LIMIT 2000` 扫描上限。
- **盲区 3（数据库与日记归档）**：新增 `peliane-growth/storage.py` 并挂入每日 03:00 `peliane_learn.py`：5 个插件 SQLite 执行 `wal_checkpoint(TRUNCATE)` 与条件 `VACUUM`（`>2 MiB` 且空闲页 `>25%`）；90 天前 `qq-days/*.md` 原子打包为季度 `archive/YYYY-Q*.tar.gz`；只读监控宿主 `state.db` 与 `agent.log` 水位。
- **盲区 4（SnowLuma NTQQ 白名单清理）**：`storage.maintain_snowluma_cache()` 仅清理白名单日志/缓存/媒体目录中超过 14 天的文件，硬编码保护 `Login/msf/mmkv/Cookies/nt_db/Emoji/global/machine-id`，并监控 QQ 目录（`>2 GiB`）与 Colima 虚拟盘（`>75%`）水位。
- **盲区 5（静态缓存回收）**：清理 `~/.hermes/cache/uv`（`1.0 GiB`）、已导入镜像的 `SnowLuma-v2.4.2-docker-arm64.tar`（`691 MiB`，保留校验元数据）及 34 个早期中间备份，共释放约 `1.71 GiB`。

### 4. 桌面前端应用整合与通信层优化（Phase 1–2 + Phase 3 数据层）
- **应用入口 3 合 1**：移除冗余 `~/Applications/Peliane Growth Preview.app`（`build.sh` 预览模式改输出至 `/tmp/`）；将 `PelianeCalendar.app` 迁出 `~/Applications/` 至 `~/.hermes/helpers/PelianeCalendar.app`（保持 TCC `authorized` 授权稳定），更新 `peliane-contact/calendars.py` 优先路径。
- **常驻 stdio 通信重构**：`dashboard/main.swift` 与 `dashboard/bridge.py` 升级为单子进程常驻 NDJSON-over-stdio（`--daemon`），保持零开放 TCP 端口的同时消除每次点击的 Python 冷启动延迟，增加 8 秒超时自动重启与退出零孤儿进程清理。
- **分片拉取与系统健康数据层**：`bridge.py` 支持可选 `section` 分片查询与 60 秒缓存的 `system_health`（日历 Helper 状态、插件库体积、水位告警），完全兼容既有 11 页布局与冻结基线测试。
- **待后续推进**：前端功能区 11→6 页重构与独立页面整合按计划留待下一轮进行。

### 验证与发布
- 2026-12-18 19:33（上海时间）全量单元测试 **209/209 通过（`OK`）**。
- 已重建并安装正式应用 `~/Applications/Peliane Growth.app`，WKWebView `--smoke` 自动化冒烟与零孤儿进程检查通过；关键变更前快照保留在 `~/.hermes/backups/`。

---

## 2026-12-17 版本 1.1.0（构建 2）

### 从第二阶段预览版整合
- 角色档案与她的近况
- 四维表达
- 可追溯的阅读与试调
- 十页分组
- 版本不符时隐藏旧摘要

### 第三阶段新增
- 按需显示分享候选
- 联系状态与 QQ 心跳提示
- 模块异常独立显示
- 依据跳转及返回
- 全局与项目隔离

### 状态与范围
候选尚未发送，本机预演不外发，接口回执不能证明已读。QQ 区分心跳过期、平板离线和桥接断开。保留飞书与 QQ 原渠道，未修改人格、模型与投递策略。第四阶段行为试验未开展。

### 正式发布

2026-12-17 14:31（上海时间）已更新正式应用（`~/Applications/Peliane Growth.app`）。独立预览包保留。192 项单元测试、4 项集成检查、5 个插件校验通过。两轮本机灰度及发布后复验均未见 13 张受检业务表变化。上一构建已备份，已在副本验证回退。

[发布验收与回退步骤](docs/角色面板/1.1.0/README.md) · 本版日志由 DSH 起草，发布结果由维护者补录。

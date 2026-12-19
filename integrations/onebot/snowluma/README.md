# SnowLuma 个人 QQ 通路（OneBot 11 回环转发与最小权限隔离）

本目录保存佩丽卡个人 QQ 账号经由 SnowLuma v2.4.2（Linux ARM64 Docker）接入 Hermes 的脱敏源码、配置模板与自愈脚本。**不含任何密钥、令牌、账号数字标识、聊天记录或记忆正文。**

## 组件清单

- [compose.yaml](compose.yaml)：SnowLuma v2.4.2 主容器编排（Colima `linux/arm64`，保留默认 `seccomp` + `CAP_SYS_PTRACE`，仅回环发布 `127.0.0.1:5099` 管理台与 `127.0.0.1:6081` noVNC，不直接暴露容器内 `3000/3001`）。
- [compose.forwarder.yaml](compose.forwarder.yaml)：独立回环转发容器 `peliane-onebot-forwarder`，仅发布 `127.0.0.1:3001`（同端口承载 HTTP 与正向 WebSocket），只读挂载 2 键 `runtime/relay.env` 与独立 `runtime/binding/account.sha256`，不挂载完整 `~/.hermes/.env`。
- [onebot_forwarder.py](onebot_forwarder.py)：最小权限 OneBot 11 转发与审计层：
  - **入站**：仅放行绑定主号的 `message_type=private` + `sub_type=friend`（无 `group_id`），校验机器人 `self_id` SHA-256 摘要、`sender.user_id` 一致性、防自回环、180 秒时间偏差及 `message_id` 去重；仅向携带 `X-Peliane-Inbox: Jiemin` 的 Hermes 适配器广播事件，定时任务短连接不旁收私聊。
  - **受限读动作**：无参状态只读（`get_status`、`get_login_info`、`get_version_info`）；`get_msg` 对上游返回做主号私聊双向归属后置校验（跨联系人/群消息一律 `403`）；`get_image`、`get_record`、`get_file`、`get_private_file_url` 仅允许解析主号私聊已登记的媒体标识。
  - **受限写动作**：`send_private_msg`、`send_msg`、`send_private_forward_msg`、`upload_private_file`、`set_input_status` 均锁定唯一主号目标，发送前实时 `preflight` 校验在线与机器人身份，并阻断 `file://` 或容器内本地路径外泄。
- [prepare_binding.py](prepare_binding.py)：本机初始化脚本，从 `~/.hermes/.env` 仅提取 `ONEBOT_ACCESS_TOKEN` 与 `ONEBOT_ALLOWED_USERS` 生成 `0600` 的 `runtime/relay.env`，并写入独立 `runtime/binding/account.sha256`。
- [ensure_runtime.sh](ensure_runtime.sh)：供 `~/Library/LaunchAgents/local.peliane.colima.plist` 调用的幂等守护脚本（登录自启与每 300 秒巡检自愈 Colima 及双容器，`--no-recreate` 保留登录态）。
- [adapter_snowluma.diff](adapter_snowluma.diff)：Hermes `onebot-platform/adapter.py` 的绑定校验、离线抑制及 SnowLuma `get_record`（Base64 WAV）、`get_image`、`get_private_file_url`（`file_hash`）兼容补丁。

## 部署与恢复要点

1. 本机运行目录位于 `~/.local/share/peliane-snowluma`（权限 `0700`），持久化数据位于 `persist/{data,config,local-share}`。
2. 执行 `python3 prepare_binding.py` 生成 `runtime/relay.env` 与 `runtime/binding/account.sha256`。
3. 启动主容器与转发容器：
   ```bash
   docker compose -f compose.yaml up -d
   docker compose -f compose.forwarder.yaml up -d
   ```
4. **Linux QQ 自动登录设置**：首次在 `http://127.0.0.1:6081/vnc.html` 登录佩丽卡 QQ 后，需在 QQ 登录框或「设置 → 登录设置」中开启**「启动QQ时自动登录」**，否则容器重启后 Linux NTQQ 会停留在快速登录确认窗（此时转发器 `status.json` 自动置 `online=false`，主动联系安全静默暂停，不会误关 `live` 模式）。
5. 核对 `~/.hermes/plugin-data/onebot-platform/relay/status.json` 中 `online`、`good`、`bot_identity_ok`、`main_bound`、`upstream_connected`、`hermes_connected` 均为 `true`。

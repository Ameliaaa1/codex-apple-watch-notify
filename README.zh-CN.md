# Codex Apple Watch 完成通知

在 iPhone 和 Apple Watch 上接收简单的 Codex 任务状态提醒。v0.2.1 会在一轮
响应结束时通知你；长时间未收到结束信号时提示你检查并决定是否重跑；当你在
同一会话继续发送消息时，自动勾选上一条提醒。项目只使用苹果“提醒事项”和
iCloud，不需要 Webhook、第三方推送服务、API Key，也不会上传对话内容。

[English](README.md)

## 工作原理

```text
发送新消息 → UserPromptSubmit hook → 勾选该会话上一条提醒
                                └─→ 启动本轮超时监测

正常完成 → agent-turn-complete → 取消超时监测 → 完成提醒
超时仍未收到完成信号 ─────────────────────────→“可能需要处理”提醒
```

每条提醒都会加入 Codex 会话名称，便于区分多个并行会话。提醒不会包含完整的
用户输入、Codex 回复、源代码或工作目录。如果无法读取本地 Codex 会话标题，
则使用工作目录名称作为后备显示。

超时通知特意写成 **“Codex 可能需要处理”**。Codex 的传统通知接口不提供失败
状态，所以“没有收到完成信号”可能表示 reconnect 失败、应用停止，也可能只是
任务仍在运行。项目不会自动重跑任务，由用户打开 Codex 后自行判断。

## 环境要求

- macOS
- Codex App，或其他读取 `~/.codex/config.toml` 的本地 Codex 客户端
- Python 3.9 或更高版本
- Mac 和 iPhone 均已开启 iCloud“提醒事项”
- Apple Watch 已与该 iPhone 配对

## 安装

检查脚本内容后运行：

```sh
git clone https://github.com/Ameliaaa1/codex-apple-watch-notify.git
cd codex-apple-watch-notify
./install.sh
```

安装器会：

1. 把通知器复制到 `~/.codex/notifiers/apple-reminders`；
2. 备份 `~/.codex/config.toml` 和 `~/.codex/hooks.json`；
3. 保留并继续调用原有的单行 `notify = [...]` 命令；
4. 合并一个 `UserPromptSubmit` 处理器，并保留已有 hooks；
5. 在 `~/.codex/notifiers/apple-reminders/settings.json` 安装可编辑配置；
6. 创建一条约 30 秒后触发的测试提醒。

macOS 询问是否允许访问“提醒事项”时，请选择允许。安装完成后重新启动 Codex，
输入 `/hooks`，信任新安装的 `UserPromptSubmit` hook。Codex 要求用户明确授权
用户级 hooks。

如果检测到复杂或多行 `notify` 配置，安装器会安全停止，不会冒险重写配置。
请参阅[故障排除](docs/troubleshooting.md)。

## Apple Watch 设置

1. 在 Mac 和 iPhone 中开启“Apple 账户 → iCloud → 提醒事项”。
2. 在 iPhone 中打开“Watch → 我的手表 → 通知 → 提醒事项”。
3. 允许通知或选择镜像 iPhone 通知。
4. 确认专注模式没有静默“提醒事项”。

iPhone 解锁使用时，通知通常显示在 iPhone；iPhone 锁定或休眠时，通知通常
显示在未锁定的 Apple Watch。

## 测试

```sh
./test-notification.sh
```

项目在 iCloud“Codex”列表中为每个 Codex 会话保留一条提醒。你开始下一轮任务
时，该会话上一条提醒会自动完成，因此没有手动勾选的提醒不会无限累积。多个
并行会话分别管理自己的提醒。

## 配置

编辑 `~/.codex/notifiers/apple-reminders/settings.json`，然后重启 Codex：

```json
{
  "reminder_delay_seconds": 30,
  "failure_watchdog_enabled": true,
  "failure_timeout_minutes": 10,
  "complete_previous_on_prompt": true
}
```

- `failure_timeout_minutes` 是等待完成信号的分钟数。如果任务经常超过十分钟，
  请调大该值。
- 将 `failure_watchdog_enabled` 设为 `false`，可关闭疑似中断提醒，同时保留完成
  通知和自动清理。
- 将 `complete_previous_on_prompt` 设为 `false`，可让提醒一直保留到手动完成。

## 卸载

在克隆的仓库或安装目录中运行：

```sh
./uninstall.sh
```

卸载时会恢复安装前的 Codex 通知命令，并且只删除本项目添加的 hook，不影响
其他 hooks。为了避免删除用户的云端数据，卸载器不会自动删除 iCloud 中的
“Codex”提醒列表。

## 事件含义和限制

Codex 传统 [`notify` 集成](https://developers.openai.com/codex/config-advanced/#notify)
提供的事件是 `agent-turn-complete`，表示当前代理回合
已经结束，不代表会话已经关闭或归档。因此，Codex 停下来向用户提问也属于
一次完成事件。

疑似失败提醒是超时推断，不是精确的断线事件。若要准确区分 `completed`、
`interrupted` 和 `failed`，客户端必须自行管理
[Codex app-server](https://developers.openai.com/codex/app-server/) 连接；这个轻量
项目选择兼容用户现有的 Codex 桌面应用。提示 hook 及其信任机制可参阅官方
[Codex Hooks 文档](https://developers.openai.com/codex/hooks/)。

## 隐私与安全

详细说明见[安全设计](docs/security.md)：

- 不使用第三方网络服务；
- 不需要 API Key 或 Webhook；
- 提醒只加入会话标题，不包含完整的用户输入或回复；
- 原子更新配置，并创建带时间戳的备份；
- 按会话隔离、避免竞态的生命周期状态；
- 无法安全识别配置时主动停止；
- 卸载时只恢复本项目管理的通知与 hook 配置。

## 许可证

MIT

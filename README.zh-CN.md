# Codex Apple Watch 完成通知

当本地 Codex 完成一轮任务后，在 iPhone 和 Apple Watch 上收到简单的
**“Codex 任务已完成”**提醒。项目只使用苹果“提醒事项”和 iCloud，不需要
Webhook、第三方推送服务、API Key，也不会上传对话内容。

[English](README.md)

## 工作原理

```text
Codex agent-turn-complete
        → Codex notify 命令
        → 本地 Python 分发器
        → AppleScript
        → iCloud 提醒事项
        → iPhone / Apple Watch
```

通知只包含固定文字，不会把用户输入、Codex 回复、源代码或工作目录放进提醒。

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
2. 备份 `~/.codex/config.toml`；
3. 保留并继续调用原有的单行 `notify = [...]` 命令；
4. 将本项目设为 Codex 通知入口；
5. 创建一条约30秒后触发的测试提醒。

macOS 询问是否允许访问“提醒事项”时，请选择允许。安装完成后重新启动 Codex。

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

项目会复用 iCloud“Codex”列表中的同一条“Codex task complete”提醒，因此
不会随着任务次数不断产生新的提醒。

## 卸载

在克隆的仓库或安装目录中运行：

```sh
./uninstall.sh
```

卸载时会恢复安装前的 Codex 通知命令。为了避免删除用户的云端数据，卸载器
不会自动删除 iCloud 中的“Codex”提醒列表。

## “完成”的含义

Codex 当前提供的事件是 `agent-turn-complete`，表示当前代理回合已经结束，
不代表会话已经关闭或归档。因此，Codex 停下来向用户提问也属于一次完成事件。

## 隐私与安全

详细说明见[安全设计](docs/security.md)：

- 不使用第三方网络服务；
- 不需要 API Key 或 Webhook；
- 提醒和日志中不包含对话内容；
- 原子更新配置，并创建带时间戳的备份；
- 无法安全识别配置时主动停止；
- 卸载时只恢复本项目管理的通知配置。

## 许可证

MIT

# Hermes Leash（狗链）

**基于第一性原理的 Hermes Agent 风险门禁——好智能体需要一条狗链。**

> v2: 现在是真正的 Hermes 插件，**拦截**危险终端命令，强制 agent 完成六道因果推理才能执行。不再是"建议"，是真正的闸门。

## 干什么用

Hermes Agent 在执行任何破坏性、系统级或网络中断命令之前，本插件**拦截终端调用**，要求 agent 通过六道追问：

1. **本质** — 这个命令机械上到底在干什么？
2. **依赖链** — 谁靠它活着？Hermes 自己在这条链上吗？
3. **不变式** — 打破了系统的什么基本假设？
4. **中途失败态** — 执行到一半死了会怎样？
5. **自保检查** — 会不会让 Hermes 自己残废？
6. **误判半径** — 如果完全理解错了，最坏炸多远？

不是已知故障模式查表。每次从零推导，不靠记忆。

## 工作原理（v2 — 插件架构）

```
terminal("rm -rf /tmp/build")
  → hermes-leash pre_tool_call hook 触发
  → 命令匹配模式 "rm -rf"（B类：破坏性操作）
  → 拦截 — 六问协议返回给 agent
  → agent 在回复中逐题填写六问
  → agent 重新调用 terminal("rm -rf /tmp/build")
  → 插件识别为已过闸 → 放行
```

插件使用 Hermes 内置的 `pre_tool_call` hook 系统。当命令匹配 36 个触发模式（覆盖系统级、破坏性、网络三类）之一时，插件返回 `{"action": "block", "message": "..."}` — 工具调用被**拒绝**，agent 必须先推理再重试。

## 触发分类

| 类别 | 示例 |
|------|------|
| **A: 系统级** | `systemctl restart/stop`, `modprobe`, `mount`, `gsettings set`, `loginctl`, 卸载软件包, `chmod -R /etc` |
| **B: 破坏性** | `rm -rf`, `dd`, `mkfs`, `git push --force`, `DROP TABLE`, `kubectl delete`, `docker rm -f` |
| **C: 网络** | `ip link set down`, `iptables`, `ufw`, `sshd_config` 编辑, 代理/VPN 停止 |

**不拦截（排除项）：** 只读 sudo（status/grep/cat/ls），非 force git，安装软件包，纯读取命令。

详见 `SKILL.md` 获取完整的第一性原理推理协议和已知因果链。

## 为什么要创建它

某个周五晚上，我让 Hermes 帮我配置电源计划：插电不挂起，15 分钟进屏保，别打断正在跑的任务。

Hermes 上去就这么干：

```bash
sudo tee -a /etc/systemd/logind.conf  # 直接往主配置文件追加，没用 drop-in
systemctl restart systemd-logind       # 重启了会话管理器
```

屏幕黑了。冷启动。

因果链：

```
systemd-logind 管着所有用户会话
  → GNOME 是一个 logind 会话
    → 终端模拟器跑在 GNOME 里
      → Hermes 跑在那个终端里
        → restart logind 杀了 Hermes 自己所在的会话
```

Hermes 没有思考。它在模式匹配——"电源配置 → gsettings + logind → 重启服务"——没有去追问 `systemctl restart` 机械上到底干什么、谁依赖 logind、自己是不是在依赖链上。

**查表思维是敌人。** 这个插件存在，因为"我上次见过这个"不等于推理。

## 安装

```bash
# 克隆到 Hermes 用户插件目录
git clone https://github.com/tianyuegithub/hermes-leash.git ~/.hermes/plugins/hermes-leash/

# 启用插件
hermes plugins enable hermes-leash
```

或手动复制：

```bash
mkdir -p ~/.hermes/plugins/hermes-leash/
cp SKILL.md __init__.py plugin.yaml ~/.hermes/plugins/hermes-leash/
hermes plugins enable hermes-leash
```

重启 Hermes session 生效。

## 验证

```bash
# 确认插件已启用
hermes plugins list | grep hermes-leash

# 在 Hermes session 中尝试执行危险命令：
#   hermes → "rm -rf /tmp/test"
# leash 应该拦截并显示六问协议。
```

## 架构

```
~/.hermes/plugins/hermes-leash/
├── plugin.yaml       # 插件清单（名称、版本、hook）
├── __init__.py       # 核心逻辑：pre_tool_call hook + 模式匹配 + 状态管理
└── SKILL.md          # 第一性原理推理协议（参考文档）
```

闸门状态（哪些命令已通过审查）是 session 本地 + 进程本地的——进程重启后重新过闸，安全默认。

## 许可证

MIT

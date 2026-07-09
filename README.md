# Hermes Leash（狗链）

**基于第一性原理的 Hermes Agent 风险门禁——好智能体需要一条狗链。**

## 干什么用

Hermes Agent 在执行任何破坏性、系统级或不可逆命令之前，必须通过六道因果推理审查：

1. **本质** — 这个命令机械上到底在干什么？
2. **依赖链** — 谁靠它活着？Hermes 自己在这条链上吗？
3. **不变式** — 打破了系统的什么基本假设？
4. **中途失败态** — 执行到一半死了会怎样？
5. **自保检查** — 会不会让 Hermes 自己残废？
6. **误判半径** — 如果完全理解错了，最坏炸多远？

不是已知故障模式查表。每次从零推导，不靠记忆。

## 为什么要创建它

某个周五晚上，我让 Hermes 帮我配置电源计划：插电不挂起，15 分钟进屏保，别打断正在跑的任务。听起来很简单。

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

没有人受伤。但这不应该发生。

## 教训

这个 skill 把教训固化了。任何危险命令触发时，Hermes 必须走完六道追问。不准跳过。不准"记住 logind 不能 restart 就行了"——**查表思维是敌人**。每次从第一性原理重新推导。

## 安装

```bash
mkdir -p ~/.hermes/skills/system-risk-gate/
cp SKILL.md ~/.hermes/skills/system-risk-gate/
```

## 使用

Hermes Agent 检测到危险命令时自动加载此 skill，不过门禁不许执行。

## 许可证

MIT

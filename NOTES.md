# dsh-checkpoint 技术笔记

基线为已克隆的官方仓库提交 [4b399c39](https://github.com/deepseek-ai/deepseek-harness/tree/4b399c39a6d1479cd84ca591b4d7c88e24d38a96)，CLI 版本 0.2.3-alpha.2。参考 docs/architecture.md 和 docs/development.md。

* packages/core/agent-loop/src/agent.ts 的 turn() 先 append('turn/start',{turn})，退出时 append('turn/end',{turn,reason})。session/event(session,event) 是同步观察通知，没有可等待的 turn/start 前置协议。
* 驱动在记录 step/start 和执行模型请求之前 await agent/pre-step。其回调接收 ({agent,messages,turn,step,signal,modelSelection},next)。选择第一次 pre-step（step 为 1）等待快照写完，然后委托 next()。此时 turn/start 已入日志；没有进入 pre-step 的 turn 不产生备份。
* agent.sessionId 是会话唯一 ID。与内置文件工具相同，通过 await ctx.workingDirectory.ensure(agent,signal) 获取工作目录。此插件支持宿主本地 Git 工作树。
* GitHub dsh-plugin topic 中的官方仓库自带 Interface 插件 ui-workspace，其 client/index.ts 用 ctx.slots.inject/register 填充 sidebar.workspaces。客户端与 Host 分开构建；在浏览器中恢复文件还需要带会话权限校验的 Host RPC、操作互斥和客户端确认。首版选择 CLI，将覆盖操作限定于用户启动命令的本地工作树。
* apps/cli 通过 profile 和 plugin 管理入口解析参数，普通 bundle 没有注册任意全局子命令的接口。发布独立的 dsh-checkpoint 命令，不替换 dsh 可执行程序。

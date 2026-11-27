# dsh-checkpoint

给 agent 的每一步操作自动打快照，后悔随时回滚。快照粒度为 **turn**。每轮第一次 agent/pre-step 在模型请求和工具执行之前等待快照完成。同一轮的多个工具调用共用一个起点。工作区干净时不创建记录。

## 安装

需要本地 Git、Python 3.10+（Windows 使用 py -3，其他系统使用 python3）、Node.js 24.22.3+。Host 接口对照版本为 dsh 0.2.3-alpha.2。克隆后，在插件目录执行 npm link 注册独立 CLI，再用绝对路径把插件链接到你使用的 profile。

```sh
git clone https://github.com/gechengli/dsh-checkpoint.git
cd dsh-checkpoint
npm link
dsh plugin --profile web add /absolute/path/to/dsh-checkpoint
dsh --profile web --dump-config
```

重启该 profile；headless 用户将 web 换成 headless。命令也可以直接通过 python checkpoint.py 调用。宿主没有普通插件可注册的全局子命令，以下示例使用安装后的独立命令。若希望在 Bash 中使用 dsh checkpoint list 等拼写，可在当前 shell 定义：

```sh
dsh() {
  if [ "$1" = checkpoint ]; then shift; command dsh-checkpoint "$@"
  else command dsh "$@"; fi
}
```

## 在项目目录操作

```sh
dsh-checkpoint list
dsh-checkpoint list --session session-example
dsh-checkpoint diff 12
dsh-checkpoint restore 12
dsh-checkpoint restore 12 --hard
dsh-checkpoint prune --keep-last 50
```

* **list** 显示 ID、turn、UTC 时间、文件数、session 和用户输入前 100 个字符。独立终端可用 DSH_SESSION_ID 指定会话；缺省取当前工作树最近进入预检的会话。
* **diff** 比较本次工作树和同一 session 上一个保留快照的工作树。首条保留记录与其创建时的 HEAD 比较。单纯的暂存状态变化可能没有工作树 diff。
* **restore** 保持 HEAD，恢复文件和暂存区。若当前有改动，会先持久保存一个保护快照并显示 ID。恢复目标创建之后出现的普通未跟踪文件也会从工作区移出，可用保护快照找回。请在 agent 停止写文件后恢复。目标 HEAD 不一致时命令拒绝覆盖。
* **restore --hard** 跳过保护快照，要求手工输入完整的 RESTORE 加空格和数字 ID。取消会保留当前状态。
* **prune** 按当前工作树跨 session 的 ID 保留最近 N 条，包括保护快照。默认 50，N 为 0 时清空。解除专用 ref 后，对象由 Git 自身的垃圾回收机制管理。

## 为什么用 git stash create

stash push 会改变工作区并更新用户的 stash 列表。这里调用 stash create 获取对象，通过 refs/dsh-checkpoint/ 下的独立引用防止对象被提前回收。普通 stash create 会漏掉未跟踪的新文件，所以插件还会用临时 Git index 构造包含它们的工作树；需要补全时使用 commit-tree 建立同样带有基线和暂存区父提交的快照。创建快照保留用户原有的暂存内容和工作文件。

SQLite 元数据存放在本地工作树的 .dsh-checkpoint/checkpoints.db。摘要可能包含任务文本，目录自行忽略。Git 忽略的文件、子模块内部内容、空目录、非 Git 元数据都不属于恢复范围。适用于普通完整检出的本地工作树。跨会话 Git 操作通过 SQLite 写锁串行，但外部编辑器和手工 Git 操作不受该锁控制。大仓库和大型未跟踪文件会增加首步等待时间及本地存储。请保留检查点目录和对应的 Git 仓库，两者配套使用。

## 验证

```sh
python -m pip install pytest
python -m pytest -q
```

测试在 pytest tmp_path 内初始化独立仓库，并直接触发 capture；无需模型密钥或 dsh 进程。使用的事件顺序和 CLI/UI 取舍见 [NOTES.md](./NOTES.md)。

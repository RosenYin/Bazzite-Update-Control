# Bazzite 系统更新控制

[English](README.md) · [单文件启动器](BazziteUpdateControl.desktop) · [MIT](LICENSE)

这是非官方的 Bazzite Deck 工具，适配 ROG Ally X 上的 `bazzite-deck-gnome:stable 45.20261125`。它和 Steam 客户端更新控制工具相互独立。**打开工具只查询本地状态，不主动安装更新，不修改 Steam 客户端、Decky、风扇或 TDP 设置。**

## 安装（Install）

**只需一个 `.desktop` 文件，不用下载整个仓库、编译或运行 `sudo`。** 安装只是把启动器添加到当前用户的应用菜单，不会自动开启保护。如果菜单中已经能搜到「Bazzite 系统更新控制」，直接跳到[首次打开](#首次打开)。

请在 Bazzite **桌面模式**下操作。需要 Python 3.10+、Zenity、pkexec、systemd、rpm-ostree、ostree 和 uupd。只使用可信来源的启动器；修改系统设置时，系统会单独请求管理员授权。

### 方法一：用文件管理器安装（推荐）

1. 打开 [BazziteUpdateControl.desktop](BazziteUpdateControl.desktop)，在 GitHub 文件页点击右上角 **Download raw file（下载原始文件）**。确认文件名以 `.desktop` 结尾，不是 `.txt` 或 `.html`。
2. 在文件管理器中打开「下载」，右键该文件，进入「属性 → 权限」，允许作为程序执行，然后复制该文件。
3. 按 `Ctrl+L`，输入 `~/.local/share/applications/` 并回车，把文件粘贴进去。如果目录不存在，请用下面的终端方法自动创建。
4. 打开应用菜单，搜索 **Bazzite 系统更新控制** 或 **Bazzite Update Control**。如果安装时提示同名文件已存在，请先取消，按下方「卸载或更换工具版本」的说明处理。

### 方法二：用终端安装

下载原始文件后，在**存放 `BazziteUpdateControl.desktop` 的文件夹**中右键选择「在终端中打开」，粘贴下列命令。已下载整个仓库的用户可以直接在项目根目录执行：

```bash
appdir="$HOME/.local/share/applications"
mkdir -p "$appdir" &&
  install -m 755 BazziteUpdateControl.desktop "$appdir/BazziteUpdateControl.desktop"
```

这条命令会替换同名启动器，仅用于首次安装或已用旧版恢复设置之后。若只想试用，不添加菜单项，可在完整项目目录中运行 `./bazzite-update-gui.sh`。

### 首次打开

从应用菜单启动，选择 **查看详细状态 / 验证保护**。能看到当前系统版本和部署列表，就说明工具能正常读取本机状态。首次显示「未配置」是正常的，**安装成功不等于已屏蔽更新**。如需消除游戏模式的 OS 更新提示，按下方第 1 项开启兼容模式；防止误点更新 App 则需单独设置第 2 项。

## 使用

1. **游戏模式更新控制 → 启用兼容模式**。保存后重新进入游戏模式，等待约 2–3 分钟，由 Steam 刷新。旧的「应用」不会立即消失，不要点击测试。只针对 OS 提示，固件或 Steam 客户端更新仍可能提示。
2. **更新应用防误触 → 仅本次开机防误触**。先在「查看详细状态」确认 `uupd-manual.service` 为 `masked-runtime`。不需要点更新来验证。想要跨重启生效，先解除试用或重启，再选择「持续开启」。App 可能报错或误报成功；此服务处理的其他模块也可能被阻止。这不拦截命令行和其他安装路径。
3. **后台自动更新管理**：三个计时器原本已关闭时不需要操作。暂停只记录实际修改项；恢复原先运行的计时器可能立即触发更新。
4. **联网检查系统更新**：只执行 `uupd update-check`，无需解除保护。没有安装按钮。游戏模式显示「最新」不代表仓库中没有新版本。联网失败、超时或结果异常时不要据此判定已是最新。
5. **系统部署固定**：Pin 保留当前部署，更新仍然可以进行。不保护个人文件或 Steam、插件版本。解除时核对部署 ID、版本及分层包，输入 `UNPIN` 确认。
6. **有意升级**：先备份，按需固定当前部署，解除 App 防误触并恢复游戏模式检测，再使用 Bazzite 自带更新工具。若有旧的外部标记，可完整重启来清除本机的 tmpfs 临时标记。升级后核对实际状态；不建议无限期延迟安全修复。
7. **更新事务与恢复**：先核对日志和部署。只有能确认手动服务、进程归属、升级事务的情况下才尝试取消，需输入 `STOP`。仅允许以 `REMOVE` 确认移除未固定的单个 staged 待启动部署，不移除回退部署。取消、移除后务必核对结果；未知状态不强制断电。已重启后的回退仅提供指引。
8. **卸载或更换工具版本**：先用原版本「恢复本工具的保护设置」，确认服务与标记状态，再删除 `.desktop`。此操作不撤销 Pin、不回滚已安装的更新、不删除外部标记或其他人创建的服务屏蔽。直接删除启动器不会撤销系统设置。

## 原理与边界

- 兼容模式：开机一次性服务在确认无升级及待启动部署后，独占建立 `/tmp/upgrade-installed`，避免重复查询。工具只移除本次开机自己创建且身份、内容、时间均未改变的标记；原来的手动测试标记会被识别为「外部标记」。完整重启后由开机服务建立新标记。它不会阻止安装。
- 严格模式（实验）：需要输入 `STRICT`。用 bind mount 在运行时覆盖 `/usr/bin/steamos-update`；能力探测返回 0、检测返回 7、其余请求拒绝。不会改写原始镜像。受 SELinux、挂载命名空间、系统更新影响，未在实机上验证，不推荐默认开启。切换模式须先恢复游戏模式检测。两个模式都校验已适配脚本的 SHA-256；未知接口不启用。系统升级后若显示接口变化，核对新脚本后再适配，勿直接跳过校验。
- 兼容 / 严格模式安装 `/etc/systemd/system/bazzite-update-control.service` 和 `/etc/bazzite-update-control/` 下的辅助文件。开机模式不会启动 App 或主动安装。App 屏蔽使用 `/run/systemd/system/` 或 `/etc/systemd/system/` 下的 `uupd-manual.service` 链接。临时记录在 `/run/bazzite-update-control/`，跨重启记录在 `/etc/bazzite-update-control/`。
- 多步操作失败时不要假设已恢复；重新核对状态，保留原启动器。若严格模式影响启动，可在 TTY 运行 `sudo systemctl disable bazzite-update-control.service` 后正常重启，登录桌面后再用原工具恢复。不要删除来源不明的标记、挂载或部署。

## 源码与测试

```bash
./bazzite-update-gui.sh
./bazzite-update-control.sh status   # 本地查询，默认值
./bazzite-update-control.sh logs     # 当前用户可读的本次开机日志
./bazzite-update-control.sh check    # 显式联网；不安装
./build-desktop.sh
python3 -B -m unittest discover -s tests -v
desktop-file-validate BazziteUpdateControl.desktop
systemd-analyze verify ./bazzite-update-control.service
```

`build.py` 将 `guard.py`、`admin.py`、服务单元和 `gui.py` 打包到一个 `.desktop`，不下载或释放临时可执行脚本。命令行仅提供查询，所有变更通过 GUI 确认。测试使用临时目录和模拟服务，不在真实系统取消事务、改动部署或挂载。已验证的实机行为是兼容标记对 Steam 检测的作用和工具的本地只读状态；完整的特权操作需要用户授权与实机验证。

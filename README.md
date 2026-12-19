# Bazzite Update Control

[中文说明](README_CN.md) · [Standalone desktop launcher](BazziteUpdateControl.desktop) · [MIT](LICENSE)

Unofficial, Chinese-language desktop tool for Bazzite Deck GNOME. Designed for the Ally X deployment `45.20261125`. This is separate from Steam client update control. Opening the app only reads local state. A network check runs only on request, with no installation action.

## Install

**Only the `.desktop` file is required.** Installing it adds a menu entry for the current user. It does not enable protection. If the app is already in your menu, skip to [First launch](#first-launch).

Use Bazzite **Desktop Mode** as your regular user. The tool needs Python 3.10+, Zenity, pkexec, systemd, rpm-ostree, ostree and uupd. Only use a launcher you trust. Do not run the GUI with `sudo`; changes to system settings request authorization separately.

### Option 1: File manager (recommended)

1. Open [BazziteUpdateControl.desktop](BazziteUpdateControl.desktop) on GitHub and click **Download raw file** at the top right. Save the file with its `.desktop` extension, not as `.txt` or `.html`.
2. In Downloads, right-click the file, open **Properties → Permissions**, allow execution as a program, and copy the file.
3. Press `Ctrl+L` in the file manager, enter `~/.local/share/applications/`, press Enter and paste the file. If the directory does not exist, use the terminal method below.
4. Search the application menu for **Bazzite Update Control** or **Bazzite 系统更新控制**. If a launcher already exists, use the old version's restore option before replacing it.

### Option 2: Terminal

After downloading the raw file, open a terminal **in the folder containing `BazziteUpdateControl.desktop`**. If you downloaded the whole repository, run these commands from its root:

```bash
appdir="$HOME/.local/share/applications"
mkdir -p "$appdir" &&
  install -m 755 BazziteUpdateControl.desktop "$appdir/BazziteUpdateControl.desktop"
```

This replaces any launcher with the same name. Use it only for a fresh install or after restoring settings with the previous version. To try the GUI without installing a menu entry, run `./bazzite-update-gui.sh` from the full repository instead.

### First launch

Open the app from the menu and select **查看详细状态 / 验证保护** (view status). If you see the OS version and deployment list, the tool can read local state. **未配置** (not configured) is expected on a fresh install. To suppress OS prompts, choose **游戏模式更新控制 → 启用兼容模式**. Protection against accidental clicks in the separate updater is configured under **更新应用防误触**.

## Usage

- Compatibility mode uses the existing temporary upgrade marker on each boot. It skips OS queries in Gaming Mode, including manual ones, **not installations**. Stale Apply buttons are not safe to click. Re-enter Gaming Mode and wait for the next check. Use the standalone query for actual availability.
- Experimental strict mode uses a bind mount, preserving the capability probe and declining OS checks and installations through that entry point. Not device-validated. Both modes require recognized updater scripts. New OS builds may require revalidation.
- A separate runtime or persistent manual service mask affects all App modules using that service. It is not a universal update lock. Timers can be paused separately. Restoring timers may trigger updates immediately.
- Deployment pinning keeps rollback options, not user files. Recovery actions require explicit confirmation and matching deployment or transaction identity. No automatic rollback, upgrade, or reboot.
- Use the original launcher's restore option before deleting or replacing it. It preserves pins and unrelated settings. If the experimental mode interferes with startup, disable `bazzite-update-control.service` from a TTY and reboot, then restore from the original launcher.

Build with `./build-desktop.sh`, test with `python3 -B -m unittest discover -s tests -v` and `desktop-file-validate BazziteUpdateControl.desktop`. CLI: `./bazzite-update-control.sh status`, `logs`, or `check` (online, query only). The tests use mock services and temporary directories. No privileged device changes are required for tests. Pausing updates delays security fixes; review regularly.

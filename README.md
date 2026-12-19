# Bazzite Update Control

[中文说明](README_CN.md) · [Standalone desktop launcher](BazziteUpdateControl.desktop) · [MIT](LICENSE)

Unofficial, Chinese-language desktop tool for Bazzite Deck GNOME. Designed for the Ally X deployment `45.20261125`. This is separate from Steam client update control. Opening the app only reads local state. A network check runs only on request, with no installation action.

Run as the regular desktop user with Python 3.10+, Zenity and pkexec. Use the standalone launcher in `~/.local/share/applications/` or run `./bazzite-update-gui.sh`. Only authorize reviewed code from a trusted source. System changes require separate authorization.

- Compatibility mode uses the existing temporary upgrade marker on each boot. It skips OS queries in Gaming Mode, including manual ones, **not installations**. Stale Apply buttons are not safe to click. Re-enter Gaming Mode and wait for the next check. Use the standalone query for actual availability.
- Experimental strict mode uses a bind mount, preserving the capability probe and declining OS checks and installations through that entry point. Not device-validated. Both modes require recognized updater scripts. New OS builds may require revalidation.
- A separate runtime or persistent manual service mask affects all App modules using that service. It is not a universal update lock. Timers can be paused separately. Restoring timers may trigger updates immediately.
- Deployment pinning keeps rollback options, not user files. Recovery actions require explicit confirmation and matching deployment or transaction identity. No automatic rollback, upgrade, or reboot.
- Use the original launcher's restore option before deleting or replacing it. It preserves pins and unrelated settings. If the experimental mode interferes with startup, disable `bazzite-update-control.service` from a TTY and reboot, then restore from the original launcher.

Build with `./build-desktop.sh`, test with `python3 -B -m unittest discover -s tests -v` and `desktop-file-validate BazziteUpdateControl.desktop`. CLI: `./bazzite-update-control.sh status`, `logs`, or `check` (online, query only). The tests use mock services and temporary directories. No privileged device changes are required for tests. Pausing updates delays security fixes; review regularly.

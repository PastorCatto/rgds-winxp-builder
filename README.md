# Anbernic RG DS — Dual-Screen Windows XP (BYO-ISO) Builder

Build a clean, legal, distributable **Armbian Debian 13 (Trixie) ARM64** SD card image for the **Anbernic RG DS** (Rockchip RK3568, dual stacked 4" `640×480` touchscreens, Mali-G52, 3 GB RAM, 32 GB eMMC) that boots into a full **3-Stage Windows XP Professional Setup & OOBE** powered by **Real Box64** + **Win4Wine**.

> **BYO-ISO Legal Notice:** This repository and the distributable `.img.xz` it produces contain **zero Microsoft copyrighted files, binaries, fonts, logos, or ISOs**, and **zero proprietary emulators**. On first boot, Stage 1 prompts the user to supply their own **Windows XP Professional SP3 (32-bit) ISO** (`WindowsXPSP3.iso`) via USB or `/boot/`, and extracts all setup/OOBE/boot assets strictly on-device at runtime.

---

## Features

- **Authentic 3-Stage First-Boot Setup (with clean `sync && reboot` between stages):**
  - **Boot 1 (Pre-ISO Plymouth):** Silent kernel + clean-room NTLDR `"Starting Windows..."` black & gray block bar.
  - **Stage 1 (VGA Blue Text-Mode `#0000AA`, `80×30` IBM VGA16):** Detects user's `WindowsXPSP3.iso`, lets you install on MicroSD or internal 32 GB eMMC, includes **Full eMMC Backup (`.img.zst` + `.sha256`) & Restore**, extracts the native `640×480` XP Pro boot animation from `NTOSKRNL.EX_` into Plymouth, and prompts you to unplug USB & plug in a USB-C charger before rebooting.
  - **Boot 2 & Beyond (Plymouth):** Native `640×480` Windows XP Professional boot logo + gliding 3-block blue progress bar.
  - **Stage 2 (Windows XP GUI Setup via `WINNTBBU.DLL`):** Rotating billboards, animated 5 pulsing green dots, 5-step sidebar, segmented green progress bar, mid-setup Wi-Fi wizard (`nmcli`), and automated Box64 + Win4Wine prefix creation.
  - **Stage 3 (Official Windows XP OOBE):** Loops runtime-extracted `TITLE.WMA` over RK817 stereo speakers, lets you pick **Unified `640×960`** (Start Menu stretches up onto the top screen!) vs **Split Dual `640×480`**, configure Wi-Fi, set your display name/password/XP avatar picture with an integrated touch keyboard, and launch straight into the Windows XP Welcome screen & desktop.
- **Dual Independent Touchscreens (`rgds-touch2mouse.service`):** Deterministic udev symlinks (`fe5c0000.i2c` top / `fe5e0000.i2c` bottom) bridged to pure `uinput` absolute pointers (bypasses Wine XI2 multi-monitor touch offset) + 650 ms long-press right-click.
- **Pure-Keyboard Login OSK (`rgds-osk.py`):** Top screen displays the `640×480` Windows XP Welcome logon screen while the bottom screen displays a full-screen finger-friendly XP touch keyboard; post-password Welcome splash expands seamlessly to `640×960`.
- **Unified Xbox One Controller + Desktop Mode (`rgds-gamepad.service`):** Merges the RG DS's three split input devices (`gpio-keys-control`, `adc-joystick`, `adc-keys-home`) into a standard **`Microsoft X-Box One pad` (`045e:02ea`)** automatically whenever RetroArch or games launch via `rgds-xbox-run` (or toggle anytime with `SELECT + HOME`).
- **Lean RAM Footprint (~915 MiB used / 2.0 GiB available):** Per-process `.box64rc` Dynarec tuning, `MALLOC_ARENA_MAX=2`, `cma=64M`, `zstd` 100% zram, and `PAN_MESA_DEBUG=noafbc` for glitch-free Mali-G52 Panfrost X11.
- **Native Hardware Integration:** RK817 stereo speaker routing (`HPOL`/`HPOR` → external amps), `NetworkManager` (`nmcli`) powering Windows XP's Wireless Network Connection tray tool, RetroArch + open-source `melonDS DS` + 6 ARM64 cores, `xfce4-terminal`, and physical battery/Wi-Fi indicator LEDs (`rgds-leds.service`).

---

## Building the Distributable BYO-ISO Image (Debian/Ubuntu x86_64 Host)

1. Place the base Armbian minimal image (`Armbian_*_Anbernic-rg-ds_trixie_*.img.xz`) and cached open-source assets (`box64`, `win4wine`, `w4w-linux-arm64`, LGPL `wine-install`, prebuilt open-source `.local/bridge`, `melondsds_libretro.so`) in `../images/` and `../work/cache/` (or pass paths via environment variables).
2. Run host checks and build:
   ```bash
   ./scripts/00-check-host.sh
   sudo ./scripts/06-build-distributable-image.sh
   ```
3. The script automatically runs a **legal & privacy audit** (verifying zero Microsoft binaries/ISOs, zero Wi-Fi passwords, and zero SSH keys) and writes the final flashable image to:
   ```
   dist/RGDS-WinXP-BYO-ISO-v1.0.img.xz
   dist/RGDS-WinXP-BYO-ISO-v1.0.img.xz.sha256
   ```

## Controls Reference

| Mode | Control | Action |
| :--- | :--- | :--- |
| **Desktop Mode (default)** | `START` / `HOME` / `D-Pad` / `B` / `A` / `X` | Win Key / `Alt+Tab` / Arrows / Enter / Esc / `Ctrl+F4` |
| **Desktop / Any** | `SELECT + HOME` | Toggle between **Desktop Mode** and **Xbox One Controller Mode** |
| **Touchscreens** | Long-press (650 ms) | Right-click |
| **RetroArch** | `HOME` / `SELECT + START` | Quick Menu / Quit back to Windows XP |
| **Indicator LEDs** | Bottom / Top | Battery % color (Green → Amber → Blink) / Wi-Fi drop (Red, Off when disabled) |

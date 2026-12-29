# Anbernic RG DS — Dual-Screen Windows XP (BYO-ISO) Builder

[![Platform](https://img.shields.io/badge/Hardware-Anbernic%20RG%20DS%20(RK3568)-blue)](https://anbernic.com/)
[![OS](https://img.shields.io/badge/Base-Armbian%20Debian%2013%20Trixie%20ARM64-red)](https://www.armbian.com/)
[![Runtime](https://img.shields.io/badge/Runtime-Box64%200.4.5%20%2B%20Win4Wine-0078D7)](https://github.com/ptitSeb/box64)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)

Build a clean, legal, distributable **Armbian Debian 13 (Trixie) ARM64** SD card image for the **Anbernic RG DS** (Rockchip RK3568, quad Cortex-A55, Mali-G52, 3 GB RAM, 32 GB internal eMMC, dual stacked 4" `640×480` capacitive touchscreens) that turns your handheld into an authentic **dual-screen Windows XP Professional** machine — complete with a silent **3-Stage First-Boot Setup & OOBE**, native hardware sleep, DS-style indicator LEDs, unified Xbox One controller support, and RetroArch.

> **BYO-ISO Legal Notice:** This repository and the distributable `.img.xz` image it builds contain **zero Microsoft copyrighted files, binaries, fonts, logos, media, or ISOs**, and **zero proprietary emulators**. On first boot, Stage 1 prompts you to supply your own **Windows XP Professional SP3 (32-bit, x86) ISO** (`WindowsXPSP3.iso`) via USB drive or `/boot/`, and extracts all setup, OOBE, shell, and boot-screen assets strictly **on-device at runtime**.

---

## Visual Walkthrough (Boot-to-Desktop)

### Boot 1 & Stage 1 — Silent NTLDR Loader & VGA Blue Text-Mode Setup
Clean-room pre-ISO Plymouth boot screen followed by an authentic `80×30` IBM VGA16 dual-screen setup wizard with **ISO auto-detection**, **MicroSD vs Internal 32 GB eMMC install**, and **Full eMMC Backup (`.img.zst` + `.sha256`) & Restore**.

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/boot1-ntldr.png" alt="Boot 1 Clean-Room NTLDR Loader" width="320"><br>
      <sub><b>Boot 1 (Pre-ISO Plymouth):</b> Silent clean-room NTLDR gray-block loader</sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/images/stage1-textmode.png" alt="Stage 1 Dual-Screen VGA Text-Mode Setup" width="320"><br>
      <sub><b>Stage 1 (VGA #0000AA Text-Mode):</b> ISO detection, eMMC backup/restore & asset extraction</sub>
    </td>
  </tr>
</table>

### Boot 2 & Stage 2 — Stepped `bootvid` XP Splash & Official `WINNTBBU.DLL` GUI Setup
After a clean `sync && reboot` (with a prompt to unplug USB and connect a USB-C charger), Boot 2 displays your runtime-extracted `640×480` XP Professional splash with authentic stepped `bootvid` timing (`7 FPS` VGA fade-in → `12 FPS` 8 px chunk-by-chunk bar), then installs Box64 + Win4Wine with mid-setup `nmcli` Wi-Fi configuration and touch keyboard.

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/boot2-xp-bootvid.png" alt="Boot 2 Windows XP Stepped bootvid Plymouth" width="320"><br>
      <sub><b>Boot 2+ (Plymouth <code>bootvid</code>):</b> Extracted on-device from your <code>NTOSKRNL.EX_</code></sub>
    </td>
    <td align="center" width="50%">
      <img src="docs/images/stage2-gui-setup.png" alt="Stage 2 Windows XP Professional GUI Setup" width="320"><br>
      <sub><b>Stage 2 (<code>WINNTBBU.DLL</code>):</b> Rotating billboards, pulsing green dots, Wi-Fi dialog & Win4Wine setup</sub>
    </td>
  </tr>
</table>

### Stage 3 — Official Windows XP Out-of-Box Experience (OOBE)
Reboots cleanly into Stage 3 with runtime-extracted `TITLE.WMA` looping over the RK817 stereo speakers (50% default volume) and `CLICKERX.WAV` UI clicks — choose **Unified `640×960`** (Start Menu stretches seamlessly onto the top screen!) or **Split Dual `640×480`**, set up Wi-Fi, personalize your account/password/classic XP avatar with the integrated touch keyboard, and launch straight into the Windows XP Welcome logon screen & desktop.

<table>
  <tr>
    <td align="center" width="33%">
      <img src="docs/images/stage3-oobe-welcome.png" alt="Stage 3 OOBE Welcome, Display Mode & Audio" width="240"><br>
      <sub><b>Step 1:</b> Display Layout & RK817 Audio</sub>
    </td>
    <td align="center" width="33%">
      <img src="docs/images/stage3-oobe-account.png" alt="Stage 3 OOBE Account, Avatars & Touch Keyboard" width="240"><br>
      <sub><b>Step 3:</b> Account, XP Avatars & Touch OSK</sub>
    </td>
    <td align="center" width="33%">
      <img src="docs/images/stage3-oobe-finish.png" alt="Stage 3 OOBE Thank You Summary" width="240"><br>
      <sub><b>Step 4:</b> Ready to Start Windows XP</sub>
    </td>
  </tr>
</table>

---

## Key Features

- **Authentic 3-Stage First-Boot Wizard (with clean `sync && sync && reboot` between stages):**
  - **Boot 1 (`rgds-ntldr`):** Silent kernel + clean-room NTLDR gray-block bar (zero Microsoft assets).
  - **Stage 1 (`rgds-stage1-setup.py`):** Dual-screen `#0000AA` VGA text-mode installer with automatic `WindowsXPSP3.iso` discovery (`/boot/` or USB), **MicroSD vs Internal 32 GB eMMC** target selection, **Full eMMC Backup (`.img.zst` + `.sha256`) & Restore**, and runtime extraction of `NTOSKRNL.EX_`, `WINNTBBU.DLL`, OOBE media, fonts, and avatars.
  - **Boot 2+ (`rgds-xp-boot`):** Stepped `bootvid.dll` animation (`7 FPS` 18-step VGA fade-in + `12 FPS` discrete 8 px 3-chunk stepping inspired by `xfce-winxp-tc`'s `whistler.script`).
  - **Stage 2 (`rgds-stage2-gui-setup.py`):** Authentic `WINNTBBU.DLL` GUI setup with rotating billboards, 5 pulsing green dots, mid-setup `nmcli` Wi-Fi dialog + touch keyboard, headless `w4w create` (with automatic `dosdevices/h:`/`h::` eMMC partition cleanup), prebuilt open-source `.local/bridge` fast path (works 100% offline!), and automatic on-device source-build fallback with dynamic ETA adjustment & OOBE notification.
  - **Stage 3 (`rgds-stage3-oobe.py`):** Authentic XP OOBE with `TITLE.WMA` music, `CLICKERX.WAV` clicks, display mode picker, Wi-Fi check, account/password/XP avatar setup, and smooth handoff to LightDM.
- **Native Dual `640×480` Stack + Seamless `640×960` Start Menu Stretch:**
  - Keeps both MIPI-DSI panels at crisp native `640×480` (zero blurry `xrandr --scale`).
  - Uses RandR 1.5 `xrandr --setmonitor RGDS 640/80x960/120+0+0 DSI-2,DSI-1` + Wine `UseXRandR=N` so the Windows XP Start Menu stretches cleanly up from the bottom taskbar onto the top screen with zero low-resolution warnings.
  - **Pure-Keyboard Login OSK (`rgds-osk.py`):** Top screen displays the `640×480` XP Welcome logon screen while the bottom screen becomes a dedicated full-screen XP touch keyboard; post-password Welcome splash expands across `640×960`.
- **Independent 1:1 Dual Touchscreens (`rgds-touch2mouse.service`):**
  - Deterministic udev symlinks (`fe5c0000.i2c` top / `fe5e0000.i2c` bottom) bridged into clean `uinput` absolute pointers (`rgds-pointer-top` / `rgds-pointer-bottom`) that bypass Wine's XI2 multi-monitor touch offset and add **650 ms long-press right-click**.
- **Deep S3 Clamshell Lid & Power-Button Sleep/Wake:**
  - Uses the RG DS Hall-effect clamshell lid sensor (`gpio-keys-hall`) and `rk805 pwrkey` for real `deep` S3 suspend-to-RAM (overrides Armbian's `00-disable.conf`), plus [99-rgds-sleep.sh](overlay/usr/lib/systemd/system-sleep/99-rgds-sleep.sh) to shut off LEDs cleanly on sleep and restore RK817 audio routing, indicator LEDs, and dual-screen touch calibration on wake.
- **Hardware-Accurate Physical Indicator LEDs (`rgds-leds.service`):**
  - **Top LED (bi-color Green + Red PWM):** Smooth battery percentage color gradient (`≥60%` Green → `35–59%` Yellow → `15–34%` Orange → `8–14%` Red → `<8%` blinking Red) with a gentle breathing pulse while charging.
  - **Bottom LED (Amber PWM — Classic DS Wi-Fi Style):** Steady Amber when Wi-Fi is connected & idle, rapid crisp DS-style flicker on real TX/RX packet traffic, and **OFF** when disconnected or Wi-Fi is disabled.
- **Unified Xbox One Controller + Desktop Mode (`rgds-gamepad.service`):**
  - Merges the RG DS's three split input devices (`gpio-keys-control`, `adc-joystick`, `adc-keys-home`) into a standard **`Microsoft X-Box One pad` (`045e:02ea`)** with RG DS physical `A/B/X/Y` alignment automatically whenever RetroArch or games launch via `rgds-xbox-run` — or toggle anytime via `SELECT + HOME`.
- **Native Audio, Wi-Fi, Terminal & Emulators:**
  - **RK817 Stereo Speakers:** Routed cleanly via `Playback Mux = HP` (`HPOL`/`HPOR` → external left/right amps) at **50% default volume**.
  - **NetworkManager (`nmcli`):** Powers Stage 2, Stage 3, and Windows XP's native Wireless Network Connection tray tool.
  - **RetroArch + 7 Open-Source ARM64 Cores:** Preinstalled with native `melonDS DS`, `DeSmuME`, `mGBA`, `Snes9x`, `Gambatte`, `Genesis Plus GX`, and `Nestopia`.
  - **Lean RAM & Glitch-Free X11:** Per-process `.box64rc` Dynarec tuning (~915 MiB RAM used / ~2.0 GiB available), `MALLOC_ARENA_MAX=2`, `cma=64M`, `zstd` 100% zram, `PAN_MESA_DEBUG=noafbc` Xorg wrapper, and `xfce4-terminal` with touch copy/paste.

---

## Hardware Map (Anbernic RG DS — RK3568)

| Subsystem | Device / Path | Configuration |
| :--- | :--- | :--- |
| **Top Display** | `DSI-2` (`dsi@fe070000`, `640×480`) | Position `0×0`, native 1:1 |
| **Bottom Display** | `DSI-1` (`dsi@fe060000`, `640×480`) | Position `0×480`, primary (XP Taskbar & Login OSK) |
| **Top Touchscreen** | `i2c@fe5c0000` (`gt911`) → `/dev/input/rgds-touch-top` | Mapped 1:1 to `DSI-2` via `rgds-pointer-top` |
| **Bottom Touchscreen** | `i2c@fe5e0000` (`gt911`) → `/dev/input/rgds-touch-bottom` | Mapped 1:1 to `DSI-1` via `rgds-pointer-bottom` |
| **Stereo Speakers** | `rk817` (`Playback Mux = HP`, `Internal Speakers Switch = on`) | `HPOL`/`HPOR` → external L/R amps, 50% default |
| **Top Indicator LED** | `green:power` + `red:status` (bi-color PWM) | Battery % multi-color gradient + charging pulse |
| **Bottom Indicator LED** | `amber:charging` (single-color PWM) | Nintendo DS-style Wi-Fi activity (off when disconnected) |
| **Clamshell Lid & Power** | `gpio-keys-hall` (`SW_LID`) & `rk805 pwrkey` | `deep` S3 sleep on lid close / short power press |
| **Gamepad Controls** | `gpio-keys-control` + `adc-joystick` + `adc-keys-home` | Merged `rgds-gamepad.service` (Desktop ↔ Xbox One `045e:02ea`) |

---

## Quick Start (Flashing & First Boot)

1. Download or build `RGDS-WinXP-BYO-ISO-v1.0.img.xz` and flash it to a MicroSD card (≥ 16 GB recommended) using Balena Etcher, Raspberry Pi Imager, or `dd`:
   ```bash
   xz -dc RGDS-WinXP-BYO-ISO-v1.0.img.xz | sudo dd of=/dev/sdX bs=4M status=progress conv=fsync
   sync
   ```
2. Place your own 32-bit **Windows XP Professional SP3 ISO** named `WindowsXPSP3.iso` either:
   - Directly on the MicroSD card's FAT `/boot` partition, **or**
   - On a USB-C flash drive plugged into the RG DS on first boot.
3. Power on the RG DS and follow **Stage 1 → Stage 2 → Stage 3 OOBE**!
   - *(Tip: Use **Stage 1 Option 3** to save a verified `.img.zst` + `.sha256` backup of your stock internal 32 GB Android eMMC before ever installing to eMMC!)*

---

## Building the Distributable BYO-ISO Image (Debian/Ubuntu x86_64 Host)

1. Place the base Armbian minimal image (`Armbian_*_Anbernic-rg-ds_trixie_*.img.xz`) in `../images/` and cached open-source ARM64 assets (`box64`, `win4wine`, `w4w-linux-arm64`, LGPL `wine-install`, prebuilt open-source `.local/bridge`, `melondsds_libretro.so`) in `../work/cache/` (or override paths via environment variables).
2. Run host checks and build:
   ```bash
   ./scripts/00-check-host.sh
   sudo ./scripts/06-build-distributable-image.sh
   ```
3. The builder automatically runs a **legal & privacy audit** (verifying zero Microsoft binaries/ISOs, zero Wi-Fi passwords, and zero SSH keys) and writes:
   ```text
   dist/RGDS-WinXP-BYO-ISO-v1.0.img.xz
   dist/RGDS-WinXP-BYO-ISO-v1.0.img.xz.sha256
   ```

---

## Controls & LED Reference

| Category | Input / Indicator | Behavior |
| :--- | :--- | :--- |
| **Anbernic Button** | Short tap / Hold + `D-Pad Up/Down` | Windows **Start Menu** (`Win`) / Adjust **both displays' brightness** (works in all modes!) |
| **Home / Back Button** | Short tap / Hold (`≥0.65s`) | `Alt+Tab` (Switch Window) / `Ctrl+Alt+Delete` (Task Manager / Security) |
| **Mouse Mode Toggle** | Tap `SELECT` | Toggle **Joystick Mouse Mode** (Left Stick = cursor, Right Stick = scroll, `A` = Left-Click, `B` = Right-Click) |
| **Shoulder Hotkeys** | `L1` / `R1` / `R2` / `L2` | Snap active window **Top** / **Bottom** / **Both Screens** / Toggle **Touch Keyboard** |
| **Desktop Mode** | `D-Pad` / `A` / `B` / `X` / `START` | Arrows / Enter / Esc / `Ctrl+F4` / Space (Play/Pause) |
| **Gamepad Toggle** | `SELECT + HOME` (or Tray menu) | Switch anytime between **Desktop Mode** and **Xbox One Controller Mode** |
| **Touchscreens** | Tap / Long-press (650 ms) | Left-click / Right-click (independent 1:1 on both screens) |
| **Sleep / Wake** | Close lid or short-press `POWER` | Real `deep` S3 suspend-to-RAM; open lid or press `POWER` to wake |
| **RetroArch** | `HOME` / `SELECT + START` | Quick Menu / Quit back to Windows XP |
| **Top LED (Green + Red)** | Battery % & Charging | Green (`≥60%`) → Yellow (`35–59%`) → Orange (`15–34%`) → Red (`8–14%`) → Blink Red (`<8%`); breathes while charging |
| **Bottom LED (Amber)** | Wi-Fi Status (DS-Style) | Steady Amber when connected, crisp flicker on TX/RX traffic, OFF when disconnected or disabled |

---

## Credits & Upstream Projects

- **[Armbian](https://www.armbian.com/)** — Debian 13 (Trixie) RK3568 Anbernic RG DS kernel & base image
- **[Box64](https://github.com/ptitSeb/box64)** — x86_64 userspace Dynarec emulator for ARM64
- **[Win4Wine](https://github.com/win4wine/win4wine)** — Authentic Windows XP shell bridge, greeter & Wine patches
- **[xfce-winxp-tc](https://github.com/rozniak/xfce-winxp-tc)** — Reference `bootvid` (`whistler.script`) 7 FPS fade-in / 12 FPS stepped chunk timing
- **[RetroArch](https://www.retroarch.com/) & [melonDS DS](https://github.com/JesseTG/melonds-ds)** — Dual-screen Nintendo DS & retro emulation

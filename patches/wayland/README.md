# XP under Wayland on the RG DS (work in progress)

Tried on a device on 2026-12-30 with win4wine v0.21.0. Not yet part of any image.

| File | Goes in win4wine | What it does |
|---|---|---|
| `0002-xwayland-stacked-outputs.patch` | `wayland/patches/labwc/` (+ `series`) | Keeps the screens stacked for Xwayland; fixes frame and window offsets |
| `0007-libinput-pointer-output.patch` | `wayland/patches/wlroots/` (+ `series`) | Lets a touch bridge be tied to one screen |
| `90-rgds-wayland-touch.rules` | `/etc/udev/rules.d/` | Says which screen each touch bridge is |

Also needed on the device:
- XP prefix: `HKCU\Software\Wine\X11 Driver` `UseXRandR`=`Y` (the builder sets `N` for X11).
- Build with `wayland/build.sh`, add a session in `/usr/share/wayland-sessions/`,
  and set `/etc/win4wine/login-session` to `xp-shell-wayland`.

Open: touch not yet confirmed, top screen glitches when some apps start,
submenu layering, no on-screen keyboard or tray helper under Wayland.

## Windows 7 (win4wine v0.22.0 plus the Aero branch)

Use `v0.22.0-0002-xwayland-stacked-outputs.patch` in place of `0002` (v0.22.0
needs no offset change); `0007` is the same file (numbered `0009` in that series).
The Windows-side helpers must be the v0.22.0 release's, not v0.21.0's.

## State on 2026-12-30 (tried on the device)

- XP and Windows 7 both run under Wayland with stacked screens.
- Windows 7: glass frames and taskbar work without blur. The Aero changes are in
  the `aero-fixes` branch of the win4wine checkout, not in this repository.
- Open: black strip behind Explorer's address bar, blur, submenu layering, a top
  screen glitch when some apps start, no on-screen keyboard or tray helper.

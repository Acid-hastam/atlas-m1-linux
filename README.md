# GAMDIAS ATLAS M1 — Linux Display Controller (`atlas-m1`)

Native, ultra-lightweight (~0.1% CPU, ~9 MB RAM, zero external Python dependencies) Linux daemon and colorful CLI for the built-in digital display on the **GAMDIAS ATLAS M1** PC case (`USB HID 1b80:b538`).

Gamdias only ships **ZEUS CAST** for Windows. This project reverse-engineers and drives the panel directly over `/dev/hidrawX` using a systemd user service and a clean `udev` rule.

![ATLAS M1 Linux Showcase](docs/showcase.jpg)

## Demo

![ATLAS M1 Demo GIF](docs/demo.gif)

Full H.264 clip: [`docs/demo.mp4`](docs/demo.mp4)

---

## Features

- **Real-time Thermals & Load** — CPU temp (`k10temp` / `coretemp` / `zenpower`), GPU temp (`amdgpu` / `nouveau`: `edge`, `junction`, `mem`), CPU %, GPU %, RAM %, GPU fan PWM %, GPU PPT watts
- **Estimated Total System Power (`W`)** — Uses CPU RAPL when readable, otherwise `/proc/stat` utilization × configurable TDP curve + real GPU PPT + motherboard base overhead
- **Celsius & Fahrenheit (`°C` / `°F`)** — Switches both the unit conversion and the hardware `°C`/`°F` display icon live (auto-switches from 1 decimal to 3-digit integer above `99.9`)
- **City Weather (No API Key)** — Uses [Open-Meteo](https://open-meteo.com/) geocoding + weather with background polling and local cache
- **Volume HUD Override** — Automatically shows system (`wpctl` / `pactl`) and **Spotify** volume % for 3 seconds whenever you change volume
- **Pacman Download Monitor** — Detects active `pacman` downloads from `/var/cache/pacman/pkg/*.part` and shows live download rate in `auto` mode
- **WAN & LAN Ping (`ms`)** — Non-blocking background ICMP ping (`1.1.1.1` or auto-detected LAN router, skipping VPN interfaces like WireGuard)
- **Smart `auto` Mode** — Priority: Volume HUD → Heat Alert (`85°C+` blinks with `999`) → Active `pacman` download → High download rate → Cycle
- **Fun Dance & Entry Animations** — 8 dance styles (`snake`, `cascade`, `pulse`, `bounce`, `matrix`, `slot`, `countdown`, `wave`) + smooth value-entry animations (`snake`, `roll`, `sweep`) for slow-changing metrics
- **Timers & Utilities** — Countdown timer, stopwatch, Pomodoro (25/5), alternating clock (`1HH` / `2MM`), custom number (`set`), file input (`~/.config/atlas-m1/value.txt`)
- **Colorful CLI** — Live ANSI progress bars, status dashboard, and instant config hot-reload (no daemon restart required)
- **Hardware-Verified `off` Mode** — Handles the firmware quirk where `CPU/GPU → OFF` leaves digits lit by transitioning through `AMB → OFF` to completely blank the screen

---

## Hardware Protocol (`1b80:b538`)

Reverse-engineered and visually verified via webcam on physical hardware:

- **Interface**: USB HID, 64-byte raw IN/OUT reports on `/dev/hidrawX` (no Report ID prefix)
- **Header**: `[0x38, 0xB5, 0x01]`
- **Slot 1 / Slot 2**: Bytes `3..7` and `8..12` mirror `(id, d0, d1, d2, dot)`
- **Byte 13**: `0x00` = show degree unit icon, `0x01` = hide degree unit icon
- **Byte 14**: `0x01` = Celsius (`°C`), `0x00` = Fahrenheit (`°F`)
- **Byte 15**: `0x00` = OFF, `0x01` = CPU, `0x02` = GPU, `0x03` = AMB (hardwired internal case thermistor), `0xFF` = keep
- **Byte 16**: Low byte of `sum(bytes[0:16])`
- **Replies**: Byte 5 reports active mode, byte 6 reports unit (`1=C, 0=F`), bytes `7..9` report the case's internal ambient sensor (e.g. `02 06 08` = `26.8°C`).

> **Hardware note**: The display only accepts decimal digits `0–9` and one decimal point (no minus sign, letters, or raw 7-segment bitmasks). On `mode=0`, the firmware turns off `CPU`/`GPU`/`AMB`, thermometer, and `°C`/`°F` together; they cannot be toggled independently over USB HID.

---

## Installation

```bash
git clone https://github.com/Acid-hastam/atlas-m1-linux.git
cd atlas-m1-linux
./install.sh
```

Requirements: Linux, Python 3.10+, systemd user session, and `sudo` once to install `udev/70-gamdias-atlas-m1.rules`. Optional: `wpctl`/`pactl` for Volume HUD, `ping` for latency modes.

---

## Quick Usage

```bash
atlas-m1 status                              # Live colorful dashboard
atlas-m1 auto                                # Smart priority mode
atlas-m1 mode cycle cpu gpu power weather    # Rotate selected modes
atlas-m1 cycle 5                             # Seconds per item
atlas-m1 unit f                              # Switch to Fahrenheit (°F)
atlas-m1 unit c                              # Switch to Celsius (°C)
atlas-m1 city "Tehran" --show                # Display city weather
atlas-m1 city "Behbahan" --cycle             # Add weather to cycle
atlas-m1 weather-icon gpu                    # gpu | cpu | none
atlas-m1 power 35 65                         # Total watts (base, cpu_tdp)
atlas-m1 ping 1.1.1.1                        # WAN ping (ms)
atlas-m1 ping lan                            # Local router ping (ms)
atlas-m1 volume-hud on 3                     # System + Spotify volume HUD
atlas-m1 dance snake                         # snake|cascade|pulse|bounce|matrix|slot|countdown|wave
atlas-m1 anim snake                          # Entry animation: snake|roll|sweep|off
atlas-m1 timer 10m                           # Countdown timer
atlas-m1 pomodoro 25 5                       # Pomodoro timer
atlas-m1 stopwatch                           # Stopwatch
atlas-m1 clock                               # Local clock (1HH / 2MM)
atlas-m1 set 42.5                            # Show any custom number
atlas-m1 mode off                            # Completely turn off panel
atlas-m1 logs                                # View daemon logs
```

---

## Tests

```bash
python3 -m unittest tests/test_core.py -v
```

---

## فارسی (خلاصه)

کنترلر کامل، سبک و بدون وابستگی اضافی برای نمایشگر کیس **GAMDIAS ATLAS M1** در لینوکس:
- نمایش دمای **CPU / GPU / AMB**، مصرف کل برق سیستم (`W`)، پینگ داخلی/خارجی (`ms`)، درصد **CPU / GPU / RAM / فن**، سرعت دانلود و دانلودهای **pacman**، و **آب‌وهوای شهر** (بدون نیاز به API Key)
- پشتیبانی کامل از **سانتی‌گراد (`°C`) و فارنهایت (`°F`)** همراه با تغییر آیکون سخت‌افزاری نمایشگر
- نمایش لحظه‌ای **ولوم سیستم و اسپاتیفای** به‌مدت ۳ ثانیه هنگام تغییر صدا
- حالت هوشمند **`auto`**، ۸ استایل **رقص عدد (`dance`)**، انیمیشن ورود نرم (`snake`/`roll`/`sweep`)، تایمر، کرنومتر، پومودورو و CLI رنگی
- نصب سریع: `./install.sh` و سپس `atlas-m1 status`

## Credits

Initial packet header structure informed by [zman54zb/atlas-deck](https://github.com/zman54zb/atlas-deck) (Windows). Hardware quirks, mode/unit/off transitions, and Linux transport verified directly against physical `1b80:b538` hardware.

## License

MIT

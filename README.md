# OTA from stock Tuya firmware to ZigbeeTLc – square "Wing" TS0201 (ZTH05 / UZ-5T, CR2032)

<img src="https://www.zigbee2mqtt.io/images/devices/ZTH05.png" width="220" alt="square ZTH05-style sensor with LCD and smiley">

*The device (picture: zigbee2mqtt.io, model ZTH05).*

This repository shows how to replace the stock Tuya firmware of a square Zigbee temperature/humidity
sensor with the free [pvvx/ZigbeeTLc](https://github.com/pvvx/ZigbeeTLc) firmware **over the air**,
with the normal Zigbee2MQTT OTA function, **without opening the device or soldering**.

Until now, everyone reported that OTA from the stock firmware does not work and that a wired
flash (SWS) is needed. The reason is a mismatch inside the stock firmware itself, and it can be
worked around with a specially built "bridge" OTA file. Both are explained below.

> **Update 23.12.2026:** After the first version of this page I tested the **official, unmodified
> ZigbeeTLc `TS0201W` firmware** on one of these sensors, and **it works**: temperature, humidity and
> the display numbers are fine, only the smiley is not shown. So the board is wired like the Wing board
> after all, and the SCL/SDA labels on the PCB are misleading. Sections 4 and 5 are corrected below.
> This means: after the one-time bridge update, the normal ZigbeeTLc updates that Zigbee2MQTT
> offers can simply be installed.

> ⚠️ Use at your own risk. Tested on three devices with the identical stock build (see "Which devices").
> If something goes wrong, the device can always be recovered by wire (see "Recovery").

---

## 1. Which devices

| What | Value |
|---|---|
| Look | square case, LCD with temperature, humidity and a smiley face, one button, CR2032 coin cell |
| Name on box / manual | ZTH05 / ZTH03, UZ-5T / UZ-3T |
| Zigbee2MQTT (stock) | model `TS0201`, manufacturer `Wing`, appVersion `85`, Z2M shows "UZ-05T" |
| Stock OTA identifiers | manufacturerCode `0x1141` (4417), imageType `0xD3A3` (54179) |
| Radio module | Tuya **ZTU** (Telink TLSR8258), **512 KB flash** |
| Other chips | U1 = QD01 (LCD driver), U3 = SHT30-type sensor (marked "SML") |
| Test pads on PCB | KEY, SDA, SCL, 3V0, VBAT-, TXD2, RXD2, C0, P34, LED, BAT+1, BAT-, T2 |

The bridge file only works if the stock firmware is the same build (appVersion 85, OTA ids above).
For other builds the flash addresses may differ: check a dump first.

## 2. Why a normal OTA never works on this stock firmware

I dumped one device by wire (SWS) and disassembled the Tuya application and the Tuya bootloader
(the first `0x8F98` bytes of the flash).

1. The **Tuya application** receives the OTA image and writes it to flash from `0x4D000`.
2. It checks the image: byte 6 must be `5D 02`, and the last 4 bytes are a CRC
   (`~crc32` over the rest of the payload).
3. Then it writes an "update ready" record `{src+1, src, 1}` to flash address **`0x0F000`**
   and reboots.
4. The **Tuya bootloader** looks for this record at **`0xF7000`**. On 512 KB flash, addresses wrap
   around, so it actually reads `0x77000`. On my devices this sector holds factory data
   (a calibration byte `0x60` at `0x77000`).
5. The bootloader never finds a valid record → it starts the old firmware again.

So the transfer finishes and Z2M reports success, but after the reboot the device still runs
the stock firmware (same appVersion 85). I saw exactly this: a complete 34-minute transfer and
then no change.

## 3. The idea: a "bridge" OTA file

The OTA payload is written linearly from `0x4D000`. If the payload is long enough, it reaches
`0x77000` itself, and **we can put the record that the bootloader is looking for inside the payload**.

Layout of the payload (all addresses = physical flash):

| Flash address | Content |
|---|---|
| `0x4D000` | first `0xFF` bytes of the new firmware (so the `5D 02` check at byte 6 passes) |
| `0x4D0FF` | Tuya LZMA container header: `"LZMA"`, `00 00 5D 02`, stream length (u32), unpacked size (u32) |
| `0x4D10F` | LZMA-alone stream of the new firmware (properties byte, dictionary size 16 KB, unpacked size u64, data) |
| … ends at `0x610D9` | must stay below the NV area at `0x66000` |
| `0x77000` | the record `{0x4D100, 0x4D0FF, 1}` (two u32 + one byte) |
| last 4 bytes | `~crc32` over everything before |

Details that matter:

- **Payload size `0x2F000`.** The application erases flash in 64 KB blocks for this size:
  `0x40000–0x6FFFF`. The sector with the MAC address (`0x76000`) is **not** erased.
  The record at `0x77000` is written into flash that already holds factory data.
  Flash can only change bits from 1 to 0. That is why `src` is `0x4D0FF`: the first byte of the
  record is `0x00`, which can be written over any old calibration value.
- **Dictionary 16 KB.** The bootloader decompresses into a static 16 KB buffer, so a larger
  dictionary fails. The script tries several lc/lp/pb settings and keeps the smallest result
  (for my build: lc0 lp1 pb1).
- **Dry run.** The bootloader first decompresses once without writing and checks the result.
  If anything is wrong, it keeps the old firmware. This is why a broken file did not brick a device.
- The new firmware is unpacked to `0x10000`. The ZigbeeTLc code itself moves to its normal
  place on first start (the relocation code is in its RAM code).

`build_bridge.py` builds the complete Zigbee OTA file (OTA header with manufacturer `0x1141`,
image type `0xD3A3`, file version `0x01983002`, header string `Tuya to ZigbeeTlc`) from any
ZigbeeTLc firmware binary for this board.

## 4. The firmware for this board

**Short version: the official ZigbeeTLc `TS0201W` image works** (sensor and display), only the smiley
is missing, and the battery percentage is calculated for 2×AAA instead of CR2032. The voltage itself is
correct.

How I got there:

- The test pads on the PCB are labelled `SCL` and `SDA`. Measured against the ZTU module, the pad
  labelled `SCL` goes to pin 10 (PD2) and the pad labelled `SDA` to pin 9 (PC3). The official Wing board
  file uses the opposite (SCL = PC3, SDA = PD2). So I first assumed the lines were swapped.
- My own build (patch below) tried both pin orders automatically, so it worked either way and did not
  show which one is right.
- Then I sent the official `TS0201W` v0.1.4.1 image by OTA to one sensor that already ran my build.
  It reads the sensor fine. So the real wiring is the Wing wiring, and **the PCB labels are misleading**.
- The display driver of the official image (`lcd_zy_zth02pro.c`) uses the same LCD controller and the
  same digit layout as `lcd_zth05.c`. Only the smiley segments are not driven.

Measured pins (for wired flashing):

| Test pad | ZTU pin | GPIO |
|---|---|---|
| VBAT- | 13 | GND |
| 3V0 | 14 | VCC |
| C0 | 3 | PC0 |
| LED | 8 | PC2 |
| KEY | 11 | PB4 |
| pad labelled "SCL" | 10 | PD2 (works as **SDA** in the official firmware) |
| pad labelled "SDA" | 9 | PC3 (works as **SCL** in the official firmware) |
| SWS (no pad) | 4 | SWS |

There are 4.7 kΩ pull-ups (R4/R5) to 3V0.

**Smiley in the official image:** proposed to ZigbeeTLc in [pull request #334](https://github.com/pvvx/ZigbeeTLc/pull/334) (official Wing image + smiley only, tested on this board).

**Optional: my own build with smiley.** `zth05-square-board.patch` (against ZigbeeTLc master 0.1.4.1)
adds the smiley (LCD driver `lcd_zth05.c`), the CR2032 battery curve and an automatic SCL/SDA swap
(not needed for my boards, see above). It reports the same model and image type as the official Wing
image. That means Zigbee2MQTT will later offer the official updates for it too. Installing them is
fine, you only lose the smiley again. To build it: use the `.devcontainer/Dockerfile` of ZigbeeTLc,
apply the patch, and build the `TS0201WING` board.

## 5. How to do the update with Zigbee2MQTT

1. **Put in a fresh CR2032.** The transfer takes 35 to 50 minutes.
2. Copy `1141-d3a3-01983002-Bridge-to-ZigbeeTLc.zigbee` and `index.json` into a folder in your
   Zigbee2MQTT data directory, for example `ota-custom/`.
   In `index.json`, set `url` to the full path of the `.zigbee` file **as seen inside the Z2M
   container** (Docker: `/app/data/...`, Home Assistant add-on: `/config/zigbee2mqtt/...`).
   (In Z2M 2.14, giving the `.zigbee` file directly as `url` failed with a JSON error. The index
   file works.)
3. Press the button on the sensor once, so it wakes up.
4. Right after that, publish to the MQTT topic
   `zigbee2mqtt/bridge/request/device/ota_update/update` this payload:
   `{"id": "<friendly name of the sensor>", "url": "<full path to index.json>"}`
   If the sensor is asleep, Z2M answers "Device didn't respond to OTA request". Just press the
   button again and resend.
5. Watch the progress in the Z2M frontend (device → OTA). Do not remove the battery.
6. **When the transfer reaches 100 %, allow joining in Zigbee2MQTT ("Permit join", 254 s).**
   The device reboots, the bootloader unpacks the new firmware (a few seconds), and ZigbeeTLc
   then rejoins the network by itself. Without permit join it stays offline, and the old interview
   data in Z2M still shows `TS0201` / appVersion 85, which looks like a failed update.
   After the rejoin the device shows up as **`TS0201-z`, software build `3001-0141`**, with the
   same IEEE address. No button press or reset was needed, and all Home Assistant entities
   (same friendly name) were kept.
7. Afterwards, configure reporting again (for example temperature 0.1 °C, humidity 1 %,
   min 60 s, max 600 s).

Do not run several of these updates at the same time. Close permit join again afterwards.

**Getting the official image (tested path).** The bridge file contains my own build (with smiley).
If you want the official image instead, send it afterwards as a normal ZigbeeTLc OTA. No bridge and
no permit join are needed for that step. It took about 14 minutes. The official file
`1141-0234-01413001-TS0201W.zigbee` has the same version number as my build, so Zigbee2MQTT does not
offer it as an update. I used an index file pointing to a copy of the official file with the file
version in the OTA header raised by one (`0x01413002`). Only that header field was changed. Later
official releases will simply be offered by Zigbee2MQTT.


## 6. Recovery and backup by wire

If anything goes wrong, or if you want a backup of your stock firmware first: the module can
always be read and written over SWS with
[TLSR825xComFlasher](https://github.com/pvvx/TlsrComSwireWriter) and a USB-UART adapter
(I used a CP2102; see the flasher's README for suitable adapters).

Wiring: GND → VBAT-, adapter RX directly to SWS (ZTU pin 4), adapter TX through 1–1.8 kΩ also
to SWS, 3V3 → 3V0. My adapter has no RTS line: start the command with a long activation time
(`-t`, milliseconds) and connect 3V3 during that time.

- Read the backup (3 times, compare): `python3 TLSR825xComFlasher.py -p <port> -t 30000 rf 0 0x80000 backup.bin`
- Write firmware: `python3 TLSR825xComFlasher.py -p <port> -t 30000 wf 0 firmware.bin`

Reading 512 KB takes about 11 minutes.

**Do not publish your own backup.** It contains your Zigbee network key and the network ID
of your installation, plus the MAC address of the device. The stock firmware is also
Tuya's copyrighted code. That is why this repository has no stock dump.

## 7. Notes and open points

- After the update the byte at `0x77000` is `0xFF` instead of the factory calibration value.
  I have not seen any effect on the radio so far, but I am still watching it.
- Bridge update tested on three devices with stock appVersion 85, official image afterwards on one. Other stock versions are untested.
- Battery life with ZigbeeTLc is not yet known for this board.

## Files

| File | What |
|---|---|
| `1141-d3a3-01983002-Bridge-to-ZigbeeTLc.zigbee` | ready-made bridge OTA file (contains the firmware below) |
| `ZigbeeTLc_TS0201_ZTH05square_v0141.bin` | ZigbeeTLc 0.1.4.1 built with the patch (with smiley; for wired flashing) |
| `index.json` | example OTA index for Zigbee2MQTT (adjust `url`) |
| `build_bridge.py` | builds the bridge file from a ZigbeeTLc `.bin` |
| `zth05-square-board.patch` | optional firmware changes (smiley, CR2032, pin auto-swap) |
| `SHA256SUMS` | checksums |

## Credits and license

The firmware is [pvvx/ZigbeeTLc](https://github.com/pvvx/ZigbeeTLc) by pvvx, used and redistributed
under its permissive license (see `LICENSE-ZigbeeTLc`). My own files (`build_bridge.py`, the patch,
this description) are under the same terms.

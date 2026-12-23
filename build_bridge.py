#!/usr/bin/env python3
# Build a "bridge" OTA file: stock Tuya TS0201 (Wing, appVersion 85, 512K flash) -> ZigbeeTLc
# usage: python3 build_bridge.py <ZigbeeTLc firmware .bin> <output .zigbee>
import lzma, zlib, struct, hashlib, sys
fw = open(sys.argv[1], 'rb').read()
crc = lambda b: zlib.crc32(b) ^ 0xffffffff
BASE = 0x4D000   # where the stock app stores the OTA download
SRC  = 0x4D0FF   # LZMA container start; low byte keeps the calibration byte at 0x77000 compatible
DIC  = 16384     # bootloader's static LZMA dictionary buffer
best = None
for lc, lp, pb in ((0,0,0),(0,0,2),(1,0,2),(0,1,2),(0,1,1),(1,0,0),(0,0,1)):
    f = [{'id': lzma.FILTER_LZMA1, 'dict_size': DIC, 'lc': lc, 'lp': lp, 'pb': pb,
          'preset': 9 | lzma.PRESET_EXTREME, 'nice_len': 273, 'mf': lzma.MF_BT4, 'depth': 0}]
    raw = lzma.compress(fw, format=lzma.FORMAT_RAW, filters=f)
    if best is None or len(raw) < len(best[1]): best = ((lc, lp, pb), raw)
(lc, lp, pb), raw = best
stream = bytes([(pb*5+lp)*9+lc]) + struct.pack('<I', DIC) + struct.pack('<Q', len(fw)) + raw
hdr = b'LZMA' + b'\x00\x00\x5d\x02' + struct.pack('<I', len(stream)) + struct.pack('<I', len(fw))
P = 0x2F000                       # app erases only 64K blocks 0x40000-0x6FFFF (MAC 0x76000 untouched)
pay = bytearray(b'\xff' * P)
pay[0:0xFF] = fw[0:0xFF]          # looks like a valid image (5D 02 at byte 6)
o = SRC - BASE; pay[o:o+16] = hdr; pay[o+16:o+16+len(stream)] = stream
end = SRC + 16 + len(stream)
assert end < 0x66000, 'stream would overwrite NV area at 0x66000'
o = 0x77000 - BASE; pay[o:o+9] = struct.pack('<II', SRC+1, SRC) + b'\x01'   # record the bootloader reads (0xF7000 -> 0x77000)
pay[-4:] = struct.pack('<I', crc(bytes(pay[:-4])))
ver = 0x01983002
head = bytearray(struct.pack('<IHHHHHIH', 0x0BEEF11E, 0x0100, 0x38, 0, 0x1141, 0xD3A3, ver, 2))
head += b'Tuya to ZigbeeTlc'.ljust(32, b'\x00')
head += struct.pack('<I', 56 + 6 + P) + struct.pack('<HI', 0, P)
out = bytes(head) + bytes(pay)
open(sys.argv[2], 'wb').write(out)
print('LZMA lc/lp/pb', lc, lp, pb, 'stream', len(stream), 'end', hex(end))
print('file', len(out), 'sha256', hashlib.sha256(out).hexdigest())

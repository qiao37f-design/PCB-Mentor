"""为可执行程序生成原创电路图标，无需图形库或在线素材。"""
import math
import struct
import zlib


def color(x, y):
    if math.hypot(max(0, abs(x)-0.6), max(0, abs(y)-0.6)) > 0.4:
        return 0, 0, 0, 0
    # 对称的两个折线在中央相遇，线端用金属环表示焊盘。
    u = abs(x)
    d = math.hypot(u - 0.53, y - 0.43)
    if d < 0.176:
        return (245, 255, 255, 255) if d > 0.068 else (12, 47, 70, 255)
    if (abs(u-0.53) < 0.095 and -0.49 <= y < 0.4) or (
            u <= 0.53 and abs(y + 1.08 * u - 0.11) < 0.14) or (
            math.hypot(u-0.53, y+0.4624) < 0.097):
        return 68, 232, 189, 255
    return 12, int(46+10*y), int(72+14*y), 255


def pixels(s):
    raw = bytearray()
    for j in range(s):
        for i in range(s):
            block = [color((i + (x + .5) / 4) * 2/s - 1, (j + (y + .5) / 4) * 2/s - 1)
                     for x in range(4) for y in range(4)]
            n = sum(bool(c[3]) for c in block) or 1
            raw.extend(round(sum(channel)/(16 if k == 3 else n)) for k, channel in enumerate(zip(*block)))
    return bytes(raw)


def icon(path):
    sizes = [16, 32, 48, 64, 128, 256]
    imgs = []
    for s in sizes:
        raw = pixels(s)
        # 构造 PNG
        def chunk(t, data):
            return struct.pack('>I', len(data)) + t + data + struct.pack('>I', 0xFFFFFFFF & zlib.crc32(t + data))
        ihdr = struct.pack('>IIBBBBB', s, s, 8, 6, 0, 0, 0)
        # 过滤扫描行
        scan = bytearray()
        for y in range(s):
            scan.append(0)
            scan.extend(raw[y*s*4:(y+1)*s*4])
        png = b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', ihdr) + chunk(b'IDAT', zlib.compress(bytes(scan))) + chunk(b'IEND', b'')
        imgs.append((s, png))

    with open(path, "xb") as f:
        f.write(struct.pack('<HHH', 0, 1, len(imgs)))
        offset = 6 + len(imgs) * 16
        for s, data in imgs:
            w = 0 if s >= 256 else s
            f.write(struct.pack('<BBBBHHII', w, w, 0, 0, 1, 32, len(data), offset))
            offset += len(data)
        for _, data in imgs:
            f.write(data)

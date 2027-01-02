"""A QR code for a link, as SVG. Made on this server, so a shop's link is never sent to an outside QR site."""
from __future__ import annotations

from functools import lru_cache

# Error correction level M, versions 1 to 10: (all codewords, correction codewords per block, blocks)
_SIZES = ((26, 10, 1), (44, 16, 1), (70, 26, 1), (100, 18, 2), (134, 24, 2), (172, 16, 4), (196, 18, 4), (242, 22, 4), (292, 22, 5), (346, 26, 5))
_ALIGN = ((), (6, 18), (6, 22), (6, 26), (6, 30), (6, 34), (6, 22, 38), (6, 24, 42), (6, 26, 46), (6, 28, 50))
_MASKS = (lambda r, c: (r + c) % 2, lambda r, c: r % 2, lambda r, c: c % 3, lambda r, c: (r + c) % 3, lambda r, c: (r // 2 + c // 3) % 2,
          lambda r, c: r * c % 2 + r * c % 3, lambda r, c: (r * c % 2 + r * c % 3) % 2, lambda r, c: ((r + c) % 2 + r * c % 3) % 2)
_EXP, _LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i], _LOG[_x] = _x, _i
    _x = _x << 1 ^ (0x11D if _x & 0x80 else 0)
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _correction(data: list[int], n: int) -> list[int]:
    gen = [1]
    for i in range(n):
        gen = [(gen[j] if j < len(gen) else 0) ^ (_EXP[_LOG[gen[j - 1]] + i] if j and gen[j - 1] else 0) for j in range(len(gen) + 1)]
    rest = data + [0] * n
    for i in range(len(data)):
        if rest[i]:
            for j in range(1, n + 1):
                if gen[j]:
                    rest[i + j] ^= _EXP[_LOG[gen[j]] + _LOG[rest[i]]]
    return rest[len(data):]


def _check(value: int, poly: int, bits: int) -> int:
    rest = value << bits
    while rest.bit_length() > bits:
        rest ^= poly << rest.bit_length() - bits - 1
    return value << bits | rest


def _penalty(m: list[list[int]]) -> int:
    n, score = len(m), 0
    for lines in (m, list(zip(*m))):
        for line in lines:
            run = 1
            for a, b in zip(line, [*line[1:], 2]):
                if a == b:
                    run += 1
                else:
                    score += run - 2 if run >= 5 else 0
                    run = 1
            text = "".join(map(str, line))
            score += 40 * sum(text.startswith(p, i) for i in range(n - 10) for p in ("10111010000", "00001011101"))
    score += 3 * sum(m[r][c] == m[r][c + 1] == m[r + 1][c] == m[r + 1][c + 1] for r in range(n - 1) for c in range(n - 1))
    dark = sum(map(sum, m)) * 100 // (n * n)
    return score + 10 * (abs(dark - 50) // 5)


@lru_cache(maxsize=256)
def matrix(text: str) -> tuple[tuple[int, ...], ...]:
    data = text.encode()
    for version, (total, ec, blocks) in enumerate(_SIZES, 1):
        room, length = total - ec * blocks, 8 if version < 10 else 16
        if 4 + length + 8 * len(data) <= room * 8:
            break
    else:
        raise ValueError("That link is too long for a QR code")
    bits = f"0100{len(data):0{length}b}" + "".join(f"{b:08b}" for b in data)
    bits += "0" * min(4, room * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    words = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    words += [(0xEC, 0x11)[i % 2] for i in range(room - len(words))]
    small, parts, at = room // blocks, [], 0
    for b in range(blocks):
        size = small + (b >= blocks - room % blocks)
        parts.append(words[at:at + size])
        at += size
    fixes = [_correction(p, ec) for p in parts]
    stream = [p[i] for i in range(small + 1) for p in parts if i < len(p)] + [f[i] for i in range(ec) for f in fixes]
    flow = "".join(f"{x:08b}" for x in stream)

    n = 17 + 4 * version
    m: list[list[int | None]] = [[None] * n for _ in range(n)]
    for top, left in ((0, 0), (0, n - 7), (n - 7, 0)):
        for r in range(-1, 8):
            for c in range(-1, 8):
                if 0 <= top + r < n and 0 <= left + c < n:
                    m[top + r][left + c] = int(max(abs(r - 3), abs(c - 3)) in (0, 1, 3))
    for r in _ALIGN[version - 1]:
        for c in _ALIGN[version - 1]:
            if m[r][c] is None:
                for i in range(-2, 3):
                    for j in range(-2, 3):
                        m[r + i][c + j] = int(max(abs(i), abs(j)) != 1)
    for i in range(8, n - 8):
        m[6][i] = m[i][6] = (i + 1) % 2
    form = [(8, i) for i in (0, 1, 2, 3, 4, 5, 7, 8)] + [(i, 8) for i in (7, 5, 4, 3, 2, 1, 0)]
    form2 = [(n - 1 - i, 8) for i in range(7)] + [(8, n - 8 + i) for i in range(8)]
    for r, c in form + form2:
        m[r][c] = 0
    m[n - 8][8] = 1
    if version >= 7:
        info = _check(version, 0x1F25, 12)
        for i in range(18):
            m[i // 3][n - 11 + i % 3] = m[n - 11 + i % 3][i // 3] = info >> i & 1
    free, up, c = [], True, n - 1
    while c > 0:
        c -= c == 6
        for r in (range(n - 1, -1, -1) if up else range(n)):
            free += [(r, x) for x in (c, c - 1) if m[r][x] is None]
        up, c = not up, c - 2
    best = None
    for k, mask in enumerate(_MASKS):
        t = [row[:] for row in m]
        for i, (r, c) in enumerate(free):
            t[r][c] = (int(flow[i]) if i < len(flow) else 0) ^ (not mask(r, c))
        code = _check(k, 0x537, 10) ^ 0x5412  # level M is 00
        for spots in (form, form2):
            for i, (r, c) in enumerate(spots):
                t[r][c] = code >> 14 - i & 1
        score = _penalty(t)
        if best is None or score < best[0]:
            best = score, t
    return tuple(tuple(row) for row in best[1])


def svg(text: str, dark: str = "#14213d") -> str:
    m = matrix(text)
    n = len(m) + 8
    path = "".join(f"M{c + 4} {r + 4}h1v1h-1z" for r, row in enumerate(m) for c, x in enumerate(row) if x)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {n} {n}" shape-rendering="crispEdges" role="img" aria-label="QR code"><path fill="#fff" d="M0 0h{n}v{n}H0z"/><path fill="{dark}" d="{path}"/></svg>'

from __future__ import annotations

from dataclasses import dataclass
from html import escape


@dataclass(frozen=True, slots=True)
class _QrSpec:
    version: int
    data_codewords: int
    ecc_codewords: int
    alignment_positions: tuple[int, ...]

    @property
    def size(self) -> int:
        return 21 + 4 * (self.version - 1)


_SPECS = (
    _QrSpec(version=1, data_codewords=19, ecc_codewords=7, alignment_positions=()),
    _QrSpec(version=2, data_codewords=34, ecc_codewords=10, alignment_positions=(6, 18)),
    _QrSpec(version=3, data_codewords=55, ecc_codewords=15, alignment_positions=(6, 22)),
    _QrSpec(version=4, data_codewords=80, ecc_codewords=20, alignment_positions=(6, 26)),
    _QrSpec(version=5, data_codewords=108, ecc_codewords=26, alignment_positions=(6, 30)),
)

_FORMAT_XOR_MASK = 0x5412
_FORMAT_POLYNOMIAL = 0x537
_BYTE_MODE_INDICATOR = 0b0100
_ERROR_CORRECTION_LEVEL_L = 0b01
_QUIET_ZONE = 4


def qr_svg_for_text(text: str, *, scale: int = 6) -> str:
    data = text.encode("utf-8")
    spec = _select_spec(data)
    codewords = _encode_codewords(data, spec)
    matrix, function_modules = _draw_function_patterns(spec)
    _place_data_bits(matrix, function_modules, _bytes_to_bits(codewords))

    best_matrix: list[list[bool]] | None = None
    best_penalty: int | None = None
    for mask in range(8):
        candidate = [row[:] for row in matrix]
        _apply_mask(candidate, function_modules, mask)
        _draw_format_bits(candidate, function_modules, mask)
        penalty = _penalty_score(candidate)
        if best_penalty is None or penalty < best_penalty:
            best_penalty = penalty
            best_matrix = candidate

    if best_matrix is None:
        raise ValueError("could not generate QR matrix")
    return _matrix_to_svg(best_matrix, scale=scale, title=text)


def _select_spec(data: bytes) -> _QrSpec:
    for spec in _SPECS:
        bit_capacity = spec.data_codewords * 8
        required_bits = 4 + 8 + len(data) * 8
        if required_bits <= bit_capacity:
            return spec
    raise ValueError("phone URL is too long for the built-in QR generator")


def _encode_codewords(data: bytes, spec: _QrSpec) -> bytes:
    bits: list[int] = []
    _append_bits(bits, _BYTE_MODE_INDICATOR, 4)
    _append_bits(bits, len(data), 8)
    for byte in data:
        _append_bits(bits, byte, 8)

    capacity_bits = spec.data_codewords * 8
    terminator_bits = min(4, capacity_bits - len(bits))
    bits.extend([0] * terminator_bits)
    while len(bits) % 8:
        bits.append(0)

    data_codewords = _bits_to_bytes(bits)
    pad = 0xEC
    while len(data_codewords) < spec.data_codewords:
        data_codewords.append(pad)
        pad = 0x11 if pad == 0xEC else 0xEC

    ecc = _reed_solomon_ecc(data_codewords, spec.ecc_codewords)
    return bytes(data_codewords + ecc)


def _append_bits(bits: list[int], value: int, width: int) -> None:
    for shift in range(width - 1, -1, -1):
        bits.append((value >> shift) & 1)


def _bits_to_bytes(bits: list[int]) -> list[int]:
    result: list[int] = []
    for index in range(0, len(bits), 8):
        value = 0
        for bit in bits[index : index + 8]:
            value = (value << 1) | bit
        result.append(value)
    return result


def _bytes_to_bits(data: bytes) -> list[int]:
    bits: list[int] = []
    for byte in data:
        _append_bits(bits, byte, 8)
    return bits


def _draw_function_patterns(spec: _QrSpec) -> tuple[list[list[bool]], list[list[bool]]]:
    size = spec.size
    matrix = [[False for _ in range(size)] for _ in range(size)]
    function_modules = [[False for _ in range(size)] for _ in range(size)]

    _draw_finder(matrix, function_modules, 0, 0)
    _draw_finder(matrix, function_modules, size - 7, 0)
    _draw_finder(matrix, function_modules, 0, size - 7)
    _draw_timing(matrix, function_modules)
    _draw_alignment(matrix, function_modules, spec.alignment_positions)
    _set_function(matrix, function_modules, 8, size - 8, True)
    _reserve_format_areas(matrix, function_modules)
    return matrix, function_modules


def _draw_finder(
    matrix: list[list[bool]],
    function_modules: list[list[bool]],
    x: int,
    y: int,
) -> None:
    size = len(matrix)
    for dy in range(-1, 8):
        for dx in range(-1, 8):
            xx = x + dx
            yy = y + dy
            if not (0 <= xx < size and 0 <= yy < size):
                continue
            value = (
                0 <= dx <= 6
                and 0 <= dy <= 6
                and (
                    dx in {0, 6}
                    or dy in {0, 6}
                    or (2 <= dx <= 4 and 2 <= dy <= 4)
                )
            )
            _set_function(matrix, function_modules, xx, yy, value)


def _draw_timing(matrix: list[list[bool]], function_modules: list[list[bool]]) -> None:
    size = len(matrix)
    for index in range(8, size - 8):
        value = index % 2 == 0
        _set_function(matrix, function_modules, index, 6, value)
        _set_function(matrix, function_modules, 6, index, value)


def _draw_alignment(
    matrix: list[list[bool]],
    function_modules: list[list[bool]],
    positions: tuple[int, ...],
) -> None:
    if not positions:
        return
    size = len(matrix)
    for cy in positions:
        for cx in positions:
            if function_modules[cy][cx]:
                continue
            if (cx < 9 and cy < 9) or (cx > size - 10 and cy < 9) or (cx < 9 and cy > size - 10):
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    value = max(abs(dx), abs(dy)) == 2 or (dx == 0 and dy == 0)
                    _set_function(matrix, function_modules, cx + dx, cy + dy, value)


def _reserve_format_areas(
    matrix: list[list[bool]],
    function_modules: list[list[bool]],
) -> None:
    for x, y in _format_coordinates(len(matrix)):
        _set_function(matrix, function_modules, x, y, False)


def _set_function(
    matrix: list[list[bool]],
    function_modules: list[list[bool]],
    x: int,
    y: int,
    value: bool,
) -> None:
    matrix[y][x] = value
    function_modules[y][x] = True


def _place_data_bits(
    matrix: list[list[bool]],
    function_modules: list[list[bool]],
    bits: list[int],
) -> None:
    size = len(matrix)
    bit_index = 0
    upward = True
    x = size - 1
    while x > 0:
        if x == 6:
            x -= 1
        rows = range(size - 1, -1, -1) if upward else range(size)
        for y in rows:
            for dx in (0, 1):
                xx = x - dx
                if function_modules[y][xx]:
                    continue
                matrix[y][xx] = bit_index < len(bits) and bits[bit_index] == 1
                bit_index += 1
        upward = not upward
        x -= 2


def _apply_mask(
    matrix: list[list[bool]],
    function_modules: list[list[bool]],
    mask: int,
) -> None:
    size = len(matrix)
    for y in range(size):
        for x in range(size):
            if function_modules[y][x]:
                continue
            if _mask_bit(mask, x, y):
                matrix[y][x] = not matrix[y][x]


def _mask_bit(mask: int, x: int, y: int) -> bool:
    if mask == 0:
        return (x + y) % 2 == 0
    if mask == 1:
        return y % 2 == 0
    if mask == 2:
        return x % 3 == 0
    if mask == 3:
        return (x + y) % 3 == 0
    if mask == 4:
        return (y // 2 + x // 3) % 2 == 0
    if mask == 5:
        return (x * y) % 2 + (x * y) % 3 == 0
    if mask == 6:
        return ((x * y) % 2 + (x * y) % 3) % 2 == 0
    if mask == 7:
        return ((x + y) % 2 + (x * y) % 3) % 2 == 0
    raise ValueError(f"unknown QR mask: {mask}")


def _draw_format_bits(
    matrix: list[list[bool]],
    function_modules: list[list[bool]],
    mask: int,
) -> None:
    bits = _format_bits(mask)
    for index, (x, y) in enumerate(_format_coordinates(len(matrix))):
        _set_function(matrix, function_modules, x, y, ((bits >> (index % 15)) & 1) == 1)


def _format_coordinates(size: int) -> list[tuple[int, int]]:
    first = [
        (8, 0),
        (8, 1),
        (8, 2),
        (8, 3),
        (8, 4),
        (8, 5),
        (8, 7),
        (8, 8),
        (7, 8),
        (5, 8),
        (4, 8),
        (3, 8),
        (2, 8),
        (1, 8),
        (0, 8),
    ]
    second = [(size - 1 - index, 8) for index in range(8)]
    second.extend((8, size - 15 + index) for index in range(8, 15))
    return first + second


def _format_bits(mask: int) -> int:
    value = (_ERROR_CORRECTION_LEVEL_L << 3) | mask
    remainder = value << 10
    for shift in range(14, 9, -1):
        if ((remainder >> shift) & 1) != 0:
            remainder ^= _FORMAT_POLYNOMIAL << (shift - 10)
    return ((value << 10) | remainder) ^ _FORMAT_XOR_MASK


def _penalty_score(matrix: list[list[bool]]) -> int:
    return (
        _same_color_run_penalty(matrix)
        + _block_penalty(matrix)
        + _finder_pattern_penalty(matrix)
        + _dark_ratio_penalty(matrix)
    )


def _same_color_run_penalty(matrix: list[list[bool]]) -> int:
    total = 0
    for row in matrix:
        total += _line_run_penalty(row)
    for x in range(len(matrix)):
        total += _line_run_penalty([matrix[y][x] for y in range(len(matrix))])
    return total


def _line_run_penalty(line: list[bool]) -> int:
    total = 0
    run_color = line[0]
    run_length = 1
    for value in line[1:]:
        if value == run_color:
            run_length += 1
            continue
        if run_length >= 5:
            total += 3 + (run_length - 5)
        run_color = value
        run_length = 1
    if run_length >= 5:
        total += 3 + (run_length - 5)
    return total


def _block_penalty(matrix: list[list[bool]]) -> int:
    total = 0
    size = len(matrix)
    for y in range(size - 1):
        for x in range(size - 1):
            value = matrix[y][x]
            if (
                matrix[y][x + 1] == value
                and matrix[y + 1][x] == value
                and matrix[y + 1][x + 1] == value
            ):
                total += 3
    return total


def _finder_pattern_penalty(matrix: list[list[bool]]) -> int:
    total = 0
    pattern = [True, False, True, True, True, False, True, False, False, False, False]
    reverse = list(reversed(pattern))
    for row in matrix:
        total += _line_pattern_penalty(row, pattern, reverse)
    for x in range(len(matrix)):
        total += _line_pattern_penalty(
            [matrix[y][x] for y in range(len(matrix))],
            pattern,
            reverse,
        )
    return total


def _line_pattern_penalty(
    line: list[bool],
    pattern: list[bool],
    reverse: list[bool],
) -> int:
    total = 0
    for index in range(len(line) - len(pattern) + 1):
        window = line[index : index + len(pattern)]
        if window == pattern or window == reverse:
            total += 40
    return total


def _dark_ratio_penalty(matrix: list[list[bool]]) -> int:
    size = len(matrix)
    dark = sum(1 for row in matrix for value in row if value)
    percent = dark * 100 / (size * size)
    return int(abs(percent - 50) // 5) * 10


def _matrix_to_svg(matrix: list[list[bool]], *, scale: int, title: str) -> str:
    size = len(matrix)
    view_size = size + _QUIET_ZONE * 2
    path_parts: list[str] = []
    for y, row in enumerate(matrix):
        for x, value in enumerate(row):
            if value:
                path_parts.append(f"M{x + _QUIET_ZONE},{y + _QUIET_ZONE}h1v1h-1z")
    path = "".join(path_parts)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" role="img" '
        f'aria-label="Phone URL QR code" viewBox="0 0 {view_size} {view_size}" '
        f'width="{view_size * scale}" height="{view_size * scale}" shape-rendering="crispEdges">'
        f"<title>{escape(title)}</title>"
        f'<rect width="100%" height="100%" fill="#fff"/>'
        f'<path d="{path}" fill="#000"/>'
        "</svg>"
    )


def _reed_solomon_ecc(data: list[int], degree: int) -> list[int]:
    generator = _rs_generator(degree)
    remainder = [0] * degree
    for byte in data:
        factor = byte ^ remainder[0]
        remainder = remainder[1:] + [0]
        for index, coefficient in enumerate(generator):
            remainder[index] ^= _gf_multiply(coefficient, factor)
    return remainder


def _rs_generator(degree: int) -> list[int]:
    polynomial = [1]
    for index in range(degree):
        root = _GF_EXP[index]
        next_polynomial = [0] * (len(polynomial) + 1)
        for coefficient_index, coefficient in enumerate(polynomial):
            next_polynomial[coefficient_index] ^= coefficient
            next_polynomial[coefficient_index + 1] ^= _gf_multiply(coefficient, root)
        polynomial = next_polynomial
    return polynomial[1:]


def _gf_multiply(left: int, right: int) -> int:
    if left == 0 or right == 0:
        return 0
    return _GF_EXP[_GF_LOG[left] + _GF_LOG[right]]


def _build_gf_tables() -> tuple[list[int], list[int]]:
    exp = [0] * 512
    log = [0] * 256
    value = 1
    for index in range(255):
        exp[index] = value
        log[value] = index
        value <<= 1
        if value & 0x100:
            value ^= 0x11D
    for index in range(255, 512):
        exp[index] = exp[index - 255]
    return exp, log


_GF_EXP, _GF_LOG = _build_gf_tables()

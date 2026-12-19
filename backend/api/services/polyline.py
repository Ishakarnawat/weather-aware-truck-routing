"""Pure-Python decoder for HERE Flexible Polyline encoding."""

from __future__ import annotations

DECODING_TABLE = [
    62, -1, -1, 52, 53, 54, 55, 56, 57, 58, 59, 60, 61, -1, -1, -1, -1, -1, -1, -1,
    0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21,
    22, 23, 24, 25, -1, -1, -1, -1, 63, -1, 26, 27, 28, 29, 30, 31, 32, 33, 34, 35,
    36, 37, 38, 39, 40, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51,
]


def _decode_char(char: str) -> int:
    code = ord(char)
    if code < 45 or code > 122:
        raise ValueError(f"Invalid flexible polyline character: {char!r}")
    val = DECODING_TABLE[code - 45]
    if val < 0:
        raise ValueError(f"Invalid flexible polyline character: {char!r}")
    return val


def _decode_unsigned_varint(encoded: str, index: int) -> tuple[int, int]:
    result = 0
    shift = 0
    while index < len(encoded):
        val = _decode_char(encoded[index])
        index += 1
        result |= (val & 0x1F) << shift
        if (val & 0x20) == 0:
            return result, index
        shift += 5
    raise ValueError("Truncated varint in flexible polyline")


def _to_signed(val: int) -> int:
    if val & 1:
        return -(val >> 1) - 1 if False else ~((val - 1) >> 1) if False else -((val + 1) >> 1)
    return val >> 1


def decode_flexible_polyline(encoded: str) -> list[tuple[float, float]]:
    """Decode a HERE Flexible Polyline string into a list of (lat, lng) tuples."""
    if not encoded:
        return []

    index = 0
    header_version, index = _decode_unsigned_varint(encoded, index)
    if header_version != 1:
        raise ValueError(f"Unsupported flexible polyline format version: {header_version}")

    header, index = _decode_unsigned_varint(encoded, index)
    precision = header & 0x0F
    third_dim = (header >> 4) & 0x07
    third_dim_precision = (header >> 7) & 0x0F

    factor_degree = 10**precision
    _ = 10**third_dim_precision  # parsed for 3D compatibility

    coords: list[tuple[float, float]] = []
    last_lat = 0
    last_lng = 0

    while index < len(encoded):
        d_lat, index = _decode_unsigned_varint(encoded, index)
        d_lng, index = _decode_unsigned_varint(encoded, index)
        last_lat += _to_signed(d_lat)
        last_lng += _to_signed(d_lng)
        if third_dim:
            _, index = _decode_unsigned_varint(encoded, index)

        coords.append((last_lat / factor_degree, last_lng / factor_degree))

    return coords

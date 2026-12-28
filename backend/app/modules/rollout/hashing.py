"""Assignment of users to buckets, as specified in docs/architecture/evaluation.md.

SDKs implement the same algorithm. Changing it would silently move users in and out
of every running rollout.
"""

BUCKET_COUNT = 100
_MASK = 0xFFFFFFFF


def get_bucket(flag_key: str, user_id: str) -> int:
    """Return the user's permanent bucket, 0 to 99, for this flag."""
    # Flag keys cannot contain ":", so two different pairs never form the same text.
    return murmur3_32(f"{flag_key}:{user_id}".encode()) % BUCKET_COUNT


def murmur3_32(data: bytes) -> int:
    """MurmurHash3_x86_32 with seed 0, as an unsigned integer."""
    state = 0
    full_blocks_end = len(data) - len(data) % 4
    for start in range(0, full_blocks_end, 4):
        state ^= _scramble(int.from_bytes(data[start : start + 4], "little"))
        state = _rotate_left(state, 13)
        state = (state * 5 + 0xE6546B64) & _MASK

    # The last 0 to 3 bytes. Zero remaining bytes leave the state unchanged.
    state ^= _scramble(int.from_bytes(data[full_blocks_end:], "little"))

    state ^= len(data)
    state ^= state >> 16
    state = (state * 0x85EBCA6B) & _MASK
    state ^= state >> 13
    state = (state * 0xC2B2AE35) & _MASK
    state ^= state >> 16
    return state


def _scramble(block: int) -> int:
    block = (block * 0xCC9E2D51) & _MASK
    block = _rotate_left(block, 15)
    return (block * 0x1B873593) & _MASK


def _rotate_left(value: int, bits: int) -> int:
    # Python integers have no fixed size, so the mask imitates 32-bit overflow.
    return ((value << bits) | (value >> (32 - bits))) & _MASK

import json
from typing import Any

import pytest

from app.core.config import BACKEND_DIR
from app.modules.rollout.hashing import BUCKET_COUNT, get_bucket, murmur3_32

SPEC = json.loads((BACKEND_DIR.parent / "spec/hash-vectors.json").read_text(encoding="utf-8"))
USERS = [f"user_{number}" for number in range(20_000)]


@pytest.mark.parametrize("vector", SPEC["vectors"], ids=lambda vector: vector["user_id"][:20])
def test_matches_shared_vectors(vector: dict[str, Any]) -> None:
    text = f"{vector['flag_key']}:{vector['user_id']}"
    assert murmur3_32(text.encode()) == vector["hash"]
    assert get_bucket(vector["flag_key"], vector["user_id"]) == vector["bucket"]


def test_users_are_spread_evenly() -> None:
    counts = [0] * BUCKET_COUNT
    for user in USERS:
        counts[get_bucket("new_payment_gateway", user)] += 1
    # Chi-squared with 99 degrees of freedom; a fair spread exceeds 149 once in 1,000.
    expected = len(USERS) / BUCKET_COUNT
    assert sum((count - expected) ** 2 / expected for count in counts) < 149


def test_flags_choose_different_users() -> None:
    first = {user for user in USERS if get_bucket("flag-a", user) < 20}
    both = {user for user in first if get_bucket("flag-b", user) < 20}
    # Independent flags share about 20% of the first group.
    assert 0.17 < len(both) / len(first) < 0.23

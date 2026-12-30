"""Slows down password guessing."""

import hashlib
import logging

from redis import Redis
from redis.exceptions import RedisError

from app.core.errors import TooManyAttemptsError

logger = logging.getLogger(__name__)

WINDOW_SECONDS = 15 * 60
# The first limit stops one attacker without locking out the owner, who usually has
# another address. The second stops an attacker who uses many addresses.
ATTEMPTS_PER_ADDRESS = 10
ATTEMPTS_PER_ACCOUNT = 100


class LoginThrottle:
    def __init__(self, redis: Redis, email: str, address: str) -> None:
        account = hashlib.sha256(email.encode()).hexdigest()[:32]
        self._redis = redis
        self._limits = {
            f"configmesh:login:{account}:{address}": ATTEMPTS_PER_ADDRESS,
            f"configmesh:login:{account}": ATTEMPTS_PER_ACCOUNT,
        }

    def count_attempt(self) -> None:
        """Count before checking the password, so parallel attempts cannot slip through."""
        try:
            for key, limit in self._limits.items():
                with self._redis.pipeline() as pipeline:
                    pipeline.incr(key)
                    pipeline.expire(key, WINDOW_SECONDS, nx=True)
                    attempts = pipeline.execute()[0]
                if attempts > limit:
                    raise TooManyAttemptsError(WINDOW_SECONDS)
        except RedisError as error:
            # Being unable to log in during an incident would be worse.
            logger.warning("Login attempts are not limited: %s", type(error).__name__)

    def reset(self) -> None:
        """Forget the attempts after a successful login."""
        try:
            self._redis.delete(*self._limits)
        except RedisError:
            pass

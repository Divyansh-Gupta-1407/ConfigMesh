"""User Service: knows who the users are. Knows nothing about feature flags."""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel


class User(BaseModel):
    id: str
    country: str
    plan: str
    groups: list[str]


def _sample_user(number: int) -> User:
    return User(
        id=f"user_{number}",
        country="IN" if number % 2 else "US",
        plan="pro" if number % 5 == 0 else "free",
        groups=["beta"] if number % 10 == 0 else [],
    )


USERS = {user.id: user for user in map(_sample_user, range(1, 101))}

app = FastAPI(title="User Service")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/users/{user_id}")
def get_user(user_id: str) -> User:
    user = USERS.get(user_id)
    if user is None:
        raise HTTPException(404, "User not found")
    return user

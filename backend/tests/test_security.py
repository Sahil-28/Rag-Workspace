import jwt

from rag_backend.auth.security import (
    JWT_ALGORITHM,
    JWT_SECRET,
    create_access_token,
    hash_password,
    verify_password,
)


def test_password_hash_verifies_only_original_password():
    hashed = hash_password("correct horse battery staple")

    assert hashed != "correct horse battery staple"
    assert verify_password("correct horse battery staple", hashed)
    assert not verify_password("incorrect password", hashed)


def test_access_token_contains_user_id_and_expiry():
    token = create_access_token(123)

    claims = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
    assert claims["sub"] == "123"
    assert "exp" in claims


from unittest.mock import Mock, patch

import jwt
import pytest

from fastapi import HTTPException
from pydantic import ValidationError

from app.core.security import (
    ALGORITHM,
    settings,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)

from app.schemas.auth import UserRegister

from app.api.v1.conversations import (
    create_conversation_message,
)

from app.api.v1.auth import login_user

def test_password_hashing():
    password = "TestPassword123!"
    hashed = hash_password(password)

    assert hashed != password
    assert verify_password(password, hashed)
    assert not verify_password("incorrect", hashed)

def test_valid_jwt():
    token = create_access_token("123")

    payload = decode_access_token(token)

    assert payload["sub"] == "123"
    assert "exp" in payload

def test_expired_jwt():
    token = create_access_token(
        "123",
        expires_minutes=-1,
    )

    with pytest.raises(jwt.ExpiredSignatureError):
        decode_access_token(token)

def test_jwt_without_expiration():
    token = jwt.encode(
        {"sub": "123"},
        settings.jwt_secret_key,
        algorithm=ALGORITHM,
    )

    with pytest.raises(jwt.MissingRequiredClaimError):
        decode_access_token(token)

def test_jwt_without_subject():
    token = jwt.encode(
        {"exp": 4102444800},
        settings.jwt_secret_key,
        algorithm=ALGORITHM,
    )

    with pytest.raises(jwt.MissingRequiredClaimError):
        decode_access_token(token)

def test_jwt_invalid_signature():
    token = jwt.encode(
        {
            "sub": "123",
            "exp": 4102444800,
        },
        "invalid-signing-key-for-testing-only-123456",
        algorithm=ALGORITHM,
    )

    with pytest.raises(jwt.InvalidSignatureError):
        decode_access_token(token)

@pytest.mark.parametrize(
    "password",
    ["", "1234567", "a" * 129],
)
def test_invalid_registration_password(password):
    with pytest.raises(ValidationError):
        UserRegister(
            email="security@example.com",
            full_name="Security Test",
            password=password,
        )

@pytest.mark.parametrize(
    "name",
    ["", "   ", "a" * 151],
)
def test_invalid_registration_name(name):
    with pytest.raises(ValidationError):
        UserRegister(
            email="security@example.com",
            full_name=name,
            password="TestPassword123!",
        )

def test_registration_name_is_trimmed():
    user = UserRegister(
        email="security@example.com",
        full_name="  Security Test  ",
        password="TestPassword123!",
    )

    assert user.full_name == "Security Test"

@pytest.mark.parametrize(
    "role",
    ["assistant", "system", "tool"],
)
def test_client_cannot_impersonate_assistant(role):
    with patch(
        "app.api.v1.conversations.get_conversation",
        return_value=Mock(),
    ):
        with patch(
            "app.api.v1.conversations.add_message"
        ) as add_message:
            with pytest.raises(HTTPException) as exc:
                create_conversation_message(
                    conversation_id=1,
                    role=role,
                    content="Untrusted message",
                    current_user=Mock(id=1),
                    db=Mock(),
                )

            assert exc.value.status_code == 400
            add_message.assert_not_called()

def test_oversized_conversation_message():
    with patch(
        "app.api.v1.conversations.get_conversation",
        return_value=Mock(),
    ):
        with patch(
            "app.api.v1.conversations.add_message"
        ) as add_message:
            with pytest.raises(HTTPException) as exc:
                create_conversation_message(
                    conversation_id=1,
                    role="user",
                    content="a" * 20001,
                    current_user=Mock(id=1),
                    db=Mock(),
                )

            assert exc.value.status_code == 400
            add_message.assert_not_called()

def test_valid_user_message():
    with patch(
        "app.api.v1.conversations.get_conversation",
        return_value=Mock(),
    ):
        with patch(
            "app.api.v1.conversations.add_message"
        ) as add_message:
            create_conversation_message(
                conversation_id=1,
                role="user",
                content="Explain this repository",
                current_user=Mock(id=1),
                db=Mock(),
            )

            add_message.assert_called_once()

def test_unowned_conversation_is_rejected():
    with patch(
        "app.api.v1.conversations.get_conversation",
        return_value=None,
    ):
        with patch(
            "app.api.v1.conversations.add_message"
        ) as add_message:
            with pytest.raises(HTTPException) as exc:
                create_conversation_message(
                    conversation_id=99,
                    role="user",
                    content="Unauthorized message",
                    current_user=Mock(id=2),
                    db=Mock(),
                )

            assert exc.value.status_code == 404
            add_message.assert_not_called()

@pytest.mark.parametrize(
    "username,password",
    [
        ("a" * 256, "ValidPassword123!"),
        ("security@example.com", "a" * 129),
    ],
)
def test_oversized_login_credentials(username, password):
    db = Mock()

    form = Mock(
        username=username,
        password=password,
    )

    with pytest.raises(HTTPException) as exc:
        login_user(
            request=Mock(),
            form_data=form,
            db=db,
        )

    assert exc.value.status_code == 401
    db.scalar.assert_not_called()
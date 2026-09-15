"""
RS256 keypair management — CLAUDE.md §2: "The private signing key never
leaves auth-service." Generated once into a Docker volume on first boot
(idempotent — subsequent restarts load the existing key rather than
rotating it), and never transmitted anywhere. Only the derived public JWKS
is ever exposed, via the `/auth/.well-known/jwks.json` route.
"""
from __future__ import annotations

import base64
import os

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from app.auth.config import settings


def _generate_keypair() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


def load_or_generate_keys() -> tuple[rsa.RSAPrivateKey, rsa.RSAPublicKey]:
    priv_path = settings.private_key_path
    pub_path = settings.public_key_path
    os.makedirs(os.path.dirname(priv_path), exist_ok=True)

    if os.path.exists(priv_path):
        with open(priv_path, "rb") as f:
            private_key = serialization.load_pem_private_key(f.read(), password=None)
    else:
        private_key = _generate_keypair()
        with open(priv_path, "wb") as f:
            f.write(
                private_key.private_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PrivateFormat.PKCS8,
                    encryption_algorithm=serialization.NoEncryption(),
                )
            )
        os.chmod(priv_path, 0o600)

    public_key = private_key.public_key()
    with open(pub_path, "wb") as f:
        f.write(
            public_key.public_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        )

    return private_key, public_key


def _b64url_uint(value: int) -> str:
    raw = value.to_bytes((value.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def build_jwks(public_key: rsa.RSAPublicKey) -> dict:
    """Publishes ONLY the public key — see module docstring."""
    numbers = public_key.public_numbers()
    return {
        "keys": [
            {
                "kty": "RSA",
                "use": "sig",
                "alg": "RS256",
                "kid": settings.jwt_kid,
                "n": _b64url_uint(numbers.n),
                "e": _b64url_uint(numbers.e),
            }
        ]
    }

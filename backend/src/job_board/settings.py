"""The settings of the web service, of scoring and of the migrations, each checked as it is read.

Invariant: a refusal says what form a setting must have and never repeats its
value, which may be a secret.
"""

import base64
import re
from pathlib import Path
from typing import Annotated
from urllib.parse import urlsplit

from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    PublicFormat,
    load_pem_public_key,
)
from pydantic import PlainSerializer, SecretBytes, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy import make_url
from sqlalchemy.exc import ArgumentError

EXPECTED_FORM = "postgresql://user:password@host:port/database"
ACCEPTED_SCHEMES = frozenset({"postgresql", "postgres", "postgresql+psycopg"})
DRIVER_SCHEME = "postgresql+psycopg"

ISSUER_REFUSAL = (
    "CLERK_ISSUER must be the https address of your Clerk instance, "
    "such as https://your-app.clerk.accounts.dev, with no path"
)
KEY_REFUSAL = (
    "CLERK_JWT_KEY must be the PEM public key from your Clerk instance's API keys page, "
    "from -----BEGIN PUBLIC KEY----- to -----END PUBLIC KEY-----"
)
PARTIES_REFUSAL = (
    "CLERK_AUTHORIZED_PARTIES must be one or more comma-separated origins of the "
    "form scheme://host[:port], such as http://localhost:5173"
)
ENCRYPTION_KEY_BYTES = 32  # AES-256
ENCRYPTION_KEY_REFUSAL = (
    "MODEL_KEY_ENCRYPTION_KEY must be 32 random bytes in URL-safe base64; make one with "
    "python3 -c 'import base64, secrets; "
    "print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())'"
)

PAGES_REFUSAL = (
    "PAGES_DIRECTORY must be the folder of the front end's build, the one that holds index.html"
)


def sqlalchemy_url(url: str) -> str:
    """The database URL as SQLAlchemy needs it, naming the psycopg driver.

    Hosts hand out ``postgresql://`` and ``postgres://`` URLs, so both are
    accepted, as is the driver's own form. Any other scheme, a URL without a
    host or a database, or one that SQLAlchemy cannot parse, is refused with a
    message that names DATABASE_URL and the form expected but never the value,
    which carries a password.
    """
    refusal = ValueError(f"DATABASE_URL must have the form {EXPECTED_FORM}")
    scheme, separator, rest = url.strip().partition("://")
    if not separator or scheme.lower() not in ACCEPTED_SCHEMES:
        raise refusal
    converted = f"{DRIVER_SCHEME}://{rest}"
    try:
        parsed = make_url(converted)
    except ArgumentError, ValueError:
        raise refusal from None  # SQLAlchemy's own message quotes part of the URL
    if not parsed.host or not parsed.database:
        raise refusal
    return converted


DEFAULT_PORTS = {"http": 80, "https": 443}
# A name or an IPv4 address, or an IPv6 address, which alone holds a colon.
HOST = re.compile(r"[a-z0-9._-]+|[0-9a-f:.]+")


def origin(value: str, schemes: frozenset[str]) -> str | None:
    """``scheme://host[:port]`` in lower case, as browsers and Clerk write it.

    A scheme's default port is dropped, since neither writes it. None for
    anything else: another scheme, a path beyond a trailing slash, a query, a
    fragment, a user name, a port that is not a number, or a host that holds a
    wildcard or a letter outside ASCII, which a browser writes in its ``xn--``
    form. Clerk writes the issuer and the requesting origin in this form, and
    the token check compares them as exact strings, so a value that only looks
    alike would refuse every sign-in.
    """
    try:
        parts = urlsplit(value.strip())
        port = parts.port
    except ValueError:
        return None
    host = parts.hostname or ""
    if (
        parts.scheme not in schemes
        or HOST.fullmatch(host) is None
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
        or parts.username is not None
    ):
        return None
    if ":" in host:
        host = f"[{host}]"
    if port is None or port == DEFAULT_PORTS[parts.scheme]:
        return f"{parts.scheme}://{host}"
    return f"{parts.scheme}://{host}:{port}"


def pem(key: RSAPublicKey) -> str:
    return key.public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode()


class DatabaseSettings(BaseSettings):
    """The database URL alone, for the migrations and for the function that
    queues people for scoring.

    Read from the environment, then from a .env file in the working directory;
    the scheduled functions pass the value instead. The database URL carries a
    password, so it is a secret: its repr, str and serialized forms are masked,
    only ``get_secret_value()`` reveals it, and a validation error never
    repeats it.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    database_url: SecretStr

    @field_validator("database_url")
    @classmethod
    def _name_the_driver(cls, value: SecretStr) -> SecretStr:
        return SecretStr(sqlalchemy_url(value.get_secret_value()))


class ScoringSettings(DatabaseSettings):
    """What scoring needs, by the command or by its scheduled function: the
    database URL and the model key encryption key.

    The model key encryption key seals each person's model key in the
    database; losing it means everyone enters their key again.
    """

    model_key_encryption_key: SecretBytes

    @field_validator("model_key_encryption_key", mode="before")
    @classmethod
    def _decode_the_encryption_key(cls, value: object) -> bytes:
        # Strict decoding, so a mistyped character is refused rather than
        # silently dropped; the refusal never repeats the value.
        try:
            key = base64.b64decode(str(value).strip(), altchars=b"-_", validate=True)
        except ValueError:
            raise ValueError(ENCRYPTION_KEY_REFUSAL) from None
        if len(key) != ENCRYPTION_KEY_BYTES:
            raise ValueError(ENCRYPTION_KEY_REFUSAL)
        return key


class Settings(ScoringSettings):
    """Every setting of the web service. It refuses to start without the
    database, the encryption key or any of the three Clerk settings; the pages'
    folder is optional.

    The Clerk settings say whose session tokens to accept: the instance that
    issues them, the public key that signs them, and the origins of the pages
    allowed to send them.
    """

    model_config = SettingsConfigDict(arbitrary_types_allowed=True)

    clerk_issuer: str
    clerk_jwt_key: Annotated[RSAPublicKey, NoDecode, PlainSerializer(pem, return_type=str)]
    clerk_authorized_parties: Annotated[frozenset[str], NoDecode]

    @field_validator("clerk_issuer")
    @classmethod
    def _issuer_origin(cls, value: str) -> str:
        issuer = origin(value, frozenset({"https"}))
        if issuer is None:
            raise ValueError(ISSUER_REFUSAL)
        return issuer

    @field_validator("clerk_jwt_key", mode="before")
    @classmethod
    def _parse_the_key_once(cls, value: object) -> RSAPublicKey:
        # Parsed here, at start, so a bad key stops the service instead of
        # refusing every request; the refusal never repeats the value.
        try:
            key = load_pem_public_key(str(value).strip().encode())
        except ValueError:
            raise ValueError(KEY_REFUSAL) from None
        if not isinstance(key, RSAPublicKey):  # Clerk signs with RS256, which needs RSA
            raise ValueError(KEY_REFUSAL)
        return key

    @field_validator("clerk_authorized_parties", mode="before")
    @classmethod
    def _split_the_origins(cls, value: object) -> frozenset[str]:
        items = [item for item in str(value).split(",") if item.strip()]
        origins = [origin(item, frozenset({"http", "https"})) for item in items]
        if not origins or None in origins:
            raise ValueError(PARTIES_REFUSAL)
        return frozenset(item for item in origins if item is not None)

    # The front end's build, which pages.py serves beside the API; optional,
    # since in development the front end's own server serves the pages.
    pages_directory: Path | None = None

    @field_validator("pages_directory", mode="before")
    @classmethod
    def _blank_is_not_given(cls, value: object) -> object:
        # An .env file may list a setting with nothing after the equals sign.
        if isinstance(value, str):
            return value.strip() or None
        return value

    @field_validator("pages_directory")
    @classmethod
    def _holds_the_first_page(cls, value: Path | None) -> Path | None:
        # Looked at here, at start, so an image built without its pages stops
        # the service instead of answering every visitor that nothing is there.
        if value is not None and not (value / "index.html").is_file():
            raise ValueError(PAGES_REFUSAL)
        return value

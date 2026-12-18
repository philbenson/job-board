"""The test database behind a local server that speaks TLS, since the shared one speaks none.

It answers PostgreSQL's request for encryption as a server with a certificate
would, and passes what it decrypts to the real database. The certificate
vouches for nothing, which ``sslmode=require`` accepts.
"""

import asyncio
import contextlib
import ssl
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sqlalchemy import make_url

# The two requests a client may open with, each eight bytes: a length and a code.
ENCRYPTION_REQUEST = (8).to_bytes(4) + (80877103).to_bytes(4)
KERBEROS_REQUEST = (8).to_bytes(4) + (80877104).to_bytes(4)


def _certificate(folder: Path) -> ssl.SSLContext:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "db.example.com")])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    pem = folder / "certificate.pem"
    pem.write_bytes(
        certificate.public_bytes(serialization.Encoding.PEM)
        + key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(pem)
    return context


async def _pump(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    with contextlib.suppress(OSError):
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    writer.close()


@contextmanager
def encrypted_database(url: str, folder: Path) -> Iterator[str]:
    """The same database's address through the encrypting server, demanding encryption."""
    plain = make_url(url)
    context = _certificate(folder)

    async def forward(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        request = await reader.readexactly(8)
        if request == KERBEROS_REQUEST:
            writer.write(b"N")
            request = await reader.readexactly(8)
        if request != ENCRYPTION_REQUEST:  # a client that would go on in plain text
            writer.close()
            return
        writer.write(b"S")
        await writer.drain()
        await writer.start_tls(context)
        database = await asyncio.open_connection(plain.host, plain.port or 5432)
        await asyncio.gather(_pump(reader, database[1]), _pump(database[0], writer))

    loop = asyncio.new_event_loop()
    server = loop.run_until_complete(asyncio.start_server(forward, "127.0.0.1", 0))
    thread = threading.Thread(target=loop.run_forever)
    thread.start()
    try:
        yield plain.set(
            drivername="postgresql",
            host="127.0.0.1",
            port=server.sockets[0].getsockname()[1],
            query={"sslmode": "require"},
        ).render_as_string(hide_password=False)
    finally:

        async def stop() -> None:
            server.close()
            others = [task for task in asyncio.all_tasks() if task is not asyncio.current_task()]
            for task in others:
                task.cancel()
            await asyncio.gather(*others, return_exceptions=True)

        asyncio.run_coroutine_threadsafe(stop(), loop).result()
        loop.call_soon_threadsafe(loop.stop)
        thread.join()
        loop.close()

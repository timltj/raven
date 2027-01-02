"""A made-up authority for the made-up Claude API and the made-up sites, so that a real program trusts them."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

HOSTS = ["api.anthropic.com", "example.com", "page.test", "www.page.test", "other.test"]


def certificates(folder: Path) -> None:
    """A made-up authority, and a certificate of it for all sites."""
    now = datetime.now(UTC)

    def certificate(name: str, key: Any, issuer: str, issuer_key: Any, *more: Any) -> bytes:
        def called(text: str) -> x509.Name:
            return x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, text)])

        builder = x509.CertificateBuilder().subject_name(called(name)).issuer_name(called(issuer))
        builder = builder.public_key(key.public_key()).serial_number(x509.random_serial_number())
        builder = builder.not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=2))
        for each, critical in more:
            builder = builder.add_extension(each, critical)
        return builder.sign(issuer_key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM)

    top, site = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())
    names = x509.SubjectAlternativeName([x509.DNSName(host) for host in HOSTS])
    authority = (x509.BasicConstraints(ca=True, path_length=None), True)
    (folder / "ca.pem").write_bytes(certificate("Made up", top, "Made up", top, authority))
    (folder / "site.pem").write_bytes(certificate("page.test", site, "Made up", top, (names, False)))
    (folder / "site.key").write_bytes(
        site.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    for file in folder.iterdir():
        file.chmod(0o644)

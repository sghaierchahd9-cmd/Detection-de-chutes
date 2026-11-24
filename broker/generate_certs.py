"""Create a local project CA, the MQTT server certificate, and agent certificates."""

from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID


ROOT = Path(__file__).resolve().parents[1]
CERTS = ROOT / "certs"
AGENTS = ("vision_ch12", "verif", "securite", "isolement", "comm", "supervision")


def new_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=3072)


def subject(common_name):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])


def write_key(path, key):
    path.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )


def write_cert(path, cert):
    path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def issue_leaf(ca_name, ca_key, ca_cert, common_name, usages, sans=()):
    now = datetime.now(timezone.utc)
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject(common_name))
        .issuer_name(ca_name)
        .public_key((key := new_key()).public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=365))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=True,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=None,
                decipher_only=None,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage(usages), critical=False)
    )
    if sans:
        names = []
        for san in sans:
            try:
                names.append(x509.IPAddress(ip_address(san)))
            except ValueError:
                names.append(x509.DNSName(san))
        builder = builder.add_extension(x509.SubjectAlternativeName(names), critical=False)
    cert = builder.sign(ca_key, hashes.SHA256())
    return key, cert


def main():
    CERTS.mkdir(exist_ok=True)
    ca_key_path = CERTS / "ca.key"
    if ca_key_path.exists():
        raise SystemExit("Refusing to overwrite an existing CA key in certs/.")

    ca_key = new_key()
    ca_name = subject("GL3-MQTT-CA")
    now = datetime.now(timezone.utc)
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=3650))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=None,
                decipher_only=None,
            ),
            critical=True,
        )
        .sign(ca_key, hashes.SHA256())
    )
    write_key(ca_key_path, ca_key)
    write_cert(CERTS / "ca.crt", ca_cert)

    server_key, server_cert = issue_leaf(
        ca_name,
        ca_key,
        ca_cert,
        "mosquitto",
        [ExtendedKeyUsageOID.SERVER_AUTH],
        sans=("mosquitto", "localhost", "127.0.0.1"),
    )
    write_key(CERTS / "broker.key", server_key)
    write_cert(CERTS / "broker.crt", server_cert)

    for agent in AGENTS:
        client_key, client_cert = issue_leaf(
            ca_name, ca_key, ca_cert, agent, [ExtendedKeyUsageOID.CLIENT_AUTH]
        )
        write_key(CERTS / f"{agent}.key", client_key)
        write_cert(CERTS / f"{agent}.crt", client_cert)

    print("Generated CA, MQTT server certificate, and client certificates for:")
    print(", ".join(AGENTS))
    print(f"Files are in {CERTS}; private keys are excluded from Git.")


if __name__ == "__main__":
    main()

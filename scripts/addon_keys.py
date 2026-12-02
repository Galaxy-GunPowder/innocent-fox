"""Make Innocent Fox's add-on signing keys, once.

Innocent Fox trusts two roots for add-on signatures: Mozilla's, and this one. Mozilla's covers
every add-on from addons.mozilla.org; this one covers add-ons we stamp ourselves (sign_addon.py),
which never go to Mozilla.

  python scripts/addon_keys.py KEYDIR

writes into KEYDIR (kept private, never in this repo):
  root.key.pem      root private key: only used to make a new signing certificate
  root.crt.pem      root certificate: the public half, built into the browser
  signing.key.pem   signing private key: stamps add-ons
  signing.crt.pem   signing certificate, issued by the root

and copies root.crt.pem to the source tree as security/manager/ssl/addons-ifox.pem.
Refuses to overwrite keys that already exist: a new root breaks every add-on stamped before.
"""
import datetime
import shutil
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from common import SRC

ROOT_NAME = "Innocent Fox Add-ons Root"
SIGNING_NAME = "Innocent Fox Add-ons Signing"


def name(cn):
    return x509.Name([
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Innocent Fox"),
        x509.NameAttribute(NameOID.COMMON_NAME, cn),
    ])


def ca_cert(subject, subject_key, issuer, issuer_key, years, path_length):
    now = datetime.datetime(2026, 12, 1, tzinfo=datetime.timezone.utc)
    b = (x509.CertificateBuilder()
         .subject_name(subject).issuer_name(issuer)
         .public_key(subject_key.public_key())
         .serial_number(x509.random_serial_number())
         .not_valid_before(now).not_valid_after(now.replace(year=now.year + years))
         .add_extension(x509.BasicConstraints(ca=True, path_length=path_length), critical=True)
         .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False, key_encipherment=False,
                                      data_encipherment=False, key_agreement=False, key_cert_sign=True,
                                      crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
         .add_extension(x509.SubjectKeyIdentifier.from_public_key(subject_key.public_key()), critical=False))
    if path_length == 0:   # the signing CA: code signing only, like Mozilla's intermediate
        b = b.add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CODE_SIGNING]), critical=False)
    return b.sign(issuer_key, hashes.SHA256())


def write_key(path, key):
    path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                       serialization.NoEncryption()))


def main(keydir):
    keydir = Path(keydir)
    keydir.mkdir(parents=True, exist_ok=True)
    files = [keydir / f for f in ("root.key.pem", "root.crt.pem", "signing.key.pem", "signing.crt.pem")]
    if any(f.exists() for f in files):
        sys.exit(f"keys already in {keydir}: not overwriting (a new root breaks every add-on stamped before)")
    root_key = rsa.generate_private_key(public_exponent=65537, key_size=4096)
    root = ca_cert(name(ROOT_NAME), root_key, name(ROOT_NAME), root_key, 100, 1)
    signing_key = rsa.generate_private_key(public_exponent=65537, key_size=4096)
    signing = ca_cert(name(SIGNING_NAME), signing_key, root.subject, root_key, 50, 0)
    write_key(files[0], root_key)
    files[1].write_bytes(root.public_bytes(serialization.Encoding.PEM))
    write_key(files[2], signing_key)
    files[3].write_bytes(signing.public_bytes(serialization.Encoding.PEM))
    dst = SRC / "security/manager/ssl/addons-ifox.pem"
    shutil.copyfile(files[1], dst)
    print(f"keys in {keydir}; root certificate copied to {dst}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])

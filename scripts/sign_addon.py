"""Stamp an add-on with Innocent Fox's signing key, in the same format addons.mozilla.org uses.

  python scripts/sign_addon.py KEYDIR in.xpi|folder out.xpi

The add-on needs an id (browser_specific_settings.gecko.id): the stamp is made for that id
alone, as Mozilla's is. Innocent Fox treats a stamped add-on as privileged, so it may use
browser.ifox (the browser's own human-like actions); other browsers refuse it as unsigned.

The stamp: META-INF/manifest.mf lists a SHA-1 and SHA-256 of every file, META-INF/mozilla.sf
hashes that list, META-INF/mozilla.rsa is a PKCS#7 signature over mozilla.sf by a certificate
made for this add-on id, issued by our signing certificate, which our root issued.
"""
import base64
import datetime
import hashlib
import json
import sys
import zipfile
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import pkcs7
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

# Innocent Fox reads this unit as "stamped by us": privileged (XPIInstall getSignedStatus).
UNIT = "Innocent Fox Extensions"


def read_files(src):
    src = Path(src)
    if src.is_dir():
        files = {p.relative_to(src).as_posix(): p.read_bytes() for p in sorted(src.rglob("*")) if p.is_file()}
    else:
        with zipfile.ZipFile(src) as z:
            files = {n: z.read(n) for n in z.namelist() if not n.endswith("/")}
    return {n: b for n, b in files.items() if not n.upper().startswith("META-INF/")}


def addon_id(files):
    m = json.loads(files["manifest.json"].decode("utf-8-sig"))
    gecko = (m.get("browser_specific_settings") or m.get("applications") or {}).get("gecko") or {}
    if not gecko.get("id"):
        sys.exit("manifest.json has no browser_specific_settings.gecko.id")
    return gecko["id"]


def leaf(aid, signing_cert, signing_key):
    """A certificate for this add-on id only, issued by our signing certificate."""
    cn = aid if len(aid) <= 64 else hashlib.sha256(aid.encode()).hexdigest()   # Firefox's rule for long ids
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    cert = (x509.CertificateBuilder()
            .subject_name(x509.Name([
                x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Innocent Fox"),
                x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, UNIT),
                x509.NameAttribute(NameOID.COMMON_NAME, cn)]))
            .issuer_name(signing_cert.subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(min(now.replace(year=now.year + 40), signing_cert.not_valid_after_utc))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                         data_encipherment=False, key_agreement=False, key_cert_sign=False,
                                         crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CODE_SIGNING]), critical=False)
            .sign(signing_key, hashes.SHA256()))
    return cert, key


def entry(name, data):
    return (f"Name: {name}\n"
            f"SHA1-Digest: {base64.b64encode(hashlib.sha1(data).digest()).decode()}\n"
            f"SHA256-Digest: {base64.b64encode(hashlib.sha256(data).digest()).decode()}\n")


def sign(keydir, src, out):
    keydir = Path(keydir)
    signing_key = serialization.load_pem_private_key((keydir / "signing.key.pem").read_bytes(), None)
    signing_cert = x509.load_pem_x509_certificate((keydir / "signing.crt.pem").read_bytes())
    files = read_files(src)
    aid = addon_id(files)
    cert, key = leaf(aid, signing_cert, signing_key)
    mf = "\n".join(["Manifest-Version: 1.0", ""] + [entry(n, b) for n, b in files.items()])
    sf = ("Signature-Version: 1.0\n"
          f"SHA1-Digest-Manifest: {base64.b64encode(hashlib.sha1(mf.encode()).digest()).decode()}\n"
          f"SHA256-Digest-Manifest: {base64.b64encode(hashlib.sha256(mf.encode()).digest()).decode()}\n")
    p7 = (pkcs7.PKCS7SignatureBuilder().set_data(sf.encode())
          .add_signer(cert, key, hashes.SHA256())
          .add_certificate(signing_cert)
          .sign(serialization.Encoding.DER, [pkcs7.PKCS7Options.DetachedSignature, pkcs7.PKCS7Options.NoCapabilities,
                  pkcs7.PKCS7Options.Binary]))   # Binary: sign the bytes as they are, no CRLF rewrite
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("META-INF/mozilla.rsa", p7)       # first, as Mozilla's signer puts it
        for n, b in files.items():
            z.writestr(n, b)
        z.writestr("META-INF/mozilla.sf", sf)
        z.writestr("META-INF/manifest.mf", mf)
    print(f"stamped {aid}: {len(files)} files -> {out}")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    sign(*sys.argv[1:])

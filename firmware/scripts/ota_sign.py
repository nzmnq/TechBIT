#!/usr/bin/env python3
"""Release key and signatures for cab_screen_v2 updates. Needs only `openssl`.

  python3 scripts/ota_sign.py keygen               makes the key pair, once
  python3 scripts/ota_sign.py pubkey               writes the public half into the header again
  python3 scripts/ota_sign.py sign 3.3.0 fw.bin    prints sha256, size and sig for the server

The private key stays outside the repository, in ~/.techbit/ota_signing_key.pem. Keep a copy offline:
without it no cab in the field will take an update. Never put it on the server or into git.
"""
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys

KEY = Path(os.environ.get("TECHBIT_OTA_KEY", Path.home() / ".techbit" / "ota_signing_key.pem"))
MIN_IMAGE, MAX_IMAGE = 65536, 0x300000  # kOtaMinImageBytes and kOtaMaxImageBytes in QueueCodec.h
HEADER = Path(__file__).resolve().parents[1] / "include" / "ota_public_key.h"


def openssl(*args, data=None):
    return subprocess.run(["openssl", *map(str, args)], input=data, check=True, capture_output=True).stdout


def public_xy() -> bytes:
    der = openssl("ec", "-in", KEY, "-pubout", "-outform", "DER", "-conv_form", "uncompressed")
    if len(der) < 65 or der[-65] != 4:
        sys.exit("Ключ не схожий на ECDSA P-256")
    return der[-64:]


def signed_text(ver: str, sha256_hex: str, size: int) -> bytes:
    """Must match formatOtaSignedText() in QueueCodec.cpp."""
    return f"TechBIT-OTA|1|cab_screen_v2|{ver}|{sha256_hex}|{size}".encode()


def der_to_rs(der: bytes) -> bytes:
    """ECDSA-Sig-Value: SEQUENCE of two INTEGERs. For P-256 every length fits in one byte."""
    out, i = b"", 2
    for _ in range(2):
        n = der[i + 1]
        out += int.from_bytes(der[i + 2:i + 2 + n], "big").to_bytes(32, "big")
        i += 2 + n
    return out


def sign(ver: str, image: bytes):
    sha = hashlib.sha256(image).hexdigest()
    return sha, der_to_rs(openssl("dgst", "-sha256", "-sign", KEY, data=signed_text(ver, sha, len(image)))).hex()


def header_xy() -> bytes:
    body = re.search(r"kOtaPublicKey\[64\] = \{(.*?)\};", HEADER.read_text(), re.S)
    return bytes(int(x, 16) for x in re.findall(r"0x([0-9a-f]{2})", body[1])) if body else b""


def write_header(xy: bytes) -> None:
    text = HEADER.read_text()
    rows = "".join("    " + " ".join(f"0x{b:02x}," for b in xy[i:i + 16]) + "\n" for i in range(0, 64, 16))
    new, n = re.subn(r"kOtaPublicKey\[64\] = \{.*?\};", lambda _: "kOtaPublicKey[64] = {\n" + rows + "};", text, flags=re.S)
    if n != 1:
        sys.exit(f"Не знайшов ключ у {HEADER}")
    HEADER.write_text(new)


def keygen() -> None:
    if KEY.exists():
        sys.exit(f"{KEY} вже є. Новий ключ зробить старі прилади неоновлюваними, тому нічого не змінюю.")
    KEY.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    pem = openssl("ecparam", "-genkey", "-name", "prime256v1", "-noout")
    with os.fdopen(os.open(KEY, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as f:
        f.write(pem)
    write_header(public_xy())
    print(f"Приватний ключ: {KEY} (збережіть копію офлайн)\nПублічний ключ: {HEADER} (його комітьте)")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("keygen")
    sub.add_parser("pubkey")
    s = sub.add_parser("sign")
    s.add_argument("version")
    s.add_argument("image", type=Path)
    a = p.parse_args()
    if a.cmd == "keygen":
        return keygen()
    if not KEY.is_file():
        sys.exit(f"Немає ключа {KEY}. Створіть його: ota_sign.py keygen")
    if a.cmd == "pubkey":
        return write_header(public_xy())
    if not re.fullmatch(r"\d+\.\d+\.\d+", a.version):
        sys.exit("Версія має бути як 3.3.0")
    image = a.image.read_bytes()
    if image[:1] != b"\xe9":
        sys.exit("Це не образ прошивки ESP32")
    if not MIN_IMAGE <= len(image) <= MAX_IMAGE:
        sys.exit(f"Розмір {len(image)} байтів: кабіна приймає від {MIN_IMAGE} до {MAX_IMAGE}")
    if public_xy() not in image:
        sys.exit("Образ зібрано з іншим публічним ключем: після такого оновлення прилад не прийме наступного")
    if header_xy() != public_xy():
        sys.exit("Ключ у ota_public_key.h не від цього приватного ключа: ota_sign.py pubkey")
    if not re.search(rb"(?<![\d.])" + re.escape(a.version.encode()) + rb"(?![\d.])", image):
        sys.exit(f"В образі немає версії {a.version}: перевірте kCabFwVersion")
    sha, sig = sign(a.version, image)
    print(f"ver={a.version}\nsize={len(image)}\nsha256={sha}\nsig={sig}")


if __name__ == "__main__":
    main()

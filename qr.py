"""Pengkodean payment/ack menjadi teks QR (Hari 2)."""
import json
import zlib

from protocol import b64, canonical, unb64


def to_qr_text(obj) -> str:
    """Ubah dict menjadi string pendek yang aman untuk QR.

    Menggunakan canonical() -> kompres zlib (level 9) -> urlsafe base64.
    """
    raw = canonical(obj)
    compressed = zlib.compress(raw, level=9)
    return b64(compressed)


def from_qr_text(text: str):
    """Kebalikan to_qr_text. Mengembalikan dict aslinya."""
    compressed = unb64(text)
    raw = zlib.decompress(compressed)
    return json.loads(raw.decode("utf-8"))


def save_qr_png(obj, path):
    """Simpan QR sebagai gambar PNG agar bisa di-scan kamera."""
    import qrcode

    qrcode.make(to_qr_text(obj)).save(path)

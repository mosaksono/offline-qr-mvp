"""Protokol pembayaran QR offline (simulasi, bukan produksi).

Bagian "PLUMBING" sudah disediakan. Bagian bertanda TODO adalah tugasmu.
Baca GUIDE.md dulu, lalu kerjakan sesuai urutan hari.

Gambaran protokol
  Provider  -> menerbitkan sertifikat dompet (ditandatangani provider)
  Payer     -> membuat pembayaran bertanda tangan (QR #1)
  Merchant  -> memverifikasi secara lokal, lalu membalas ack bertanda tangan (QR #2)
  Provider  -> merekonsiliasi catatan yang diunggah saat perangkat tersambung

Bentuk data (dict biasa, supaya mudah ditandatangani dan dijadikan QR)
  cert    = {wallet_id, payer_pub, limit, expires, sig}      # sig = tanda tangan provider
  payment = {cert, merchant_id, amount, seq, cumulative, ts, sig}  # sig = tanda tangan payer
  ack     = {merchant_id, wallet_id, seq, amount, sig}       # sig = tanda tangan merchant
"""
import base64
import json
from collections import defaultdict

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

# ---------------------------------------------------------------------------
# PLUMBING (sudah jadi; pahami tapi tidak perlu diubah)
# ---------------------------------------------------------------------------


def canonical(obj) -> bytes:
    """Bentuk JSON yang stabil, agar tanda tangan konsisten di semua perangkat."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()


def b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def new_keypair():
    """Mengembalikan (kunci_privat, kunci_publik_base64)."""
    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return priv, b64(pub)


def sign(priv, obj) -> str:
    """Tanda tangan (base64) atas canonical(obj)."""
    return b64(priv.sign(canonical(obj)))


def verify(pub_b64: str, obj, sig_b64: str) -> bool:
    """True jika sig_b64 adalah tanda tangan sah atas canonical(obj)."""
    try:
        Ed25519PublicKey.from_public_bytes(unb64(pub_b64)).verify(
            unb64(sig_b64), canonical(obj)
        )
        return True
    except (InvalidSignature, ValueError, KeyError, TypeError):
        return False


def strip_sig(d: dict) -> dict:
    """Salinan dict tanpa field 'sig' (itulah yang sebenarnya ditandatangani)."""
    return {k: v for k, v in d.items() if k != "sig"}


class PaymentRejected(Exception):
    """Dilempar Merchant.accept bila pembayaran ditolak. .reason berisi alasannya."""

    def __init__(self, reason):
        super().__init__(reason)
        self.reason = reason


# ---------------------------------------------------------------------------
# HARI 1: Provider.issue_cert, Payer.pay, Merchant.verify_payment
# ---------------------------------------------------------------------------


def _is_number(val) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool)


def _has_valid_cert_shape(cert) -> bool:
    if not isinstance(cert, dict):
        return False
    required = {"wallet_id", "payer_pub", "limit", "expires", "sig"}
    if not required.issubset(cert.keys()):
        return False
    return (
        isinstance(cert["wallet_id"], str)
        and isinstance(cert["payer_pub"], str)
        and _is_number(cert["limit"])
        and _is_number(cert["expires"])
        and isinstance(cert["sig"], str)
    )


def _has_valid_payment_shape(payment) -> bool:
    if not isinstance(payment, dict):
        return False
    required = {"cert", "merchant_id", "amount", "seq", "cumulative", "ts", "sig"}
    if not required.issubset(payment.keys()):
        return False
    if not _has_valid_cert_shape(payment["cert"]):
        return False
    return (
        isinstance(payment["merchant_id"], str)
        and _is_number(payment["amount"])
        and isinstance(payment["seq"], int)
        and not isinstance(payment["seq"], bool)
        and _is_number(payment["cumulative"])
        and _is_number(payment["ts"])
        and isinstance(payment["sig"], str)
    )


class Provider:
    def __init__(self):
        self._priv, self.public_key = new_keypair()

    def issue_cert(self, wallet_id, payer_pub, limit, expires) -> dict:
        """Kembalikan cert {wallet_id, payer_pub, limit, expires, sig}.

        sig = tanda tangan provider atas keempat field pertama.
        """
        body = {
            "wallet_id": wallet_id,
            "payer_pub": payer_pub,
            "limit": limit,
            "expires": expires,
        }
        return {**body, "sig": sign(self._priv, body)}

    def reconcile(self, records) -> dict:
        """Rekonsiliasi daftar payment yang diunggah.

        Kembalikan {"accepted": [...], "conflicts": [...], "invalid": [...]}.
          invalid   : payment dengan cert atau tanda tangan palsu (abaikan)
          accepted  : payment sah dari dompet tanpa konflik
          conflicts : satu entri per dompet bermasalah:
                      {"wallet_id", "reason", "payments": [...]}
                      reason = "duplicate_seq"   (dua payment berbeda dengan seq sama)
                             = "limit_exceeded"  (total jumlah unik > limit sertifikat)
        Catatan: payment yang persis sama boleh muncul dua kali (diunggah oleh
        merchant dan pembayar); itu bukan konflik, hitung sekali saja.
        """
        invalid = []
        valid_by_wallet = defaultdict(list)

        for rec in records:
            if not _has_valid_payment_shape(rec):
                invalid.append(rec)
                continue
            cert = rec["cert"]
            if not verify(self.public_key, strip_sig(cert), cert["sig"]):
                invalid.append(rec)
                continue
            if not verify(cert["payer_pub"], strip_sig(rec), rec["sig"]):
                invalid.append(rec)
                continue
            if rec["amount"] <= 0 or rec["seq"] <= 0:
                invalid.append(rec)
                continue
            valid_by_wallet[cert["wallet_id"]].append(rec)

        accepted = []
        conflicts = []

        for wallet_id, payments in valid_by_wallet.items():
            # Deduplicate identical canonical payments (e.g., uploaded by both payer & merchant)
            unique_map = {}
            for p in payments:
                key = canonical(p)
                if key not in unique_map:
                    unique_map[key] = p
            unique_payments = list(unique_map.values())

            # Check duplicate_seq (two different valid payments sharing the same seq)
            seen_seqs = set()
            has_duplicate_seq = False
            for p in unique_payments:
                if p["seq"] in seen_seqs:
                    has_duplicate_seq = True
                    break
                seen_seqs.add(p["seq"])

            if has_duplicate_seq:
                conflicts.append(
                    {
                        "wallet_id": wallet_id,
                        "reason": "duplicate_seq",
                        "payments": unique_payments,
                    }
                )
                continue

            # Check limit_exceeded across all unique payments for this wallet
            total_spent = sum(p["amount"] for p in unique_payments)
            cert_limit = unique_payments[0]["cert"]["limit"]
            if total_spent > cert_limit:
                conflicts.append(
                    {
                        "wallet_id": wallet_id,
                        "reason": "limit_exceeded",
                        "payments": unique_payments,
                    }
                )
                continue

            accepted.extend(unique_payments)

        return {
            "accepted": accepted,
            "conflicts": conflicts,
            "invalid": invalid,
        }


class Payer:
    def __init__(self, wallet_id, priv, pub, cert):
        self.wallet_id = wallet_id
        self.priv = priv
        self.pub = pub
        self.cert = cert
        self.seq = 0  # nomor urut pembayaran terakhir
        self.spent = 0  # total yang sudah dibelanjakan
        self.receipts = []  # ack bertanda tangan yang diterima dari merchant

    def pay(self, merchant_id, amount, now) -> dict:
        """Buat payment bertanda tangan.

        - tolak amount <= 0 dan belanja yang membuat total melebihi cert["limit"]
          (raise ValueError)
        - naikkan seq dan spent
        - payment = {cert, merchant_id, amount, seq, cumulative(=spent), ts(=now), sig}
        """
        if not _is_number(amount) or amount <= 0:
            raise ValueError("amount must be positive")
        if self.spent + amount > self.cert["limit"]:
            raise ValueError("payment exceeds wallet certificate limit")

        self.seq += 1
        self.spent += amount

        body = {
            "cert": self.cert,
            "merchant_id": merchant_id,
            "amount": amount,
            "seq": self.seq,
            "cumulative": self.spent,
            "ts": now,
        }
        return {**body, "sig": sign(self.priv, body)}

    def verify_ack(self, ack, merchant_pub) -> bool:
        """True jika ack ditandatangani oleh merchant_pub."""
        if not isinstance(ack, dict):
            return False
        required = {"merchant_id", "wallet_id", "seq", "amount", "sig"}
        if not required.issubset(ack.keys()):
            return False
        if not isinstance(ack["sig"], str):
            return False
        is_valid = verify(merchant_pub, strip_sig(ack), ack["sig"])
        if is_valid:
            self.receipts.append(ack)
        return is_valid


class Merchant:
    def __init__(self, merchant_id, provider_pub):
        self.merchant_id = merchant_id
        self.provider_pub = provider_pub
        self._priv, self.public_key = new_keypair()
        self.seen = set()  # {(wallet_id, seq)} yang pernah diterima
        self.records = []  # payment yang diterima (untuk diunggah nanti)

    def verify_payment(self, payment, now):
        """Kembalikan (True, "ok") atau (False, alasan).

        Periksa dalam urutan ini, dan kembalikan alasan pertama yang gagal:
          "bad_cert"       tanda tangan provider pada cert tidak sah
          "expired"        cert["expires"] <= now
          "bad_signature"  tanda tangan payer pada payment tidak sah
          "wrong_merchant" payment["merchant_id"] bukan merchant ini
          "bad_amount"     amount <= 0 atau cumulative < amount
          "over_limit"     cumulative > cert["limit"]
          "replay"         (wallet_id, seq) sudah ada di self.seen
          "malformed"      field hilang atau bertipe salah
        """
        if not _has_valid_payment_shape(payment):
            return (False, "malformed")

        cert = payment["cert"]

        if not verify(self.provider_pub, strip_sig(cert), cert["sig"]):
            return (False, "bad_cert")

        if cert["expires"] <= now:
            return (False, "expired")

        if not verify(cert["payer_pub"], strip_sig(payment), payment["sig"]):
            return (False, "bad_signature")

        if payment["merchant_id"] != self.merchant_id:
            return (False, "wrong_merchant")

        if payment["amount"] <= 0 or payment["cumulative"] < payment["amount"]:
            return (False, "bad_amount")

        if payment["cumulative"] > cert["limit"]:
            return (False, "over_limit")

        if (cert["wallet_id"], payment["seq"]) in self.seen:
            return (False, "replay")

        return (True, "ok")

    def accept(self, payment, now) -> dict:
        """Terima pembayaran atau tolak.

        - jika verify_payment gagal: raise PaymentRejected(alasan), jangan catat apa pun
        - jika lolos: catat di self.seen dan self.records, lalu kembalikan ack
          {merchant_id, wallet_id, seq, amount, sig} yang ditandatangani merchant
        """
        ok, reason = self.verify_payment(payment, now)
        if not ok:
            raise PaymentRejected(reason)

        wallet_id = payment["cert"]["wallet_id"]
        seq = payment["seq"]
        amount = payment["amount"]

        self.seen.add((wallet_id, seq))
        self.records.append(payment)

        ack_body = {
            "merchant_id": self.merchant_id,
            "wallet_id": wallet_id,
            "seq": seq,
            "amount": amount,
        }
        return {**ack_body, "sig": sign(self._priv, ack_body)}

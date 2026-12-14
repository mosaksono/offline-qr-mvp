"""Tes untuk protokol QR offline. Jalankan: pytest -v

Urutan tes mengikuti rencana 3 hari di GUIDE.md. Jangan ubah tes agar lolos;
ubah implementasimu. Kalau menurutmu sebuah tes salah, tulis alasannya di THREATS.md.
"""
import pytest

from protocol import (
    Merchant,
    Payer,
    PaymentRejected,
    Provider,
    new_keypair,
    sign,
)
from qr import from_qr_text, to_qr_text

NOW = 1_700_000_000


@pytest.fixture
def provider():
    return Provider()


def make_payer(provider, wallet_id="w1", limit=100, expires=NOW + 3600):
    priv, pub = new_keypair()
    cert = provider.issue_cert(wallet_id, pub, limit, expires)
    return Payer(wallet_id, priv, pub, cert)


def clone(payer):
    """Perangkat yang di-rollback atau disalin: kunci dan sertifikat sama, status nol."""
    return Payer(payer.wallet_id, payer.priv, payer.pub, payer.cert)


def craft(payer, **overrides):
    """Pembayar jahat: menandatangani isi pembayaran apa pun yang dia mau."""
    body = {
        "cert": payer.cert,
        "merchant_id": "A",
        "amount": 10,
        "seq": 1,
        "cumulative": 10,
        "ts": NOW,
    }
    body.update(overrides)
    return {**body, "sig": sign(payer.priv, body)}


# ---------- Hari 1: sertifikat, pembayaran, verifikasi ----------


def test_normal_payment_is_accepted(provider):
    payer = make_payer(provider)
    merchant = Merchant("A", provider.public_key)
    payment = payer.pay("A", 30, NOW)
    assert merchant.verify_payment(payment, NOW) == (True, "ok")


def test_payer_refuses_to_exceed_limit_locally(provider):
    payer = make_payer(provider, limit=100)
    payer.pay("A", 80, NOW)
    with pytest.raises(ValueError):
        payer.pay("A", 30, NOW)


def test_tampered_amount_is_rejected(provider):
    payer = make_payer(provider)
    merchant = Merchant("A", provider.public_key)
    payment = payer.pay("A", 30, NOW)
    payment["amount"] = 3
    assert merchant.verify_payment(payment, NOW) == (False, "bad_signature")


def test_tampered_certificate_is_rejected(provider):
    payer = make_payer(provider, limit=100)
    merchant = Merchant("A", provider.public_key)
    payment = payer.pay("A", 30, NOW)
    payment["cert"] = {**payment["cert"], "limit": 1_000_000}
    assert merchant.verify_payment(payment, NOW) == (False, "bad_cert")


def test_expired_certificate_is_rejected(provider):
    payer = make_payer(provider, expires=NOW + 3600)
    merchant = Merchant("A", provider.public_key)
    payment = payer.pay("A", 30, NOW)
    assert merchant.verify_payment(payment, NOW + 3601) == (False, "expired")


def test_payment_for_other_merchant_is_rejected(provider):
    payer = make_payer(provider)
    merchant_b = Merchant("B", provider.public_key)
    payment = payer.pay("A", 30, NOW)
    assert merchant_b.verify_payment(payment, NOW) == (False, "wrong_merchant")


def test_cumulative_over_limit_is_rejected(provider):
    payer = make_payer(provider, limit=100)
    merchant = Merchant("A", provider.public_key)
    payment = craft(payer, amount=20, cumulative=150)
    assert merchant.verify_payment(payment, NOW) == (False, "over_limit")


# ---------- Hari 2: accept, ack, replay, QR ----------


def test_accept_returns_valid_ack(provider):
    payer = make_payer(provider)
    merchant = Merchant("A", provider.public_key)
    ack = merchant.accept(payer.pay("A", 30, NOW), NOW)
    assert ack["merchant_id"] == "A" and ack["amount"] == 30 and ack["seq"] == 1
    assert payer.verify_ack(ack, merchant.public_key) is True


def test_tampered_ack_is_detected(provider):
    payer = make_payer(provider)
    merchant = Merchant("A", provider.public_key)
    ack = merchant.accept(payer.pay("A", 30, NOW), NOW)
    ack["amount"] = 1
    assert payer.verify_ack(ack, merchant.public_key) is False


def test_ack_from_wrong_merchant_key_is_detected(provider):
    payer = make_payer(provider)
    merchant = Merchant("A", provider.public_key)
    other = Merchant("A", provider.public_key)
    ack = merchant.accept(payer.pay("A", 30, NOW), NOW)
    assert payer.verify_ack(ack, other.public_key) is False


def test_replay_at_same_merchant_is_rejected(provider):
    payer = make_payer(provider)
    merchant = Merchant("A", provider.public_key)
    payment = payer.pay("A", 30, NOW)
    merchant.accept(payment, NOW)
    with pytest.raises(PaymentRejected) as err:
        merchant.accept(payment, NOW)
    assert err.value.reason == "replay"


def test_rejected_payment_is_not_recorded(provider):
    payer = make_payer(provider)
    merchant = Merchant("A", provider.public_key)
    payment = payer.pay("A", 30, NOW)
    payment["amount"] = 3
    with pytest.raises(PaymentRejected):
        merchant.accept(payment, NOW)
    assert merchant.records == []


def test_qr_roundtrip_and_size(provider):
    payer = make_payer(provider)
    payment = payer.pay("A", 30, NOW)
    text = to_qr_text(payment)
    assert from_qr_text(text) == payment
    assert len(text) < 1500, "QR terlalu padat untuk kamera ponsel murah; perkecil isinya"


def test_payment_survives_qr_and_still_verifies(provider):
    payer = make_payer(provider)
    merchant = Merchant("A", provider.public_key)
    received = from_qr_text(to_qr_text(payer.pay("A", 30, NOW)))
    assert merchant.verify_payment(received, NOW) == (True, "ok")


# ---------- Hari 3: rekonsiliasi dan double-spend ----------


def test_reconcile_clean_payments_are_accepted(provider):
    payer = make_payer(provider, limit=100)
    a, b = Merchant("A", provider.public_key), Merchant("B", provider.public_key)
    a.accept(payer.pay("A", 40, NOW), NOW)
    b.accept(payer.pay("B", 50, NOW), NOW)
    result = provider.reconcile(a.records + b.records)
    assert len(result["accepted"]) == 2
    assert result["conflicts"] == []


def test_reconcile_is_idempotent_when_both_sides_upload(provider):
    payer = make_payer(provider)
    a = Merchant("A", provider.public_key)
    payment = payer.pay("A", 40, NOW)
    a.accept(payment, NOW)
    # merchant dan pembayar sama-sama mengunggah catatan yang sama
    result = provider.reconcile(a.records + [payment])
    assert len(result["accepted"]) == 1
    assert result["conflicts"] == []


def test_reconcile_detects_cloned_device_double_spend(provider):
    original = make_payer(provider, limit=100)
    copy = clone(original)
    a, b = Merchant("A", provider.public_key), Merchant("B", provider.public_key)
    # Keduanya offline, jadi masing-masing hanya melihat seq=1 yang "baru".
    a.accept(original.pay("A", 100, NOW), NOW)
    b.accept(copy.pay("B", 100, NOW), NOW)
    result = provider.reconcile(a.records + b.records)
    assert result["accepted"] == []
    assert len(result["conflicts"]) == 1
    assert result["conflicts"][0]["wallet_id"] == "w1"
    assert result["conflicts"][0]["reason"] == "duplicate_seq"


def test_reconcile_detects_limit_exceeded_without_seq_clash(provider):
    payer = make_payer(provider, limit=100)
    a, b = Merchant("A", provider.public_key), Merchant("B", provider.public_key)
    # Pembayar jahat berbohong soal cumulative agar lolos di tiap merchant.
    a.accept(craft(payer, merchant_id="A", amount=60, seq=1, cumulative=60), NOW)
    b.accept(craft(payer, merchant_id="B", amount=60, seq=2, cumulative=60), NOW)
    result = provider.reconcile(a.records + b.records)
    assert len(result["conflicts"]) == 1
    assert result["conflicts"][0]["reason"] == "limit_exceeded"


def test_reconcile_ignores_forged_records(provider):
    payer = make_payer(provider)
    a = Merchant("A", provider.public_key)
    payment = payer.pay("A", 40, NOW)
    forged = {**payment, "amount": 400}
    result = provider.reconcile([forged])
    assert result["accepted"] == []
    assert len(result["invalid"]) == 1

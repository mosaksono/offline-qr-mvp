"""Simulasi end-to-end MVP protokol QR dual-offline (tanpa berbagi objek Python).

Jalankan:
    python3 demo.py
"""
import os
import tempfile

from protocol import Merchant, Payer, PaymentRejected, Provider, new_keypair
from qr import from_qr_text, save_qr_png, to_qr_text

BASE_TS = 1_700_000_000


def run_normal_qr_handshake(provider: Provider):
    print("=" * 72)
    print("SCENARIO 1: Normal Dual-Offline QR Payment Handshake")
    print("=" * 72)

    # 1. Online provisioning (sekali sebelum offline)
    payer_priv, payer_pub = new_keypair()
    cert = provider.issue_cert(
        wallet_id="wallet-budi-001",
        payer_pub=payer_pub,
        limit=100_000,  # Rp 100.000
        expires=BASE_TS + 86_400,
    )
    payer = Payer("wallet-budi-001", payer_priv, payer_pub, cert)
    warung_a = Merchant("warung-sari-A", provider.public_key)
    print(f"[1. Online Provisioning] Provider issued cert for {payer.wallet_id}, limit={cert['limit']}")

    # 2. Offline QR #1: Payer -> Merchant (hanya string QR yang ditukar)
    payment_obj = payer.pay(merchant_id="warung-sari-A", amount=35_000, now=BASE_TS + 60)
    qr1_payload = to_qr_text(payment_obj)
    print(f"[2. Offline QR #1 Payer -> Merchant] Payload length: {len(qr1_payload)} chars")
    print(f"    QR #1 sample: {qr1_payload[:64]}...")

    # Simpan contoh QR PNG ke direktori sementara
    out_dir = tempfile.mkdtemp(prefix="offline_qr_demo_")
    qr1_path = os.path.join(out_dir, "qr1_payment.png")
    save_qr_png(payment_obj, qr1_path)
    print(f"    Saved QR #1 PNG to: {qr1_path}")

    # Merchant memindai QR #1 dan memverifikasi secara lokal tanpa internet
    scanned_payment = from_qr_text(qr1_payload)
    ack_obj = warung_a.accept(scanned_payment, now=BASE_TS + 65)
    qr2_payload = to_qr_text(ack_obj)
    qr2_path = os.path.join(out_dir, "qr2_ack.png")
    save_qr_png(ack_obj, qr2_path)
    print(f"[3. Offline QR #2 Merchant -> Payer] Merchant verified locally & signed ACK ({len(qr2_payload)} chars)")
    print(f"    Saved QR #2 PNG to: {qr2_path}")

    # Payer memindai QR #2 dan memverifikasi tanda tangan merchant
    scanned_ack = from_qr_text(qr2_payload)
    ack_ok = payer.verify_ack(scanned_ack, warung_a.public_key)
    print(f"[4. Payer Verification] Merchant ACK verified: {ack_ok}")

    # 3. Replay check di merchant yang sama
    try:
        warung_a.accept(from_qr_text(qr1_payload), now=BASE_TS + 70)
    except PaymentRejected as exc:
        print(f"[5. Local Replay Defense] Same QR #1 re-scanned at Warung A -> Rejected ({exc.reason})")

    # 4. Online reconciliation
    rec_result = provider.reconcile(warung_a.records + [payment_obj])
    print(f"[6. Online Reconciliation] Accepted={len(rec_result['accepted'])}, "
          f"Conflicts={len(rec_result['conflicts'])}, Invalid={len(rec_result['invalid'])}\n")


def run_double_spend_settlement_race(provider: Provider):
    print("=" * 72)
    print("SCENARIO 2: Cloned-Device Cross-Merchant Double-Spend & Settlement Order")
    print("=" * 72)

    # Pembayar memiliki 1 sertifikat senilai Rp 100.000, lalu mengkloning state dompet ke 2 HP
    priv, pub = new_keypair()
    cert = provider.issue_cert(
        wallet_id="wallet-attacker-999",
        payer_pub=pub,
        limit=100_000,
        expires=BASE_TS + 86_400,
    )
    phone_1 = Payer("wallet-attacker-999", priv, pub, cert)
    phone_2 = Payer("wallet-attacker-999", priv, pub, cert)  # salinan state identik (seq=0, spent=0)

    warung_a = Merchant("warung-A", provider.public_key)
    warung_b = Merchant("warung-B", provider.public_key)

    # Kedua warung offline dan tidak saling terhubung
    qr_a = to_qr_text(phone_1.pay("warung-A", 100_000, now=BASE_TS + 120))
    qr_b = to_qr_text(phone_2.pay("warung-B", 100_000, now=BASE_TS + 125))

    warung_a.accept(from_qr_text(qr_a), now=BASE_TS + 121)
    warung_b.accept(from_qr_text(qr_b), now=BASE_TS + 126)
    print("[1. Offline Phase] Warung A & Warung B both accepted Rp 100.000 (seq=1) offline.")

    # Warung A lebih dulu mendapat sinyal dan mengunggah catatan pada t+300
    print("[2. t+300s] Warung A comes online first and uploads records:")
    res_t1 = provider.reconcile(warung_a.records)
    print(f"    Provider view at t+300s -> Accepted: {len(res_t1['accepted'])}, Conflicts: {len(res_t1['conflicts'])}")

    # Warung B baru mendapat sinyal pada t+3600 dan mengunggah catatan
    print("[3. t+3600s] Warung B comes online later and uploads records:")
    res_t2 = provider.reconcile(warung_a.records + warung_b.records)
    conflict = res_t2["conflicts"][0]
    print(f"    Provider view at t+3600s -> Accepted: {len(res_t2['accepted'])}, "
          f"Conflict wallet={conflict['wallet_id']}, reason={conflict['reason']}")
    print("[4. Loss Allocation Analysis]")
    print("    - Cryptographically, both merchants hold valid payer signatures.")
    print("    - If settlement is final at first upload (t+300s), Warung B absorbs the Rp 100.000 loss")
    print("      unless the Provider guarantees offline settlement up to cert['limit'].")


if __name__ == "__main__":
    prov = Provider()
    run_normal_qr_handshake(prov)
    run_double_spend_settlement_race(prov)

# Dual-Offline QR Payment Protocol MVP (Simulation)

A minimal, self-contained simulation of a **dual-offline QR payment protocol** where neither the payer nor the merchant has internet connectivity during the transaction.

> **Disclaimer:** This is an engineering simulation and threat-modeling prototype using software keys. It is **not** a production payment system and is **not** integrated with EMVCo/QRIS clearing rails.

## Protocol Flow

```text
[1. Online Provisioning]
  Provider ──(signed cert: wallet_id, payer_pub, limit, expires)──> Payer

[2. Offline Transaction (Air-Gapped QR Exchange)]
  Payer    ──(QR #1: signed payment + cert)───────────────────────> Merchant
  Merchant ──(local Ed25519 verification + replay check)
  Merchant ──(QR #2: signed merchant ACK)─────────────────────────> Payer

[3. Asynchronous Online Reconciliation]
  Merchant & Payer ──(upload payment records when online)─────────> Provider.reconcile()
```

## Project Structure

- `protocol.py` — Core cryptographic primitives (Ed25519 via `cryptography`), canonical JSON serialization, `Provider`, `Payer`, and `Merchant` state machines, local verification rules, and asynchronous `reconcile()` conflict detection.
- `qr.py` — Compact QR payload encoder/decoder (`canonical JSON -> zlib -> base64url`, keeping QR #1 well below 1,500 characters) plus PNG QR generator (`save_qr_png`).
- `test_protocol.py` — Unmodified 19-test suite covering certificate issuance, signature tampering, expiry, merchant binding, local replay prevention, QR round-trip sizing, and reconciliation conflict detection (`duplicate_seq` and `limit_exceeded`).
- `demo.py` — End-to-end CLI simulation exchanging **only** QR strings between air-gapped Payer and Merchant instances, saving QR #1 and QR #2 PNGs, and demonstrating a cloned-device double-spend race condition.
- `THREATS.md` — Threat model analyzing prevented attacks, post-facto detected attacks, out-of-scope risks, verification ordering rationale, and research questions.
- `GUIDE.md` — Original 3-day build guide.

## Quickstart

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Run all 19 verification & reconciliation tests
pytest -v

# Run the end-to-end air-gapped QR handshake and double-spend simulation
python3 demo.py
```

## Key Limitations

1. **Software Keys Only:** Without hardware-backed keys (Android Keystore / Secure Element) and monotonic counters, wallet state cloning or rollback is **detected at reconciliation** rather than prevented on-device.
2. **Loss Allocation:** Double-spending across two offline merchants creates a financial loss between transaction time and reconciliation time; absorbing that loss requires bounded offline spending limits (`cert["limit"]`) and provider settlement guarantees.
3. **Merchant Local Clock:** Certificate expiration (`cert["expires"] <= now`) relies on the merchant device's local clock.
4. **No QRIS Integration:** Uses a compact compressed JSON envelope rather than EMVCo/QRIS TLV payloads and live settlement rails.

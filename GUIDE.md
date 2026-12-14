# Panduan 3 hari: prototipe protokol QR offline

Tujuan: sebuah simulasi kecil yang menunjukkan bahwa kamu bisa membangun dan menalar protokol
pembayaran offline, lengkap dengan tes dan model ancaman. Ini **bukti kemampuan**, bukan
kontribusi riset dan bukan sistem aman.

## Aturan main

- Tulis sendiri kodenya. Kerangka dan tes sudah disediakan; implementasinya milikmu.
- Boleh bertanya atau meminta review kode, tapi pahami setiap baris sebelum memakainya.
  Kalau kamu tidak bisa menjelaskannya di wawancara, jangan sebut di email.
- Jangan ubah tes agar lolos. Kalau sebuah tes menurutmu salah, tulis alasannya di `THREATS.md`.
- Jangan menyebut hasilnya "aman". Sebut "simulasi" dan jelaskan batasnya.

## Setup (15 menit)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pytest -v          # semua tes harus gagal dengan NotImplementedError. Itu normal.
```

## Gambaran protokol

```
Online (sekali):  Provider --cert (batas belanja, masa berlaku, kunci publik)--> Payer
Offline:          Payer --QR #1: payment bertanda tangan--> Merchant
                  Merchant verifikasi lokal --QR #2: ack bertanda tangan--> Payer
Online (nanti):   Merchant dan/atau Payer mengunggah catatan --> Provider.reconcile
```

Tiga tanda tangan: provider (sertifikat), payer (pembayaran), merchant (ack).
Merchant tidak perlu internet karena sudah memegang kunci publik provider.

## Hari 1: sertifikat, pembayaran, verifikasi (estimasi 5-6 jam)

1. (1 jam) Baca `protocol.py` dari atas. Gambar di kertas: siapa memegang kunci apa, dan apa
   persisnya yang ditandatangani di tiap langkah. Foto gambarnya; itu bahan dokumenmu.
2. (2 jam) Implementasikan `Provider.issue_cert` dan `Payer.pay`.
3. (2 jam) Implementasikan `Merchant.verify_payment`. Ikuti urutan pemeriksaan di docstring.
4. Target: 7 tes hijau:
   `pytest -v -k "normal_payment or limit_locally or tampered_amount or tampered_certificate or expired or other_merchant or cumulative"`

Pelajari sambil jalan: Ed25519 (RFC 8032), mengapa JSON dikanonikalkan sebelum ditandatangani,
mengapa `strip_sig` diperlukan.

Pertanyaan Hari 1 untuk `THREATS.md`: mengapa urutan pemeriksaan di `verify_payment` penting?
Apa yang terjadi jika kamu mengecek `over_limit` sebelum `bad_signature`?

## Hari 2: ack, replay, QR (estimasi 5-6 jam)

1. (1,5 jam) `Merchant.accept` dan `Payer.verify_ack`.
2. (1,5 jam) `qr.py`: `to_qr_text` dan `from_qr_text`. Perhatikan batas ukuran di tes.
3. (2 jam) Tulis `demo.py`: dua "perangkat" (payer dan merchant) yang **hanya bertukar string QR**,
   tanpa berbagi objek Python. Cetak tiap langkah. Simpan QR sebagai PNG dengan `save_qr_png`.
4. (opsional) Scan PNG-nya dengan ponselmu untuk memastikan masih terbaca.
5. Target: 14 tes hijau.

## Hari 3: rekonsiliasi, double-spend, dokumen (estimasi 6-7 jam)

1. (2,5 jam) `Provider.reconcile`. Perhatikan tes "perangkat disalin" (cloned device) dan tes
   "melebihi batas tanpa seq bentrok". Dua tes itu menunjukkan mengapa `cumulative` saja tidak cukup.
2. (2 jam) Tambahkan skenario ke `demo.py`: pembayar yang sama berbelanja habis di dua warung offline,
   lalu keduanya tersambung pada waktu berbeda. Cetak siapa yang rugi.
3. (2 jam) Isi `THREATS.md` (template tersedia) dan tulis `README.md`: cara menjalankan, diagram alur, batasan.
4. Target: 19 tes hijau, lalu unggah ke GitHub.

## Batasan yang harus kamu tulis jujur

- Tidak ada kunci berbasis hardware (Android Keystore atau secure element). Perangkat yang disalin
  atau di-rollback hanya **terdeteksi setelah kejadian**, bukan dicegah.
- Kerugian akibat double-spend tetap harus ditanggung seseorang. Siapa yang menanggung adalah
  pertanyaan kebijakan (jaminan penyelesaian dari provider, batas belanja), bukan hanya kriptografi.
- Waktu (`now`) berasal dari jam perangkat merchant, yang bisa salah atau dimanipulasi.
- Tidak terintegrasi dengan QRIS. Kamu tidak boleh berasumsi antarmuka QRIS dan penyelesaian
  yang ada sudah mendukung protokol seperti ini.
- Tidak ada UI, tidak ada Android, tidak ada audit keamanan.

## Pertanyaan yang harus bisa kamu jawab sebelum menyebut proyek ini di email

1. Apa yang ditandatangani provider, payer, dan merchant, dan kenapa masing-masing?
2. Mengapa merchant bisa memverifikasi tanpa internet?
3. Apa yang mencegah replay di satu merchant? Apa yang **tidak** dicegah di antara dua merchant?
4. Mengapa `cumulative` yang jujur tidak cukup menghentikan pembayar yang berbohong?
5. Apa bedanya mencegah dan mendeteksi double-spend? Mana yang dilakukan prototipemu?
6. Apa yang berubah dengan kunci berbasis hardware? Apa yang tetap bermasalah (rollback, salinan)?
7. Siapa yang menanggung kerugian saat konflik, dan bagaimana batas belanja mengubah itu?
8. Apa risiko privasi dari sertifikat yang dikirim apa adanya lewat QR?
9. Mengapa ack penting, dan apa yang terjadi jika payer tidak pernah menerimanya?
10. Bagaimana kamu akan mengevaluasinya dengan pedagang sungguhan (usability, bukan hanya keamanan)?

## Cara menyebutnya di email atau statement (contoh)

> "To test my ideas, I built a small simulation of the protocol with signed wallet certificates,
> signed payments, and merchant acknowledgments, with tests for replay, tampering, and double-spending
> across merchants. It uses software keys only, so cloned devices are detected at reconciliation
> rather than prevented, which is part of the problem I want to study."

Ganti kalimatnya dengan apa yang benar-benar kamu bangun. Sertakan tautan GitHub.

## Jika waktu mepet (urutan prioritas)

1. Hari 1 lengkap (tanpa ini tidak ada protokol).
2. Replay dan ack dari Hari 2, QR text boleh tanpa PNG.
3. Rekonsiliasi dengan tes cloned-device, lalu `THREATS.md` yang jujur.
4. Demo dan README yang rapi lebih berharga daripada fitur tambahan.

## Bacaan (cek dulu keberadaan dan isinya sebelum dikutip)

- RFC 8032 (Ed25519).
- Dokumentasi Android Keystore (kunci berbasis hardware, atestasi).
- Spesifikasi EMVCo untuk QR pembayaran, dan dokumentasi QRIS dari Bank Indonesia.
- Dua rujukan dari statement-mu (Guiraud dkk., Sravan dkk.). Saya belum memverifikasi keduanya,
  jadi pastikan benar-benar ada dan memuat apa yang kamu klaim.

# Model Ancaman: Prototipe Protokol Pembayaran QR Dual-Offline

Dokumen ini menjelaskan batas keamanan dan model ancaman dari **simulasi** protokol pembayaran QR dual-offline (`protocol.py`, `qr.py`, dan `demo.py`). Prototipe ini menggunakan kunci perangkat lunak murni (bukan elemen aman perangkat keras) dan ditujukan sebagai bukti konsep rekayasa protokol, bukan sistem produksi.

## 1. Apa yang dicegah prototipe ini

- **Pembayaran yang diubah (amount, merchant, seq, cumulative, ts):**
  - *Ancaman:* Pihak perantara atau pedagang memodifikasi nominal transaksi (`amount`), identitas tujuan (`merchant_id`), atau nomor urut setelah kode QR dibuat pembayar.
  - *Mekanisme pencegahan:* Seluruh isi pembayaran dikanonikalkan menjadi JSON deterministik (`canonical()`) dan ditandatangani menggunakan Ed25519 (`Payer.pay`). Setiap perubahan 1 bit merusak verifikasi `verify(cert["payer_pub"], strip_sig(payment), payment["sig"])`.
  - *Bukti tes:* `test_tampered_amount_is_rejected`, `test_payment_for_other_merchant_is_rejected`.

- **Sertifikat dompet yang dipalsukan atau dinaikkan limitnya:**
  - *Ancaman:* Pembayar membuat kunci sendiri atau mengubah `limit` / `expires` di dalam `cert`.
  - *Mekanisme pencegahan:* `Merchant` menyimpan kunci publik `Provider` secara lokal dan memverifikasi tanda tangan Ed25519 penyedia atas `strip_sig(cert)` sebelum memercayai atribut sertifikat apa pun.
  - *Bukti tes:* `test_tampered_certificate_is_rejected`.

- **Sertifikat kedaluwarsa:**
  - *Ancaman:* Pembayar menggunakan sertifikat lama yang masa berlakunya sudah habis untuk bertransaksi offline tanpa batas waktu.
  - *Mekanisme pencegahan:* `Merchant.verify_payment` menolak pembayaran ketika `cert["expires"] <= now`.
  - *Bukti tes:* `test_expired_certificate_is_rejected`.

- **Replay di satu merchant yang sama:**
  - *Ancaman:* Pembayar atau pihak ketiga memindai ulang QR pembayaran yang sama berkali-kali di kasir pedagang yang sama.
  - *Mekanisme pencegahan:* `Merchant` mencatat pasangan `(wallet_id, seq)` ke dalam himpunan `self.seen` saat memanggil `Merchant.accept` dan menolak pengulangan dengan alasan `"replay"`.
  - *Bukti tes:* `test_replay_at_same_merchant_is_rejected`.

- **Pemalsuan tanda terima (ACK) pedagang:**
  - *Ancaman:* Pedagang mengklaim nominal berbeda pada QR #2 atau pihak palsu menyamar sebagai pedagang.
  - *Mekanisme pencegahan:* `Merchant.accept` menandatangani `{merchant_id, wallet_id, seq, amount}` dengan kunci privat pedagang, yang diverifikasi pembayar lewat `Payer.verify_ack`.
  - *Bukti tes:* `test_tampered_ack_is_detected`, `test_ack_from_wrong_merchant_key_is_detected`.

## 2. Apa yang hanya terdeteksi, bukan dicegah

- **Perangkat yang disalin atau di-rollback (double-spend lintas merchant):**
  - *Mekanisme:* Karena kunci privat Ed25519 disimpan di memori/penyimpanan perangkat lunak biasa, pengguna jahat dapat menyalin status dompet (`priv`, `cert`, `seq=0`, `spent=0`) ke dua ponsel lalu membelanjakan seluruh limit di Warung A dan Warung B saat keduanya sedang offline. Kedua pedagang melihat `seq=1` dan `cumulative <= limit`, sehingga keduanya sah secara lokal.
  - *Kapan & oleh siapa terdeteksi:* Terdeteksi secara tertunda oleh `Provider.reconcile` ketika catatan dari kedua pedagang diunggah ke server (`reason: "duplicate_seq"`).
  - *Siapa yang menanggung kerugian:* Di antara waktu transaksi offline dan waktu rekonsiliasi, nilai barang/jasa sudah berpindah tangan. Jika penyedia menerapkan aturan *first-to-settle wins*, pedagang yang terlambat terhubung ke internet menanggung kerugian. Sebaliknya, jika penyedia memberikan jaminan penyelesaian kepada pedagang yang memverifikasi sertifikat sah, penyedia menanggung kerugian hingga sebesar `cert["limit"]`.
  - *Bukti tes:* `test_reconcile_detects_cloned_device_double_spend`.

- **Pembayar jahat yang memanipulasi `cumulative` tanpa bentrok `seq`:**
  - *Mekanisme:* Pembayar membuat klien modifikasi yang menaikkan `seq` secara normal (`seq=1`, `seq=2`), tetapi mereset nilai `cumulative` di setiap transaksi agar selalu tampak di bawah `cert["limit"]` saat dicek secara terpisah oleh pedagang berbeda.
  - *Kapan & oleh siapa terdeteksi:* Terdeteksi oleh `Provider.reconcile` saat menjumlahkan total `amount` seluruh transaksi unik per dompet dan membandingkannya dengan `cert["limit"]` (`reason: "limit_exceeded"`).
  - *Bukti tes:* `test_reconcile_detects_limit_exceeded_without_seq_clash`.

## 3. Apa yang tidak ditangani sama sekali

- **Kunci tanpa perlindungan perangkat keras:** Tidak ada integrasi Android Keystore, StrongBox, atau Secure Element, sehingga ekstraksi kunci privat dan *state rollback* tidak dicegah di tingkat perangkat keras.
- **Keandalan jam perangkat merchant (`now`):** Pemeriksaan masa berlaku `cert["expires"] <= now` bergantung sepenuhnya pada jam lokal ponsel pedagang yang dapat melenceng atau dimanipulasi.
- **Privasi identitas pada muatan QR:** `cert` dikirim dalam bentuk JSON terkompresi tanpa enkripsi (`wallet_id` dan `payer_pub` terbaca oleh siapa saja yang memindai QR #1), sehingga memungkinkan pelacakan lintas transaksi oleh pihak ketiga.
- **Integrasi QRIS dan kliring perbankan nyata:** Format QR di sini memakai JSON + `zlib` + Base64URL, bukan struktur TLV standar EMVCo / QRIS Bank Indonesia, dan belum terhubung ke mekanisme *escrow* atau kliring antar-penyelenggara jasa pembayaran (PJP).

## 4. Jawaban untuk pertanyaan Hari 1: Mengapa urutan pemeriksaan di `verify_payment` penting?

Urutan pemeriksaan memisahkan **validasi keaslian kriptografis** dari **validasi logika bisnis**:

1. **`malformed` -> `bad_cert` -> `expired` -> `bad_signature`:** Tanda tangan penyedia pada `cert` dan tanda tangan pembayar pada `payment` harus diverifikasi terlebih dahulu sebelum mempercayai kolom data apa pun (`limit`, `merchant_id`, `amount`, `cumulative`, `seq`).
2. **Dampak jika `over_limit` dicek sebelum `bad_signature`:**
   - **Kebocoran informasi / perilaku tidak deterministik:** Penyerang yang mengubah nominal transaksi menjadi melebihi limit akan menerima penolakan `"over_limit"` alih-alih `"bad_signature"`, sehingga pembungkus pesan yang tidak autentik tetap memicu logika bisnis dan mengaburkan audit keamanan (upaya pemalsuan tanda tangan tercatat sebagai sekadar kelebihan saldo).
   - **Risiko mutasi status jika diperluas ke `replay`:** Jika pemeriksaan `replay` atau pencatatan `seen` dilakukan sebelum `bad_signature`, penyerang dapat membanjiri pedagang dengan paket palsu ber-`seq` acak untuk memenuhi memori `self.seen` (serangan *Denial-of-Service* memori) tanpa memiliki kunci privat pembayar.

## 5. Catatan atas rangkaian pengujian (`test_protocol.py`)

Seluruh 19 pengujian pada `test_protocol.py` konsisten dengan spesifikasi protokol. Satu area pengujian tambahan yang layak ditambahkan pada pengembangan berikutnya adalah kasus batas tipe data rusak (*malformed payload*, misalnya field hilang atau tipe string pada `amount`) serta pengujian transaksi sah berurutan (`seq=1, 2, 3`) lintas beberapa pedagang dalam satu sesi rekonsiliasi.

## 6. Kaitan dengan tiga pertanyaan riset

1. **Kunci berbasis hardware pada perangkat Android murah:** Menggunakan penghitung monotonik dan kunci yang terikat pada perangkat keras (Android Keystore / TEE) untuk mencegah penyalinan kunci privat dan membatasi *rollback* status `seq` serta `cumulative` pada ponsel Android kelas bawah.
2. **Rekonsiliasi saat perangkat tersambung pada waktu berbeda:** Merancang protokol sinkronisasi tertunda (*delay-tolerant*) yang tetap idempoten ketika pedagang dan pembayar mengunggah bukti transaksi secara asinkron melalui jaringan seluler yang terputus-putus.
3. **Batas belanja, jaminan penyelesaian, dan prosedur sengketa:** Menyeimbangkan plafon saldo offline (`limit`) yang cukup kecil agar risiko penipuan dapat ditanggung penyedia sebagai jaminan penyelesaian bagi warung mikro, disertai bukti kriptografis dua arah (`payment` dan `ack`) untuk penyelesaian sengketa yang adil.

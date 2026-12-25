# Panduan Dalil Shahih & Rambu Fikih: Barakah Profit-Sharing Journal (TradeFX)

- **Versi:** 1.2.0
- **Tanggal:** 2026-12-26
- **Tujuan Dokumen:** Menjadi referensi resmi bagi *Kartu Panduan Niat & Dalil* pada fitur **Barakah Profit-Sharing Journal (50% Owner : 50% Infaq)** di Web Dashboard Nuxt 3 dan Mobile Flutter, sekaligus rambu kehati-hatian fikih agar pengguna tidak salah melangkah.

---

## 1. Landasan Al-Qur'an & Hadits Shahih (Terverifikasi)

### A. Keutamaan Infaq, Sedekah & Keberkahan Harta
1. **QS. Al-Baqarah [2]: 261** (Lipat ganda infaq di jalan Allah):
   > Perumpamaan orang yang menginfakkan hartanya di jalan Allah seperti sebutir biji yang menumbuhkan tujuh tangkai, pada setiap tangkai ada seratus biji. Allah melipatgandakan bagi siapa yang Dia kehendaki.
2. **QS. Fathir [35]: 29** (*Tijaratan Lan Tabur* - Perniagaan yang Tidak Pernah Merugi):
   > Orang-orang yang membaca Kitab Allah, melaksanakan shalat, dan menginfakkan sebagian rezeki yang Kami anugerahkan kepadanya dengan diam-diam dan terang-terangan, mereka mengharapkan perdagangan yang tidak akan rugi.
3. **HR. Muslim No. 2588** (Sedekah tidak mengurangi harta):
   > *"Tidaklah sedekah mengurangi harta. Tidaklah Allah menambahkan pada seorang hamba dengan sebab memaafkan kecuali kemuliaan. Dan tidaklah seseorang merendahkan diri karena Allah kecuali Allah mengangkat derajatnya."*

### B. Skala Prioritas Penerima Penyaluran (Siapa yang Dicintai & Didahulukan)
4. **QS. Al-Baqarah [2]: 215** (Urutan Prioritas Infaq/Sedekah Sunnah):
   > *"Mereka bertanya kepadamu tentang apa yang harus mereka infakkan. Katakanlah: Harta apa saja yang kamu infakkan, hendaknya diperuntukkan bagi: **kedua orang tua, kerabat dekat, anak yatim, orang-orang miskin, dan orang yang dalam perjalanan (ibnu sabil)**."*
5. **HR. Bukhari No. 1427 & Muslim** (Mulai dari Tanggungan):
   > *"Sebaik-baik sedekah adalah yang dikeluarkan dari kecukupan. Dan mulailah dari orang yang menjadi tanggunganmu."*
6. **HR. Bukhari No. 1461** (Sedekah ke Kerabat Dekat - Kisah Abu Thalhah):
   > Nabi SAW menganjurkan Abu Thalhah menyedekahkan kebun terbaiknya kepada kerabat dekat, karena sedekah kepada kerabat bernilai dua pahala sekaligus: **sedekah dan silaturahim**.
7. **HR. Bukhari No. 5304** (Keutamaan Menyantuni Anak Yatim):
   > *"Aku dan orang yang menanggung anak yatim di surga berada seperti ini."* Beliau mengisyaratkan jari telunjuk dan jari tengah serta merenggangkannya sedikit.
8. **HR. Bukhari No. 5353 & Muslim** (Keutamaan Membantu Janda & Orang Miskin):
   > *"Orang yang berusaha mengurus para janda dan orang miskin, kedudukannya seperti orang yang berjihad di jalan Allah, atau seperti orang yang berpuasa di siang hari dan shalat malam di malam hari."*
9. **HR. Muslim No. 1631** (Sedekah Jariyah yang Pahalanya Terus Mengalir):
   > *"Jika seseorang meninggal dunia, terputuslah amalannya kecuali tiga perkara: **sedekah jariyah**, ilmu yang dimanfaatkan, atau doa anak yang shalih."*
10. **QS. At-Taubah [9]: 60** (Referensi 8 Golongan / *Ashnaf* Zakat):
    > Fakir, miskin, amil, muallaf, riqab, gharimin (orang terlilit utang), fi sabilillah, dan ibnu sabil.

### C. Kemurnian Sumber Harta (Wajib Diperhatikan)
11. **HR. Muslim No. 1015** (Hadits Arba'in Nawawi ke-10):
    > *"Sesungguhnya Allah Ta'ala itu Maha Baik (Thayyib) dan tidak menerima kecuali yang baik (halal)."*

---

## 2. Tiga Rambu Fikih Penting (Agar Tidak Salah Melangkah)

### Rambu 1: Jadikan `'Azam` (Komitmen Niat Sedekah Sunnah), BUKAN Nazar
- Ungkapan *"menjadikan Allah sebagai mitra bisnis"* (sebagaimana kisah inspiratif Ir. Sholah Athiyah di Mesir) dipahami secara **majaz / motivasi spiritual** (*tijaratan lan tabur*), bukan akad syirkah perdata literal, karena Allah SWT Maha Kaya dan pemilik hakiki seluruh rezeki.
- **Hindari mengucapkannya sebagai Nazar** (*"Demi Allah / saya bernazar jika profit wajib sedekah 50%"*), karena dalam fikih nazar hukumnya *makruh* di awal namun **wajib mengikat** jika sudah diucapkan.
- Jadikan ini sebagai **`'Azam` (tekad baik / anggaran sedekah sukarela rutin)**: pahalanya besar, hati lebih tenang, dan tetap manusiawi bila suatu saat terjadi masa *drawdown* atau kebutuhan darurat keluarga.

### Rambu 2: Kehati-hatian Hukum Sumber Dana Trading (Fatwa DSN-MUI No. 28/2002 & Swap-Free)
- Merujuk **HR. Muslim No. 1015**, kualitas sedekah sangat bergantung pada kehalalan sumber hartanya.
- Berdasarkan **Fatwa DSN-MUI No. 28/DSN-MUI/III/2002** (*Al-Sharf*) dan kajian mayoritas ulama kontemporer:
  1. **Biaya Swap (bunga inap)** termasuk **riba (haram)**. Akun trading **wajib mengaktifkan status Swap-Free** (pada uji Preflight Exness Demo `416738842`, `XAUUSDm` sudah `0.0/0.0`, sedangkan `BTCUSDm` terdeteksi `swap_long = -1138.7` sehingga wajib dicek status *Extended Swap-Free* atau tidak menginapkan posisi).
  2. Mayoritas ulama dan DSN-MUI juga memberikan catatan kritis terhadap **trading forex/CFD ritel berbasis margin/leverage** terkait syarat *taqabudh* (serah terima tunai), *gharar*, dan fasilitas pinjaman *leverage* (*qardh*).
- **Rekomendasi Amanah:** Sebelum menggunakan dana nyata, sangat disarankan **berkonsultasi langsung dengan ustadz atau ahli fikih muamalah terpercaya** agar langkah usaha benar-benar menenangkan hati.

### Rambu 3: Keadilan Perhitungan Bagi Hasil 50/50 (Net Realized Profit di Atas High-Water Mark)
- Dalam trading, kerugian (*loss*) dan keuntungan (*profit*) terjadi silih berganti. Menghitung 50% dari setiap trade yang menang saja (*gross profit*) tanpa menutup kerugian sebelumnya dapat menggerus modal pokok.
- Prinsip bisnis dan akuntansi yang adil adalah membagi **50% Owner : 50% Dana Infaq** dari **Net Realized Profit bersih di atas High-Water Mark (HWM)** pada akhir periode rekap (Mingguan / Bulanan / saat *Withdrawal*). Jika periode tersebut mengalami rugi, alokasi periode itu = `0` dan kerugian ditutup lebih dulu sebelum bagi hasil periode berikutnya.

---

## 3. Struktur Default 5 Pos Penyaluran (Dari Porsi 50% Dana Infaq)

Persentase berikut adalah total `100%` dari porsi 50% Dana Infaq dan disimpan secara **dinamis di database (`charity_buckets`)** agar selalu dapat disesuaikan di UI:

| Prioritas | Nama Pos Penyaluran | Porsi Default | Rujukan Dalil Shahih | Contoh Penyaluran Nyata |
| :-: | :--- | :-: | :--- | :--- |
| 1 | **Orang Tua & Kerabat Dekat** | `25%` | QS. Al-Baqarah: 215; HR. Bukhari 1427 & 1461 | Hadiah/dukungan orang tua, membantu saudara/kerabat yang kesulitan ekonomi |
| 2 | **Fakir, Miskin & Janda Dhuafa** | `30%` | QS. Al-Baqarah: 215; QS. At-Taubah: 60; HR. Bukhari 5353 | Sembako, pangan harian, bantuan biaya hidup lansia/janda/tetangga kurang mampu |
| 3 | **Anak Yatim & Pendidikan / Ilmu** | `25%` | QS. Al-Baqarah: 215; HR. Bukhari 5304; HR. Muslim 1631 | Santunan anak yatim, SPP/beasiswa pelajar atau santri kurang mampu |
| 4 | **Sedekah Jariyah & Wakaf Produktif** | `15%` | HR. Muslim 1631 | Pembangunan/perawatan masjid, sumur air bersih, mushaf, sarana belajar |
| 5 | **Darurat & Ibnu Sabil** | `5%` | QS. Al-Baqarah: 215 | Musafir kehabisan bekal, bantuan darurat musibah/kesehatan mendadak |

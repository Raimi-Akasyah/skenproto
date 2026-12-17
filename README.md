# Penarafan Perusahaan Sosial - Prototaip (INSKEN)

Portal berasingan untuk SEMy. Data contoh sahaja. Semua di AWS region Malaysia (ap-southeast-5), akaun kuskop.
Kriteria ikut laman [SEMy](https://semy.com.my/) (kemas kini 17 Dis 2026).

## Halaman

| Halaman | Untuk | Isi |
|---|---|---|
| `index.html` | Pemohon | Self-check dengan muat naik dokumen (tanpa login), senarai program, log masuk / daftar, borang mohon, status permohonan |
| `admin.html` | Pegawai | Log masuk pegawai, senarai permohonan, semak dokumen ikut kriteria SEMy, jana slaid, dashboard |

Aliran: pemohon semak -> log masuk -> mohon -> pegawai semak dokumen -> jana slaid -> dashboard dikemas kini.

## Jalankan

```powershell
cd C:\Users\hp\.kiro\crew\workspace\skenproto
python -m http.server 8765 --bind 127.0.0.1
```

- Pemohon: http://localhost:8765/
- Pegawai: http://localhost:8765/admin.html

## Sumber AWS

- Lambda `insken-semak` (`lambda/handler.py`, `engine.py`, `slides.py`; perlu `python-pptx`, `pypdf`)
- API Gateway `0tdla0isw3` (laluan `/me/*` dan `/admin/*` dilindungi Cognito JWT)
- Cognito `ap-southeast-5_d40Xgo71O` (kumpulan `admin` untuk pegawai; daftar terus disahkan, tiada e-mel atau OTP)
- S3 `insken-semak-141287515082`
- Glue `insken_semak.apps`, Athena workgroup `insken-semak`
- Quick: data source `insken-semak-athena`, dataset `insken-semak-apps`, dashboard `insken-semak-dash`
- IAM role `insken-semak-role`, `insken-semak-quick-role`

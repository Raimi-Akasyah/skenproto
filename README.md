# Semak SE - Prototaip (INSKEN)

Prototaip portal berasingan untuk SEMy. Data contoh sahaja. Semua di AWS region Malaysia (ap-southeast-5), akaun kuskop.

## Item POC

| # | Item | AWS |
|---|------|-----|
| 1 | Self-check | API Gateway, Lambda, S3, Bedrock |
| 2 | Semakan dokumen dalaman | S3 (muat naik), Lambda (tutup data sensitif), Bedrock (baca angka) |
| 3 | Senarai program SE | Lambda, S3 |
| 6 | Laporan PPT + PDF | API Gateway, Lambda, S3 |
| 7 | Dashboard dalaman | Amazon Quick, Athena, Glue, S3 |

## Jalankan

```powershell
cd C:\Users\hp\.kiro\crew\workspace\skenproto
python -m http.server 8765 --bind 127.0.0.1
```

Buka http://localhost:8765. Dashboard Quick hanya keluar bila dibuka melalui pelayan, bukan terus dari fail.

## Sumber AWS

- Lambda: `insken-semak` (kod: `lambda/handler.py`, perlu `python-pptx`, `reportlab`, `pypdf`)
- IAM role: `insken-semak-role`, `insken-semak-quick-role`
- API: https://0tdla0isw3.execute-api.ap-southeast-5.amazonaws.com
- S3: `insken-semak-141287515082`
- Glue: `insken_semak.applications`, Athena workgroup `insken-semak`
- Quick: data source `insken-semak-athena`, dataset `insken-semak-apps`, dashboard `insken-semak-dash`

## Bina semula pakej Lambda

```powershell
pip install --platform manylinux2014_x86_64 --only-binary=:all: --python-version 3.12 -t build python-pptx reportlab pypdf
copy lambda\handler.py build\
```

Zip folder `build` dan muat naik ke Lambda `insken-semak`.

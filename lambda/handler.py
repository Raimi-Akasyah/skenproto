import json, os, re, io, csv, base64, uuid, random, zipfile, datetime
import boto3
from botocore.config import Config

REGION = os.environ.get("AWS_REGION", "ap-southeast-5")
MODEL = os.environ.get("MODEL_ID", "apac.amazon.nova-pro-v1:0")
BUCKET = os.environ.get("BUCKET", "insken-semak-141287515082")
DASH_ID = os.environ.get("DASHBOARD_ID", "insken-semak-dash")
QS_USER_ARN = os.environ.get("QS_USER_ARN", "")
ACCOUNT = os.environ.get("ACCOUNT_ID", "141287515082")

bedrock = boto3.client("bedrock-runtime")
s3 = boto3.client("s3", region_name=REGION, config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))

CRITERIA = {
    "tunas": ["Entiti berdaftar secara sah", "Tujuan penubuhan menyatakan misi sosial"],
    "seb": ["Entiti berdaftar secara sah", "Beroperasi sekurang-kurangnya 6 bulan",
            "Hasil perniagaan sekurang-kurangnya 30%", "Tujuan penubuhan menyatakan misi sosial"],
    "seac": ["Telah diiktiraf SE.B", "Beroperasi sekurang-kurangnya 2 tahun",
             "Hasil perniagaan sekurang-kurangnya 50%",
             "Sekurang-kurangnya 25% keuntungan disalurkan kepada misi sosial", "Ada laporan impak"],
}
ADVICE = {
    "Entiti berdaftar secara sah": "Daftarkan entiti anda dahulu.",
    "Tujuan penubuhan menyatakan misi sosial": "Kemas kini dokumen tujuan penubuhan supaya ada misi sosial.",
    "Beroperasi sekurang-kurangnya 6 bulan": "Tunggu sehingga 6 bulan beroperasi, atau mohon Tunas dahulu.",
    "Hasil perniagaan sekurang-kurangnya 30%": "Tambah hasil jualan produk atau perkhidmatan sehingga 30% atau lebih.",
    "Telah diiktiraf SE.B": "Mohon SE.B dahulu.",
    "Beroperasi sekurang-kurangnya 2 tahun": "Tunggu sehingga 2 tahun beroperasi.",
    "Hasil perniagaan sekurang-kurangnya 50%": "Tambah hasil perniagaan sehingga 50% atau lebih.",
    "Sekurang-kurangnya 25% keuntungan disalurkan kepada misi sosial": "Salurkan 25% keuntungan kepada misi sosial dan simpan bukti.",
    "Ada laporan impak": "Sediakan laporan impak.",
}
DOCS = ["Sijil pendaftaran", "Dokumen tujuan penubuhan", "Akaun pengurusan", "Akaun beraudit disatukan"]
PROGRAMMES = [
    {"nama": "Bengkel Pelan Perniagaan Sosial", "tahap": "Tunas", "info": "Asas menyediakan pelan perniagaan dan misi sosial."},
    {"nama": "Klinik Akreditasi", "tahap": "Tunas", "info": "Sesi tanya jawab tentang kelayakan."},
    {"nama": "Latihan Pengurusan Kewangan", "tahap": "SE.B", "info": "Akaun pengurusan dan pelaporan hasil."},
    {"nama": "Jaringan Pembeli dan Rakan", "tahap": "SE.B", "info": "Pertemuan dengan pembeli dan penyokong."},
    {"nama": "Bimbingan Pengukuran Impak", "tahap": "SE.Ac", "info": "Cara menyediakan laporan impak."},
    {"nama": "Pembiayaan dan Geran", "tahap": "SE.Ac", "info": "Maklumat peluang pembiayaan."},
]
APP_KEY = "data/applications/applications.csv"
APP_COLS = ["id", "pemohon", "tahap", "status", "bulan", "hasil_jualan", "komuniti", "negeri"]


# ---------- helpers ----------
def now():
    return datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8)))


def put_json(key, obj):
    s3.put_object(Bucket=BUCKET, Key=key, Body=json.dumps(obj, ensure_ascii=False).encode(),
                  ContentType="application/json", ServerSideEncryption="AES256")


def get_json(key, default=None):
    try:
        return json.loads(s3.get_object(Bucket=BUCKET, Key=key)["Body"].read())
    except s3.exceptions.NoSuchKey:
        return default


def presign_get(key, name=None):
    p = {"Bucket": BUCKET, "Key": key}
    if name:
        p["ResponseContentDisposition"] = f'attachment; filename="{name}"'
    return s3.generate_presigned_url("get_object", Params=p, ExpiresIn=900)


def redact(t):
    t = re.sub(r"\b\d{6}-?\d{2}-?\d{4}\b", "[NO. KP DITUTUP]", t)
    t = re.sub(r"(?<!\d)(?:\+?60|0)1\d[- ]?\d{3,4}[- ]?\d{4}(?!\d)", "[TELEFON DITUTUP]", t)
    t = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[E-MEL DITUTUP]", t)
    t = re.sub(r"\b\d{10,16}\b", "[AKAUN DITUTUP]", t)
    return t


def llm(system, user, max_tokens=400):
    r = bedrock.converse(modelId=MODEL, system=[{"text": system}],
                         messages=[{"role": "user", "content": [{"text": user}]}],
                         inferenceConfig={"maxTokens": max_tokens, "temperature": 0})
    return r["output"]["message"]["content"][0]["text"].strip()


def safe_name(n):
    n = re.sub(r"[^\w.\- ]", "_", n or "fail")[:120]
    return n or "fail"


# ---------- item 1: self-check ----------
def check(b):
    level = b.get("level")
    if level not in CRITERIA:
        return 400, {"error": "level tidak sah"}
    ans = b.get("answers") or []
    crit = CRITERIA[level]
    failed = [c for i, c in enumerate(crit) if i >= len(ans) or ans[i] is not True]
    out = {"id": uuid.uuid4().hex[:12], "level": level, "score": len(crit) - len(failed), "total": len(crit),
           "eligible": not failed, "steps": [{"criterion": c, "advice": ADVICE[c]} for c in failed]}
    try:
        out["summary"] = llm("Anda pembantu akreditasi Perusahaan Sosial (SE) Malaysia. Tulis 2 ayat Bahasa Melayu mudah "
                             "kepada pemohon tentang keputusan semakan ini. Guna hanya fakta dalam JSON. "
                             "Jangan terangkan apa itu INSKEN. Jangan ubah keputusan.",
                             json.dumps(out, ensure_ascii=False), 150)
        out["summary_source"] = "ai"
    except Exception:
        out["summary"] = "Anda layak memohon." if out["eligible"] else "Anda belum layak. Ikut langkah di bawah."
        out["summary_source"] = "fixed"
    out["time"] = now().isoformat()
    put_json(f"checks/{out['time'][:10]}/{out['id']}.json", out)
    return 200, out


# ---------- item 3: programmes ----------
def programmes(b):
    p = get_json("data/programmes.json")
    if p is None:
        p = PROGRAMMES
        put_json("data/programmes.json", p)
    return 200, {"programmes": p}


def interest(b):
    name = (b.get("programme") or "")[:200]
    if not name:
        return 400, {"error": "program kosong"}
    rec = {"programme": name, "on": bool(b.get("on", True)), "time": now().isoformat()}
    put_json(f"interests/{uuid.uuid4().hex}.json", rec)
    return 200, {"ok": True}


# ---------- item 2: document review ----------
def upload_url(b):
    app = re.sub(r"[^\w-]", "", b.get("app") or "") or uuid.uuid4().hex[:12]
    try:
        doc = int(b.get("doc"))
        assert 0 <= doc < len(DOCS)
    except Exception:
        return 400, {"error": "dokumen tidak sah"}
    key = f"uploads/{app}/{doc}/{safe_name(b.get('filename'))}"
    url = s3.generate_presigned_url("put_object", Params={"Bucket": BUCKET, "Key": key}, ExpiresIn=600)
    return 200, {"app": app, "key": key, "url": url}


def _xml_text(data):
    return re.sub(r"<[^>]+>", " ", data.decode("utf-8", "ignore"))


def extract_text(key, body):
    k = key.lower()
    if k.endswith(".pdf"):
        from pypdf import PdfReader
        r = PdfReader(io.BytesIO(body))
        return "\n".join((p.extract_text() or "") for p in r.pages[:30])
    if k.endswith(".docx"):
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            return _xml_text(z.read("word/document.xml").replace(b"</w:p>", b"</w:p>\n"))
    if k.endswith(".xlsx"):
        with zipfile.ZipFile(io.BytesIO(body)) as z:
            ss = []
            if "xl/sharedStrings.xml" in z.namelist():
                ss = re.findall(r"<si>(.*?)</si>", z.read("xl/sharedStrings.xml").decode("utf-8", "ignore"), re.S)
                ss = [re.sub(r"<[^>]+>", "", s) for s in ss]
            out = []
            for n in sorted(x for x in z.namelist() if x.startswith("xl/worksheets/sheet")):
                for row in re.findall(r"<row[^>]*>(.*?)</row>", z.read(n).decode("utf-8", "ignore"), re.S):
                    cells = []
                    for attrs, v in re.findall(r"<c([^>]*)>.*?<v>(.*?)</v>", row, re.S):
                        if 't="s"' in attrs and v.isdigit() and int(v) < len(ss):
                            v = ss[int(v)]
                        cells.append(v)
                    out.append(" | ".join(cells))
            return "\n".join(out)
    return body.decode("utf-8", "ignore")


def analyze(b):
    key = b.get("key")
    src = "teks"
    if key:
        if not str(key).startswith("uploads/"):
            return 400, {"error": "kunci tidak sah"}
        body = s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()
        try:
            text = extract_text(key, body)
        except Exception:
            text = ""
        src = key.rsplit("/", 1)[-1]
    else:
        text = b.get("text") or ""
    text = redact(text[:20000])  # sensitive data closed BEFORE Bedrock
    out = {"source": src, "redacted": text[:4000]}
    try:
        raw = llm("Keluarkan JSON sahaja: {\"hasil_perniagaan\": nombor atau null, \"hasil_jualan\": nombor atau null}. "
                  "hasil_perniagaan = jumlah hasil. hasil_jualan = hasil jualan produk atau perkhidmatan. "
                  "Nombor dalam RM tanpa koma. Jika tiada, null.", text or "(kosong)", 100)
        out["figures"] = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
        out["figures_source"] = "ai"
    except Exception:
        out["figures"] = {"hasil_perniagaan": None, "hasil_jualan": None}
        out["figures_source"] = "fixed"
    f = out["figures"]
    try:
        a, s_ = float(f["hasil_perniagaan"]), float(f["hasil_jualan"])
        out["ratio_pct"] = round(s_ / a * 100, 1) if a else None
    except Exception:
        out["ratio_pct"] = None
    out["note"] = "Nisbah dikira oleh kod. Angka perlu disahkan setiausaha."
    out["time"] = now().isoformat()
    put_json(f"reviews/{uuid.uuid4().hex}.json", out)
    return 200, out


def review_status(b):
    app = re.sub(r"[^\w-]", "", b.get("app") or "")
    have = [False] * len(DOCS)
    if app:
        r = s3.list_objects_v2(Bucket=BUCKET, Prefix=f"uploads/{app}/")
        for o in r.get("Contents", []):
            try:
                have[int(o["Key"].split("/")[2])] = True
            except Exception:
                pass
    return 200, {"docs": [{"name": d, "have": h} for d, h in zip(DOCS, have)], "complete": all(have)}


# ---------- sample application data (for items 6, 7) ----------
def load_apps():
    try:
        raw = s3.get_object(Bucket=BUCKET, Key=APP_KEY)["Body"].read().decode()
        return list(csv.DictReader(io.StringIO(raw)))
    except s3.exceptions.NoSuchKey:
        return seed_apps()


def seed_apps():
    rnd = random.Random(7)
    jenis = ["Syarikat", "Koperasi", "Pertubuhan", "Enterprise"]
    huruf = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    tahap = ["Tunas"] * 4 + ["SE.B"] * 5 + ["SE.Ac"] * 1
    status = ["Lulus"] * 6 + ["Dalam semakan"] * 3 + ["Tidak lulus"] * 1
    kom = ["B40", "Orang Asli", "OKU", "Wanita", "Belia", "Warga emas"]
    neg = ["Selangor", "Kuala Lumpur", "Johor", "Sabah", "Sarawak", "Kelantan", "Perak", "Kedah", "Pulau Pinang", "Pahang"]
    bulan = ["2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"]
    rows = []
    for i in range(1, 121):
        t = rnd.choice(tahap)
        rows.append({"id": f"P{i:04d}", "pemohon": f"{rnd.choice(jenis)} Contoh {huruf[i % 26]}{i}",
                     "tahap": t, "status": rnd.choice(status), "bulan": rnd.choice(bulan),
                     "hasil_jualan": str(rnd.randint(20, 900) * 1000 * (3 if t == "SE.Ac" else 1)),
                     "komuniti": rnd.choice(kom), "negeri": rnd.choice(neg)})
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=APP_COLS)
    w.writeheader()
    w.writerows(rows)
    s3.put_object(Bucket=BUCKET, Key=APP_KEY, Body=buf.getvalue().encode(), ContentType="text/csv",
                  ServerSideEncryption="AES256")
    return rows


def stats(rows):
    def cnt(k):
        d = {}
        for r in rows:
            d[r[k]] = d.get(r[k], 0) + 1
        return dict(sorted(d.items()))
    total_sales = sum(int(r["hasil_jualan"]) for r in rows)
    lulus = sum(1 for r in rows if r["status"] == "Lulus")
    return {"jumlah": len(rows), "lulus": lulus,
            "dalam_semakan": sum(1 for r in rows if r["status"] == "Dalam semakan"),
            "tidak_lulus": sum(1 for r in rows if r["status"] == "Tidak lulus"),
            "kadar_lulus": round(lulus / len(rows) * 100) if rows else 0,
            "hasil_jualan": total_sales, "tahap": cnt("tahap"), "komuniti": cnt("komuniti"),
            "bulan": cnt("bulan"), "negeri": cnt("negeri")}


def rm(n):
    return f"RM {n:,.0f}"


# ---------- item 6: report PPT + PDF ----------
def build_pptx(st, rows, tarikh, ringkasan):
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    navy = RGBColor(0x1F, 0x4E, 0x79)
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    blank = p.slide_layouts[6]

    def title(s, text):
        tb = s.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.9)).text_frame
        tb.text = text
        tb.paragraphs[0].runs[0].font.size = Pt(30)
        tb.paragraphs[0].runs[0].font.bold = True
        tb.paragraphs[0].runs[0].font.color.rgb = navy

    def table(s, data, top, widths):
        t = s.shapes.add_table(len(data), len(data[0]), Inches(0.5), Inches(top),
                               Inches(sum(widths)), Inches(0.35 * len(data))).table
        for j, w in enumerate(widths):
            t.columns[j].width = Inches(w)
        for i, r in enumerate(data):
            for j, v in enumerate(r):
                c = t.cell(i, j)
                c.text = str(v)
                c.text_frame.paragraphs[0].runs[0].font.size = Pt(12)

    s = p.slides.add_slide(blank)
    title(s, "Laporan Permohonan Akreditasi SE")
    tb = s.shapes.add_textbox(Inches(0.5), Inches(1.4), Inches(12), Inches(1)).text_frame
    tb.text = f"Untuk Jawatankuasa. Tarikh: {tarikh}. Data contoh."
    tb.paragraphs[0].runs[0].font.size = Pt(18)

    s = p.slides.add_slide(blank)
    title(s, "Ringkasan")
    table(s, [["Perkara", "Nilai"], ["Permohonan diterima", st["jumlah"]], ["Lulus", st["lulus"]],
              ["Dalam semakan", st["dalam_semakan"]], ["Tidak lulus", st["tidak_lulus"]],
              ["Kadar lulus", f"{st['kadar_lulus']}%"], ["Jumlah hasil jualan", rm(st["hasil_jualan"])]],
          1.4, [6, 4])
    tb = s.shapes.add_textbox(Inches(0.5), Inches(4.4), Inches(12.3), Inches(2)).text_frame
    tb.word_wrap = True
    tb.text = ringkasan
    tb.paragraphs[0].runs[0].font.size = Pt(14)

    s = p.slides.add_slide(blank)
    title(s, "Permohonan ikut tahap dan komuniti")
    table(s, [["Tahap", "Bilangan"]] + [[k, v] for k, v in st["tahap"].items()], 1.4, [3, 2])
    t2 = [["Komuniti", "Bilangan"]] + [[k, v] for k, v in st["komuniti"].items()]
    tt = s.shapes.add_table(len(t2), 2, Inches(7), Inches(1.4), Inches(5), Inches(0.35 * len(t2))).table
    for i, r in enumerate(t2):
        for j, v in enumerate(r):
            tt.cell(i, j).text = str(v)

    pend = [r for r in rows if r["status"] == "Dalam semakan"][:12]
    s = p.slides.add_slide(blank)
    title(s, "Permohonan untuk keputusan")
    table(s, [["ID", "Pemohon", "Tahap", "Negeri"]] + [[r["id"], r["pemohon"], r["tahap"], r["negeri"]] for r in pend],
          1.3, [1.5, 5.5, 2, 3])
    buf = io.BytesIO()
    p.save(buf)
    return buf.getvalue()


def build_pdf(st, rows, tarikh, ringkasan):
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib import colors
    ss = getSampleStyleSheet()
    buf = io.BytesIO()
    sty = TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DCE6F2")),
                      ("GRID", (0, 0), (-1, -1), .5, colors.grey)])

    def tb(d, w):
        t = Table(d, colWidths=w)
        t.setStyle(sty)
        return t
    pend = [r for r in rows if r["status"] == "Dalam semakan"][:20]
    el = [Paragraph("Laporan Permohonan Akreditasi SE", ss["Title"]),
          Paragraph(f"Untuk Jawatankuasa. Tarikh: {tarikh}. Data contoh.", ss["Normal"]), Spacer(1, 10),
          Paragraph("Ringkasan", ss["Heading2"]),
          tb([["Perkara", "Nilai"], ["Permohonan diterima", st["jumlah"]], ["Lulus", st["lulus"]],
              ["Dalam semakan", st["dalam_semakan"]], ["Tidak lulus", st["tidak_lulus"]],
              ["Kadar lulus", f"{st['kadar_lulus']}%"], ["Jumlah hasil jualan", rm(st["hasil_jualan"])]], [220, 160]),
          Spacer(1, 8), Paragraph(ringkasan, ss["Normal"]),
          Paragraph("Ikut tahap", ss["Heading2"]), tb([["Tahap", "Bilangan"]] + [[k, v] for k, v in st["tahap"].items()], [220, 160]),
          Paragraph("Ikut komuniti", ss["Heading2"]), tb([["Komuniti", "Bilangan"]] + [[k, v] for k, v in st["komuniti"].items()], [220, 160]),
          Paragraph("Permohonan untuk keputusan", ss["Heading2"]),
          tb([["ID", "Pemohon", "Tahap", "Negeri"]] + [[r["id"], r["pemohon"], r["tahap"], r["negeri"]] for r in pend], [60, 220, 70, 110])]
    SimpleDocTemplate(buf, pagesize=A4).build(el)
    return buf.getvalue()


def report(b):
    rows = load_apps()
    st = stats(rows)
    tarikh = now().strftime("%d/%m/%Y")
    fixed = (f"{st['jumlah']} permohonan diterima. {st['lulus']} lulus ({st['kadar_lulus']}%), "
             f"{st['dalam_semakan']} dalam semakan, {st['tidak_lulus']} tidak lulus.")
    try:
        ringkasan = llm("Tulis 3 ayat Bahasa Melayu formal untuk jawatankuasa. Guna hanya angka dalam JSON. "
                        "Jangan tambah angka lain. Angka 'tahap' dan 'komuniti' ialah bilangan SEMUA permohonan, "
                        "bukan permohonan yang lulus. 'kadar_lulus' ialah peratus.", json.dumps({k: st[k] for k in
                        ["jumlah", "lulus", "dalam_semakan", "tidak_lulus", "kadar_lulus", "tahap", "komuniti"]},
                        ensure_ascii=False), 250)
        src = "ai"
    except Exception:
        ringkasan, src = fixed, "fixed"
    stamp = now().strftime("%Y%m%d-%H%M%S")
    k1, k2 = f"reports/{stamp}/laporan.pptx", f"reports/{stamp}/laporan.pdf"
    s3.put_object(Bucket=BUCKET, Key=k1, Body=build_pptx(st, rows, tarikh, ringkasan), ServerSideEncryption="AES256",
                  ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation")
    s3.put_object(Bucket=BUCKET, Key=k2, Body=build_pdf(st, rows, tarikh, ringkasan), ServerSideEncryption="AES256",
                  ContentType="application/pdf")
    return 200, {"stats": st, "summary": ringkasan, "summary_source": src,
                 "pptx": presign_get(k1, f"laporan-{stamp}.pptx"), "pdf": presign_get(k2, f"laporan-{stamp}.pdf")}


# ---------- item 7: Quick dashboard ----------
def dashboard(b):
    st = stats(load_apps())
    out = {"stats": st}
    try:
        qs = boto3.client("quicksight", region_name=REGION)
        origin = str(b.get("origin") or "")
        kw = {}
        if re.match(r"^(https://[\w.-]+(:\d+)?|http://(localhost|127\.0\.0\.1)(:\d+)?)$", origin):
            kw["AllowedDomains"] = [origin]
        r = qs.generate_embed_url_for_registered_user(
            AwsAccountId=ACCOUNT, UserArn=QS_USER_ARN, SessionLifetimeInMinutes=60,
            ExperienceConfiguration={"Dashboard": {"InitialDashboardId": DASH_ID}},
            **kw)
        out["embed_url"] = r["EmbedUrl"]
    except Exception as e:
        out["embed_error"] = type(e).__name__
    return 200, out


ROUTES = {"/check": check, "/programmes": programmes, "/interest": interest,
          "/upload-url": upload_url, "/analyze": analyze, "/review-status": review_status,
          "/report": report, "/dashboard": dashboard}


def handler(event, context):
    h = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "content-type",
         "Content-Type": "application/json"}
    path = (event.get("rawPath") or "").rstrip("/")
    if event.get("requestContext", {}).get("http", {}).get("method") == "OPTIONS":
        return {"statusCode": 204, "headers": h}
    fn = ROUTES.get(path)
    if not fn:
        return {"statusCode": 404, "headers": h, "body": json.dumps({"error": "tiada"})}
    try:
        body = event.get("body") or "{}"
        if event.get("isBase64Encoded"):
            body = base64.b64decode(body).decode()
        code, data = fn(json.loads(body))
    except Exception as e:
        print("ERR", path, repr(e))
        code, data = 500, {"error": "ralat pelayan"}
    return {"statusCode": code, "headers": h, "body": json.dumps(data, ensure_ascii=False)}

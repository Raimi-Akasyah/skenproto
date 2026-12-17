import json, os, re, io, base64, uuid, random, datetime
import boto3
from botocore.config import Config
import engine

REGION = os.environ.get("AWS_REGION", "ap-southeast-5")
BUCKET = os.environ.get("BUCKET", "insken-semak-141287515082")
DASH_ID = os.environ.get("DASHBOARD_ID", "insken-semak-dash")
QS_USER_ARN = os.environ.get("QS_USER_ARN", "")
ACCOUNT = os.environ.get("ACCOUNT_ID", "141287515082")
s3 = boto3.client("s3", region_name=REGION, config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))

PROGRAMMES = [
    {"nama": "Kursus Asas Keusahawanan Sosial", "tahap": "Tunas", "info": "Kursus asas anjuran INSKEN. Digalakkan sebelum memohon SE.B."},
    {"nama": "Klinik Penarafan SE", "tahap": "Tunas", "info": "Sesi tanya jawab tentang kriteria dan dokumen."},
    {"nama": "Latihan Pengurusan Kewangan", "tahap": "SE.B", "info": "Akaun pengurusan dan pelaporan hasil perniagaan."},
    {"nama": "Jaringan Pembeli dan Rakan", "tahap": "SE.B", "info": "Pertemuan dengan pembeli dan penyokong."},
    {"nama": "Bimbingan Pengukuran Impak", "tahap": "SE.Ac", "info": "Cara menyediakan laporan pengukuran impak."},
    {"nama": "Pembiayaan dan Geran", "tahap": "SE.Ac", "info": "Maklumat peluang pembiayaan."},
]
STATUS = ["Dihantar", "Disemak", "Slaid dijana"]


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


def presign_put(key):
    return s3.generate_presigned_url("put_object", Params={"Bucket": BUCKET, "Key": key}, ExpiresIn=600)


def safe(n, maxlen=120):
    return re.sub(r"[^\w.\- ]", "_", str(n or "fail"))[:maxlen] or "fail"


def clean_id(v):
    return re.sub(r"[^\w-]", "", str(v or ""))[:40]


def read_docs(prefix):
    """Baca dokumen di bawah prefix/<doc_id>/<fail>. Pulangkan {doc_id: teks}."""
    texts = {}
    r = s3.list_objects_v2(Bucket=BUCKET, Prefix=prefix)
    for o in r.get("Contents", []):
        parts = o["Key"][len(prefix):].split("/")
        if len(parts) != 2 or parts[0] not in engine.DOCS:
            continue
        body = s3.get_object(Bucket=BUCKET, Key=o["Key"])["Body"].read()
        texts[parts[0]] = (texts.get(parts[0], "") + "\n" + engine.extract_text(parts[1], body)).strip() or " "
    return texts


def list_docs(prefix):
    out = []
    for o in s3.list_objects_v2(Bucket=BUCKET, Prefix=prefix).get("Contents", []):
        parts = o["Key"][len(prefix):].split("/")
        if len(parts) == 2 and parts[0] in engine.DOCS:
            out.append({"doc": parts[0], "nama": engine.DOCS[parts[0]], "fail": parts[1], "key": o["Key"]})
    return out


# ---------- data untuk dashboard (Athena / Quick baca data/apps/) ----------
def flat_row(app):
    return {"id": app["id"], "pemohon": app["pemohon"], "tahap": engine.LEVEL_NAME[app["level"]].split(" ")[0],
            "status": app["status"], "bulan": app["submitted_at"][:7],
            "hasil_jualan": int(app.get("hasil_jualan") or 0), "komuniti": app.get("komuniti") or "-",
            "negeri": app.get("negeri") or "-", "skor": int(app.get("skor") or 0),
            "penarafan": app.get("penarafan") or "-"}


def save_app(app):
    put_json(f"records/{app['id']}.json", app)
    s3.put_object(Bucket=BUCKET, Key=f"data/apps/{app['id']}.json",
                  Body=json.dumps(flat_row(app), ensure_ascii=False).encode(), ServerSideEncryption="AES256")


def seed_rows():
    rnd = random.Random(7)
    kom = ["B40", "Orang Asli", "OKU", "Wanita", "Belia", "Warga emas"]
    neg = ["Selangor", "Kuala Lumpur", "Johor", "Sabah", "Sarawak", "Kelantan", "Perak", "Kedah", "Pulau Pinang", "Pahang"]
    rows = []
    for i in range(1, 121):
        t = rnd.choice(["Tunas"] * 4 + ["SE.B"] * 5 + ["SE.Ac"])
        st = rnd.choice(["Dihantar"] * 3 + ["Disemak"] * 4 + ["Slaid dijana"] * 3)
        rows.append({"id": f"C{i:04d}", "pemohon": f"Organisasi Contoh {i}", "tahap": t, "status": st,
                     "bulan": rnd.choice(["2026-07", "2026-08", "2026-09", "2026-10", "2026-11", "2026-12"]),
                     "hasil_jualan": rnd.randint(20, 900) * 1000 * (3 if t == "SE.Ac" else 1),
                     "komuniti": rnd.choice(kom), "negeri": rnd.choice(neg), "skor": rnd.randint(2, 6),
                     "penarafan": t if st != "Dihantar" else "-"})
    return rows


def all_rows():
    rows, has_seed = [], False
    for o in s3.list_objects_v2(Bucket=BUCKET, Prefix="data/apps/").get("Contents", []):
        has_seed = has_seed or o["Key"].endswith("/contoh.json")
        raw = s3.get_object(Bucket=BUCKET, Key=o["Key"])["Body"].read().decode()
        rows += [json.loads(l) for l in raw.splitlines() if l.strip()]
    if not has_seed:  # data contoh sejarah supaya dashboard tidak kosong
        seed = seed_rows()
        s3.put_object(Bucket=BUCKET, Key="data/apps/contoh.json", ServerSideEncryption="AES256",
                      Body="\n".join(json.dumps(r, ensure_ascii=False) for r in seed).encode())
        rows += seed
    return rows


def stats(rows):
    def cnt(k):
        d = {}
        for r in rows:
            d[r[k]] = d.get(r[k], 0) + 1
        return dict(sorted(d.items()))
    return {"jumlah": len(rows), "hasil_jualan": sum(int(r["hasil_jualan"]) for r in rows),
            "status": cnt("status"), "tahap": cnt("tahap"), "komuniti": cnt("komuniti"), "bulan": cnt("bulan")}


# ---------- awam: self-check di laman utama ----------
def sc_upload(b, u):
    sid = clean_id(b.get("sid")) or uuid.uuid4().hex[:16]
    doc = b.get("doc")
    if doc not in engine.DOCS:
        return 400, {"error": "dokumen tidak sah"}
    key = f"selfcheck/{sid}/{doc}/{safe(b.get('filename'))}"
    return 200, {"sid": sid, "key": key, "url": presign_put(key)}


def sc_check(b, u):
    sid, level = clean_id(b.get("sid")), b.get("level")
    if not sid or level not in engine.LEVEL_DOCS:
        return 400, {"error": "permintaan tidak sah"}
    res = engine.evaluate(level, read_docs(f"selfcheck/{sid}/"))
    put_json(f"selfcheck-results/{now():%Y-%m-%d}/{sid}-{level}.json", res)
    return 200, res


def programmes(b, u):
    return 200, {"programmes": PROGRAMMES}


# ---------- pemohon (login) ----------
def me_upload(b, u):
    draft = clean_id(b.get("draft")) or uuid.uuid4().hex[:12]
    doc = b.get("doc")
    if doc not in engine.DOCS:
        return 400, {"error": "dokumen tidak sah"}
    key = f"apply/{u['sub']}/{draft}/{doc}/{safe(b.get('filename'))}"
    return 200, {"draft": draft, "key": key, "url": presign_put(key)}


def me_apply(b, u):
    draft, level = clean_id(b.get("draft")), b.get("level")
    nama = str(b.get("pemohon") or "").strip()[:150]
    if not draft or level not in engine.LEVEL_DOCS or not nama:
        return 400, {"error": "Lengkapkan nama organisasi, tahap dan dokumen."}
    docs = list_docs(f"apply/{u['sub']}/{draft}/")
    have = {d["doc"] for d in docs}
    missing = [engine.DOCS[d] for d in engine.LEVEL_DOCS[level] if d not in have]
    if missing:
        return 400, {"error": "Dokumen wajib belum dimuat naik: " + ", ".join(missing)}
    t = now()
    app = {"id": f"P{t:%y%m%d}-{uuid.uuid4().hex[:5].upper()}", "sub": u["sub"], "email": u.get("email", ""),
           "pemohon": nama, "level": level, "jenis": str(b.get("jenis") or "")[:40],
           "negeri": str(b.get("negeri") or "")[:40], "komuniti": str(b.get("komuniti") or "")[:40],
           "hasil_jualan": int(float(b.get("hasil_jualan") or 0)), "draft": draft, "docs": docs,
           "status": "Dihantar", "submitted_at": t.isoformat(), "skor": 0, "penarafan": "-"}
    save_app(app)
    put_json(f"by-user/{u['sub']}/{app['id']}.json", {"id": app["id"]})
    return 200, {"id": app["id"], "status": app["status"]}


def me_apps(b, u):
    out = []
    for o in s3.list_objects_v2(Bucket=BUCKET, Prefix=f"by-user/{u['sub']}/").get("Contents", []):
        a = get_json(f"records/{o['Key'].rsplit('/', 1)[-1]}")
        if a:
            out.append({k: a.get(k) for k in ("id", "pemohon", "level", "status", "submitted_at")})
    return 200, {"apps": sorted(out, key=lambda x: x["submitted_at"], reverse=True)}


# ---------- admin ----------
def ad_apps(b, u):
    out = []
    for o in s3.list_objects_v2(Bucket=BUCKET, Prefix="records/").get("Contents", []):
        a = get_json(o["Key"])
        if a:
            out.append({k: a.get(k) for k in ("id", "pemohon", "level", "status", "submitted_at", "skor",
                                              "penarafan", "negeri", "komuniti", "jenis")})
            out[-1]["level_name"] = engine.LEVEL_NAME[a["level"]]
    return 200, {"apps": sorted(out, key=lambda x: x["submitted_at"], reverse=True)}


def _load(b):
    app = get_json(f"records/{clean_id(b.get('id'))}.json")
    if not app:
        raise LookupError
    return app


def ad_get(b, u):
    app = _load(b)
    for d in app["docs"]:
        d["url"] = presign_get(d["key"])
    return 200, {"app": app, "review": get_json(f"reviews/{app['id']}.json"),
                 "slides": presign_get(app["slides_key"], f"{app['id']}.pptx") if app.get("slides_key") else None}


def ad_review(b, u):
    app = _load(b)
    res = engine.evaluate(app["level"], read_docs(f"apply/{app['sub']}/{app['draft']}/"))
    res["disemak_oleh"], res["disemak_pada"] = u.get("email", "pegawai"), now().isoformat()
    put_json(f"reviews/{app['id']}.json", res)
    app.update(status="Disemak", skor=res["skor"], penarafan=(res["penarafan"]["nama"].split(" ")[0]
                                                              if res["penarafan"]["tahap"] else "Tiada"))
    if res["angka"].get("hasil_perniagaan"):
        app["hasil_jualan"] = int(res["angka"]["hasil_perniagaan"])
    save_app(app)
    return 200, {"app": app, "review": res}


def ad_slides(b, u):
    import slides
    app = _load(b)
    review = get_json(f"reviews/{app['id']}.json")
    if not review:
        return 400, {"error": "Semak dokumen dahulu sebelum jana slaid."}
    key = f"slides/{app['id']}/{now():%Y%m%d-%H%M%S}.pptx"
    s3.put_object(Bucket=BUCKET, Key=key, Body=slides.build(app, review, now().strftime("%d/%m/%Y")),
                  ServerSideEncryption="AES256",
                  ContentType="application/vnd.openxmlformats-officedocument.presentationml.presentation")
    app.update(status="Slaid dijana", slides_key=key)
    save_app(app)
    return 200, {"app": app, "slides": presign_get(key, f"{app['id']}.pptx")}


def ad_dashboard(b, u):
    out = {"stats": stats(all_rows())}
    try:
        qs = boto3.client("quicksight", region_name=REGION)
        origin, kw = str(b.get("origin") or ""), {}
        if re.match(r"^(https://[\w.-]+(:\d+)?|http://(localhost|127\.0\.0\.1)(:\d+)?)$", origin):
            kw["AllowedDomains"] = [origin]
        out["embed_url"] = qs.generate_embed_url_for_registered_user(
            AwsAccountId=ACCOUNT, UserArn=QS_USER_ARN, SessionLifetimeInMinutes=60,
            ExperienceConfiguration={"Dashboard": {"InitialDashboardId": DASH_ID}}, **kw)["EmbedUrl"]
    except Exception as e:
        out["embed_error"] = type(e).__name__
    return 200, out


PUBLIC = {"/sc/upload-url": sc_upload, "/sc/check": sc_check, "/programmes": programmes}
USER = {"/me/upload-url": me_upload, "/me/apply": me_apply, "/me/apps": me_apps}
ADMIN = {"/admin/apps": ad_apps, "/admin/get": ad_get, "/admin/review": ad_review,
         "/admin/slides": ad_slides, "/admin/dashboard": ad_dashboard}


def handler(event, context):
    # Cognito PreSignUp: sahkan akaun terus, tiada e-mel atau OTP dihantar
    if event.get("triggerSource", "").startswith("PreSignUp"):
        event["response"]["autoConfirmUser"] = True
        event["response"]["autoVerifyEmail"] = False
        return event
    h = {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "content-type,authorization",
         "Content-Type": "application/json"}
    path = (event.get("rawPath") or "").rstrip("/")
    claims = (((event.get("requestContext") or {}).get("authorizer") or {}).get("jwt") or {}).get("claims") or {}
    groups = str(claims.get("cognito:groups") or "")
    user = {"sub": claims.get("sub"), "email": claims.get("email") or claims.get("username")}
    if path in PUBLIC:
        fn = PUBLIC[path]
    elif path in USER:
        fn = USER[path] if user["sub"] else None
    elif path in ADMIN:
        fn = ADMIN[path] if user["sub"] and "admin" in groups else None
    else:
        return {"statusCode": 404, "headers": h, "body": json.dumps({"error": "tiada"})}
    if not fn:
        msg = "Akses pegawai sahaja." if user["sub"] else "Sila log masuk."
        return {"statusCode": 403, "headers": h, "body": json.dumps({"error": msg})}
    try:
        body = event.get("body") or "{}"
        if event.get("isBase64Encoded"):
            body = base64.b64decode(body).decode()
        code, data = fn(json.loads(body), user)
    except LookupError:
        code, data = 404, {"error": "Permohonan tidak dijumpai."}
    except Exception as e:
        print("ERR", path, repr(e))
        code, data = 500, {"error": "Ralat pelayan."}
    return {"statusCode": code, "headers": h, "body": json.dumps(data, ensure_ascii=False, default=str)}

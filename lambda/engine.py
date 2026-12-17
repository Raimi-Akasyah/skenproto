"""Enjin semakan ikut kriteria Penarafan Perusahaan Sosial (SEMy, semy.com.my, kemas kini 17 Dis 2026).
Nombor dan tempoh dikira oleh kod. AI (Bedrock) hanya baca dokumen dan beri bukti."""
import io, re, json, zipfile, datetime, os
import boto3

MODEL = os.environ.get("MODEL_ID", "apac.amazon.nova-pro-v1:0")
bedrock = boto3.client("bedrock-runtime")

DOCS = {
    "sijil": "Sijil pendaftaran (SSM / ROS / SKM)",
    "tujuan": "Dokumen tujuan penubuhan (perlembagaan / M&A)",
    "akaun": "Akaun pengurusan atau akaun beraudit",
    "profil": "Profil organisasi (misi, kumpulan sasar, aktiviti)",
    "impak": "Laporan pengukuran impak",
    "seb": "Sijil penarafan SE.B",
}
LEVEL_DOCS = {
    "tunas": ["sijil", "tujuan", "profil"],
    "seb": ["sijil", "tujuan", "akaun", "profil"],
    "seac": ["sijil", "tujuan", "akaun", "profil", "impak", "seb"],
}
LEVEL_NAME = {"tunas": "Tunas Perusahaan Sosial", "seb": "SE.B (Asas)", "seac": "SE.Ac (Diakreditasi)"}

# (id, teks, jenis, nilai, dokumen sumber)
CRIT = {
    "daftar": ("Berdaftar dengan undang-undang bertulis di Malaysia", "ai", None, ["sijil"]),
    "deskripsi": ("Memenuhi deskripsi perusahaan sosial", "ai", None, ["tujuan", "profil"]),
    "misi": ("Didorong matlamat menangani isu sosial dan/atau alam sekitar", "ai", None, ["tujuan", "profil"]),
    "sasar": ("Mempunyai kumpulan sasar yang jelas", "ai", None, ["profil", "tujuan"]),
    "op6": ("Beroperasi sekurang-kurangnya 6 bulan", "bulan", 6, ["sijil"]),
    "op24": ("Beroperasi sekurang-kurangnya 2 tahun", "bulan", 24, ["sijil"]),
    "hasil10": ("Sekurang-kurangnya 10% hasil daripada aktiviti perniagaan", "hasil", 10, ["akaun"]),
    "hasil30": ("Sekurang-kurangnya 30% hasil daripada aktiviti perniagaan", "hasil", 30, ["akaun"]),
    "hasil50": ("Sekurang-kurangnya 50% hasil daripada aktiviti perniagaan", "hasil", 50, ["akaun"]),
    "salur25": ("Sekurang-kurangnya 25% keuntungan disalurkan kepada misi", "salur", 25, ["akaun"]),
    "sebdulu": ("Telah mendapat penarafan SE.B", "doc", None, ["seb"]),
    "impak": ("Mempunyai laporan pengukuran impak yang jelas", "ai", None, ["impak"]),
}
LEVEL_CRIT = {
    "tunas": ["daftar", "misi", "sasar", "hasil10"],
    "seb": ["deskripsi", "daftar", "op6", "misi", "sasar", "hasil30"],
    "seac": ["sebdulu", "op24", "hasil50", "salur25", "impak"],
}
ADVICE = {
    "daftar": "Daftarkan organisasi dengan SSM, ROS atau SKM, dan muat naik sijilnya.",
    "deskripsi": "Nyatakan dengan jelas dalam dokumen bahawa organisasi menjalankan perniagaan untuk misi sosial.",
    "misi": "Tulis misi sosial atau alam sekitar dalam dokumen tujuan penubuhan.",
    "sasar": "Nyatakan kumpulan sasar (contoh: B40, OKU, Orang Asli) dalam profil organisasi.",
    "op6": "Tunggu sehingga 6 bulan beroperasi, atau mohon Tunas dahulu.",
    "op24": "Tunggu sehingga 2 tahun beroperasi.",
    "hasil10": "Tambah hasil daripada jualan produk atau perkhidmatan sehingga 10% atau lebih.",
    "hasil30": "Tambah hasil daripada jualan produk atau perkhidmatan sehingga 30% atau lebih.",
    "hasil50": "Tambah hasil daripada jualan produk atau perkhidmatan sehingga 50% atau lebih.",
    "salur25": "Salurkan sekurang-kurangnya 25% keuntungan kepada misi dan tunjukkan dalam akaun.",
    "sebdulu": "Mohon penarafan SE.B dahulu.",
    "impak": "Sediakan laporan pengukuran impak sosial atau alam sekitar.",
}
COURSE = "Digalakkan mengikuti Kursus Asas Keusahawanan Sosial anjuran INSKEN."


def redact(t):
    t = re.sub(r"\b\d{6}-?\d{2}-?\d{4}\b", "[NO. KP DITUTUP]", t)
    t = re.sub(r"(?<!\d)(?:\+?60|0)1\d[- ]?\d{3,4}[- ]?\d{4}(?!\d)", "[TELEFON DITUTUP]", t)
    t = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[E-MEL DITUTUP]", t)
    t = re.sub(r"\b\d{10,16}\b", "[AKAUN DITUTUP]", t)
    return t


def llm(system, user, max_tokens=800):
    r = bedrock.converse(modelId=MODEL, system=[{"text": system}],
                         messages=[{"role": "user", "content": [{"text": user}]}],
                         inferenceConfig={"maxTokens": max_tokens, "temperature": 0})
    return r["output"]["message"]["content"][0]["text"].strip()


def _xml(data):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", data.decode("utf-8", "ignore")))


def extract_text(name, body):
    k = name.lower()
    try:
        if k.endswith(".pdf"):
            from pypdf import PdfReader
            return "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(body)).pages[:30])
        if k.endswith(".docx"):
            with zipfile.ZipFile(io.BytesIO(body)) as z:
                return _xml(z.read("word/document.xml").replace(b"</w:p>", b"</w:p>\n"))
        if k.endswith(".xlsx"):
            with zipfile.ZipFile(io.BytesIO(body)) as z:
                ss = []
                if "xl/sharedStrings.xml" in z.namelist():
                    ss = [re.sub(r"<[^>]+>", "", s) for s in re.findall(
                        r"<si>(.*?)</si>", z.read("xl/sharedStrings.xml").decode("utf-8", "ignore"), re.S)]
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
    except Exception:
        return ""


def _num(v):
    try:
        return float(str(v).replace(",", "").replace("RM", "").strip())
    except Exception:
        return None


def _months_since(d):
    try:
        y, m, dd = [int(x) for x in str(d)[:10].split("-")]
        t = datetime.date.today()
        return (t.year - y) * 12 + (t.month - m) - (1 if t.day < dd else 0)
    except Exception:
        return None


def evaluate(level, texts):
    """texts: {doc_id: teks asal}. Teks ditutup data sensitif SEBELUM ke Bedrock."""
    red = {k: redact(v)[:12000] for k, v in texts.items() if v is not None}
    have = {k for k, v in red.items() if v.strip()}
    crit_ids = []
    for lv in ("tunas", "seb", "seac"):
        crit_ids += [c for c in LEVEL_CRIT[lv] if c not in crit_ids]
    ai, ai_ok = {}, False
    if have:
        prompt_docs = "\n\n".join(f"=== {DOCS[k]} ===\n{v}" for k, v in red.items() if v.strip())
        want = {c: CRIT[c][0] for c in crit_ids if CRIT[c][1] == "ai"}
        sys = ("Anda pegawai semakan Penarafan Perusahaan Sosial Malaysia. Baca dokumen dan balas JSON SAHAJA: "
               '{"kriteria": {"<id>": {"status": "lulus"|"gagal"|"tidak pasti", "bukti": "petikan pendek dari dokumen"}}, '
               '"angka": {"tarikh_daftar": "YYYY-MM-DD atau null", "jumlah_hasil": nombor atau null, '
               '"hasil_perniagaan": nombor atau null, "keuntungan": nombor atau null, "keuntungan_disalur": nombor atau null}, '
               '"organisasi": {"nama": "nama organisasi atau null", "kumpulan_sasar": "ringkas atau null"}}. '
               "hasil_perniagaan = hasil daripada jualan produk atau perkhidmatan (bukan geran atau derma). "
               "Nombor dalam RM tanpa koma. Jangan teka. Jika tiada bukti, status 'tidak pasti'.")
        try:
            raw = llm(sys, "Kriteria: " + json.dumps(want, ensure_ascii=False) + "\n\nDokumen:\n" + prompt_docs)
            ai = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
            ai_ok = True
        except Exception:
            ai = {}
    ang = ai.get("angka") or {}
    months = _months_since(ang.get("tarikh_daftar"))
    jh, hp = _num(ang.get("jumlah_hasil")), _num(ang.get("hasil_perniagaan"))
    kn, ks = _num(ang.get("keuntungan")), _num(ang.get("keuntungan_disalur"))
    hasil_pct = round(hp / jh * 100, 1) if jh and hp is not None else None
    salur_pct = round(ks / kn * 100, 1) if kn and ks is not None else None

    results = []
    for c in crit_ids:
        text, kind, val, src = CRIT[c]
        missing = [DOCS[s] for s in src if s not in have]
        if len(missing) == len(src):
            st, ev = "gagal", "Dokumen tiada: " + ", ".join(missing)
        elif kind == "doc":
            st, ev = "lulus", "Dokumen dimuat naik"
        elif kind == "bulan":
            if months is None:
                st, ev = "tidak pasti", "Tarikh daftar tidak dijumpai"
            else:
                st, ev = ("lulus" if months >= val else "gagal"), f"Beroperasi {months} bulan (dikira dari tarikh daftar {ang.get('tarikh_daftar')})"
        elif kind == "hasil":
            if hasil_pct is None:
                st, ev = "tidak pasti", "Angka hasil tidak dijumpai dalam akaun"
            else:
                st, ev = ("lulus" if hasil_pct >= val else "gagal"), f"Hasil perniagaan {hasil_pct}% (RM {hp:,.0f} / RM {jh:,.0f})"
        elif kind == "salur":
            if salur_pct is None:
                st, ev = "tidak pasti", "Angka keuntungan disalur tidak dijumpai"
            else:
                st, ev = ("lulus" if salur_pct >= val else "gagal"), f"Disalur {salur_pct}% (RM {ks:,.0f} / RM {kn:,.0f})"
        else:
            r = (ai.get("kriteria") or {}).get(c) or {}
            st = r.get("status") if r.get("status") in ("lulus", "gagal", "tidak pasti") else "tidak pasti"
            ev = (r.get("bukti") or ("Perlu semakan pegawai" if not ai_ok else "Tiada bukti dalam dokumen"))[:300]
        results.append({"id": c, "kriteria": text, "status": st, "bukti": ev,
                        "nasihat": ADVICE[c] if st != "lulus" else ""})
    by_id = {r["id"]: r for r in results}

    def verdict_of(lv):
        rs = [by_id[c] for c in LEVEL_CRIT[lv]]
        if all(r["status"] == "lulus" for r in rs):
            return "layak"
        if any(r["status"] == "gagal" for r in rs):
            return "tidak layak"
        return "perlu semakan pegawai"
    tahap = {lv: verdict_of(lv) for lv in ("tunas", "seb", "seac")}
    # SE.Ac perlukan SE.B dahulu; Tunas ialah tahap paling asas
    rated = "seac" if tahap["seac"] == "layak" else "seb" if tahap["seb"] == "layak" else \
        "tunas" if tahap["tunas"] == "layak" else None
    mine = [by_id[c] for c in LEVEL_CRIT[level]]
    lulus = sum(1 for r in mine if r["status"] == "lulus")
    total = len(mine)
    docs_needed = [{"id": d, "nama": DOCS[d], "ada": d in have} for d in LEVEL_DOCS[level]]
    return {"level": level, "level_name": LEVEL_NAME[level], "verdict": tahap[level],
            "skor": lulus, "jumlah": total, "peratus": round(lulus / total * 100),
            "penarafan": {"tahap": rated, "nama": LEVEL_NAME.get(rated, "Belum layak mana-mana tahap"),
                          "semua": {LEVEL_NAME[k]: v for k, v in tahap.items()}},
            "kriteria": mine, "dokumen": docs_needed,
            "angka": {"bulan_beroperasi": months, "hasil_perniagaan_pct": hasil_pct, "salur_pct": salur_pct,
                      "jumlah_hasil": jh, "hasil_perniagaan": hp},
            "organisasi": ai.get("organisasi") or {},
            "kursus": COURSE if level in ("tunas", "seb") else "",
            "sumber_ai": "bedrock" if ai_ok else "kod tetap sahaja",
            "nota": "Tempoh dan peratus dikira oleh kod. Bukti dibaca oleh AI daripada dokumen yang data sensitifnya sudah ditutup."}


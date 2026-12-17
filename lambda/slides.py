import io
from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor

NAVY = RGBColor(0x1F, 0x4E, 0x79)
GREEN = RGBColor(0x2E, 0x7D, 0x32)
RED = RGBColor(0xC6, 0x28, 0x28)
AMBER = RGBColor(0xEF, 0x6C, 0x00)
COL = {"lulus": GREEN, "gagal": RED, "tidak pasti": AMBER}


def _title(s, text, sub=None):
    tf = s.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.9)).text_frame
    tf.text = text
    r = tf.paragraphs[0].runs[0]
    r.font.size, r.font.bold, r.font.color.rgb = Pt(28), True, NAVY
    if sub:
        p = tf.add_paragraph()
        p.text = sub
        p.runs[0].font.size = Pt(14)


def _table(s, rows, top, widths, color_col=None):
    t = s.shapes.add_table(len(rows), len(rows[0]), Inches(0.5), Inches(top),
                           Inches(sum(widths)), Inches(0.4 * len(rows))).table
    for j, w in enumerate(widths):
        t.columns[j].width = Inches(w)
    for i, row in enumerate(rows):
        for j, v in enumerate(row):
            c = t.cell(i, j)
            c.text = str(v)
            run = c.text_frame.paragraphs[0].runs[0]
            run.font.size = Pt(11)
            if i and color_col == j and v in COL:
                run.font.bold, run.font.color.rgb = True, COL[v]


def build(app, review, tarikh):
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    blank = p.slide_layouts[6]
    pen = review.get("penarafan", {})

    s = p.slides.add_slide(blank)
    _title(s, "Kertas Pertimbangan Penarafan Perusahaan Sosial", f"Untuk Jawatankuasa. Tarikh: {tarikh}. Data contoh.")
    _table(s, [["Perkara", "Butiran"], ["No. permohonan", app["id"]], ["Organisasi", app["pemohon"]],
               ["Jenis", app.get("jenis", "")], ["Negeri", app.get("negeri", "")],
               ["Komuniti sasar", app.get("komuniti", "")], ["Tahap dipohon", review["level_name"]],
               ["Tarikh hantar", app.get("submitted_at", "")[:10]]], 1.6, [4, 8])

    s = p.slides.add_slide(blank)
    _title(s, "Keputusan Semakan", f"Skor {review['skor']} / {review['jumlah']} kriteria lulus ({review['peratus']}%)")
    rows = [["Tahap", "Keputusan"]] + [[k, v] for k, v in pen.get("semua", {}).items()]
    _table(s, rows, 1.6, [5, 4])
    tf = s.shapes.add_textbox(Inches(0.5), Inches(3.6), Inches(12.3), Inches(2.5)).text_frame
    tf.word_wrap = True
    tf.text = f"Cadangan penarafan: {pen.get('nama', '-')}"
    tf.paragraphs[0].runs[0].font.size, tf.paragraphs[0].runs[0].font.bold = Pt(20), True
    a = review.get("angka", {})
    for line in [f"Tempoh beroperasi: {a.get('bulan_beroperasi') if a.get('bulan_beroperasi') is not None else '-'} bulan",
                 f"Hasil daripada perniagaan: {a.get('hasil_perniagaan_pct') if a.get('hasil_perniagaan_pct') is not None else '-'}%",
                 f"Keuntungan disalur: {a.get('salur_pct') if a.get('salur_pct') is not None else '-'}%"]:
        para = tf.add_paragraph()
        para.text = line
        para.runs[0].font.size = Pt(16)

    s = p.slides.add_slide(blank)
    _title(s, "Semakan Ikut Kriteria SEMy")
    _table(s, [["Kriteria", "Status", "Bukti"]] +
           [[r["kriteria"], r["status"], r["bukti"][:140]] for r in review["kriteria"]], 1.3, [4.6, 1.4, 6.3], color_col=1)

    gagal = [r for r in review["kriteria"] if r["status"] != "lulus"]
    s = p.slides.add_slide(blank)
    _title(s, "Perkara Perlu Tindakan" if gagal else "Syor")
    if gagal:
        _table(s, [["Kriteria", "Tindakan"]] + [[r["kriteria"], r["nasihat"]] for r in gagal], 1.3, [5, 7.3])
    else:
        tf = s.shapes.add_textbox(Inches(0.5), Inches(1.5), Inches(12), Inches(1)).text_frame
        tf.text = f"Semua kriteria lulus. Disyorkan untuk diluluskan sebagai {review['level_name']}."
        tf.paragraphs[0].runs[0].font.size = Pt(20)
    if review.get("disemak_oleh"):
        tf = s.shapes.add_textbox(Inches(0.5), Inches(6.6), Inches(12), Inches(0.5)).text_frame
        tf.text = f"Disemak oleh: {review['disemak_oleh']} pada {review.get('disemak_pada', '')[:16]}"
        tf.paragraphs[0].runs[0].font.size = Pt(11)
    buf = io.BytesIO()
    p.save(buf)
    return buf.getvalue()

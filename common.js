// Tetapan bersama: API, login Cognito, muat naik ke S3
const API = "https://0tdla0isw3.execute-api.ap-southeast-5.amazonaws.com";
const COGNITO = "https://cognito-idp.ap-southeast-5.amazonaws.com/";
const CLIENT_ID = "3cdm94agoe7s6bbhm2a5gdi7us";
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

const DOCS = {
  sijil: "Sijil pendaftaran (SSM / ROS / SKM)",
  tujuan: "Dokumen tujuan penubuhan (perlembagaan / M&A)",
  akaun: "Akaun pengurusan atau akaun beraudit",
  profil: "Profil organisasi (misi, kumpulan sasar, aktiviti)",
  impak: "Laporan pengukuran impak",
  seb: "Sijil penarafan SE.B",
};
const LEVEL_DOCS = { tunas: ["sijil","tujuan","profil"], seb: ["sijil","tujuan","akaun","profil"],
                     seac: ["sijil","tujuan","akaun","profil","impak","seb"] };
const LEVEL_NAME = { tunas: "Tunas Perusahaan Sosial", seb: "SE.B (Asas)", seac: "SE.Ac (Diakreditasi)" };

async function api(path, body, auth) {
  const h = { "content-type": "application/json" };
  if (auth) { const t = token(); if (t) h.Authorization = t; }
  const r = await fetch(API + path, { method: "POST", headers: h, body: JSON.stringify(body || {}) });
  let d = {}; try { d = await r.json(); } catch (e) {}
  if (r.status === 401) { logout(); throw new Error("Sesi tamat. Sila log masuk semula."); }
  if (!r.ok) throw new Error(d.error || d.message || ("Ralat " + r.status));
  return d;
}

async function cognito(target, body) {
  const r = await fetch(COGNITO, { method: "POST", body: JSON.stringify(body),
    headers: { "content-type": "application/x-amz-json-1.1", "x-amz-target": "AWSCognitoIdentityProviderService." + target } });
  const d = await r.json();
  if (!r.ok) {
    const m = { NotAuthorizedException: "E-mel atau kata laluan salah.", UsernameExistsException: "E-mel ini sudah didaftarkan.",
                InvalidPasswordException: "Kata laluan perlu sekurang-kurangnya 8 aksara, dengan huruf kecil dan nombor.",
                UserNotFoundException: "E-mel atau kata laluan salah." };
    throw new Error(m[d.__type] || d.message || "Log masuk gagal.");
  }
  return d;
}

function claims() {
  const t = token(); if (!t) return null;
  try { const p = JSON.parse(atob(t.split(".")[1].replace(/-/g, "+").replace(/_/g, "/")));
        if (p.exp * 1000 < Date.now()) { logout(); return null; } return p; } catch (e) { return null; }
}
function token() { return sessionStorage.getItem("idt"); }
async function login(email, pw) {
  const d = await cognito("InitiateAuth", { AuthFlow: "USER_PASSWORD_AUTH", ClientId: CLIENT_ID,
                                           AuthParameters: { USERNAME: email, PASSWORD: pw } });
  sessionStorage.setItem("idt", d.AuthenticationResult.IdToken);
  return claims();
}
async function register(email, pw) {
  await cognito("SignUp", { ClientId: CLIENT_ID, Username: email, Password: pw,
                            UserAttributes: [{ Name: "email", Value: email }] });
  return login(email, pw);
}
function logout() { sessionStorage.removeItem("idt"); }
function isAdmin() { const c = claims(); return !!(c && (c["cognito:groups"] || []).includes("admin")); }

async function putFile(url, file) {
  const r = await fetch(url, { method: "PUT", body: file });
  if (!r.ok) throw new Error("Muat naik gagal: " + file.name);
}
const badge = s => `<span class="badge ${s=="lulus"||s=="layak"?"ok":s=="gagal"||s=="tidak layak"?"no":"wa"}">${esc(s)}</span>`;

// Paparan keputusan semakan (dipakai oleh pemohon dan pegawai)
function renderResult(r) {
  const pen = r.penarafan || {};
  const cls = r.verdict == "layak" ? "pass" : r.verdict == "tidak layak" ? "fail" : "warn";
  return `<div class="res ${cls}">
   <div class="two">
    <div><div class="lbl">Self-check: ${esc(r.level_name)}</div><h3>${r.verdict=="layak"?"Layak memohon":r.verdict=="tidak layak"?"Belum layak":"Perlu semakan pegawai"}</h3>
     <div>Skor <b>${r.skor} / ${r.jumlah}</b> kriteria lulus (${r.peratus}%)</div></div>
    <div><div class="lbl">Penarafan self-check</div><h3>${esc(pen.nama || "-")}</h3>
     <div>${Object.entries(pen.semua||{}).map(([k,v])=>`${esc(k)}: ${badge(v)}`).join("<br>")}</div></div>
   </div>
   <table class="t"><thead><tr><th>Kriteria SEMy</th><th>Status</th><th>Bukti dari dokumen</th></tr></thead><tbody>
   ${r.kriteria.map(k=>`<tr><td>${esc(k.kriteria)}</td><td>${badge(k.status)}</td><td>${esc(k.bukti)}${k.nasihat?`<div class="adv">Tindakan: ${esc(k.nasihat)}</div>`:""}</td></tr>`).join("")}
   </tbody></table>
   ${r.kursus?`<p class="small">${esc(r.kursus)}</p>`:""}
   <p class="small">${esc(r.nota)} Sumber: ${esc(r.sumber_ai)}.</p></div>`;
}

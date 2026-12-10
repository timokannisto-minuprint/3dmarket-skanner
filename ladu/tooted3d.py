# -*- coding: utf-8 -*-
"""3D-prinditud tooted (draakonid, täringutornid jne): haldus ladu.3dmarket.ee veebis + lugemine e-poele.

Tabel toode3d: üks rida = üks toode. variandid/pildid/sildid on JSON.
  laos   = laoseis (NULL = ei jälgita, alati saadaval)
  myygil = 1 -> saab osta (Voogi "laos" lipp); 0 -> näidatakse, aga osta ei saa
  peidus = 1 -> poes üldse ei näidata
Variandid: [{"nimi": "Punane / AA", "hind": 5.08, "laos": null|int}]
Pildid: failinimed kaustas <andmed>/pildid3d/ (avalikud, /pildid3d/<nimi>) või veel allalaadimata http-aadressid.
Poe tootekood (sku): imporditud "voog-<voogi id>", uued "3d-<id>"; variant: sku + "-" + järjekorranumber (0-st).
"""
import io, json, os, re, secrets, threading, time, unicodedata

from flask import Blueprint, abort, request, send_from_directory

bp = Blueprint("tooted3d", __name__)
S = {}   # db, ok, andmed, ladu_url

KATEGOORIAD = ["Draakonid ja flexi", "Täringutornid", "Lauamängud", "Kodu ja kontor", "Dekoor ja kingitused", "Mänguasjad"]   # algväärtus


def kategooriad():
    """Kategooriad järjekorras (Timo saab /tooted lehel lisada, ümber nimetada, kustutada): <andmed>/kategooriad3d.json."""
    try:
        with open(os.path.join(S["andmed"], "kategooriad3d.json"), encoding="utf-8") as fh:
            k = json.load(fh)
        if isinstance(k, list):
            return [str(x) for x in k]
    except (OSError, ValueError):
        pass
    return list(KATEGOORIAD)


def _salvesta_kategooriad(k):
    p = os.path.join(S["andmed"], "kategooriad3d.json")
    with open(p + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(k, fh, ensure_ascii=False)
    os.replace(p + ".tmp", p)
PILDI_LAIENDID = (".jpg", ".jpeg", ".png", ".webp", ".gif")
MAX_PILT = 15 * 1024 * 1024
ALLA = {"lukk": threading.Lock(), "kaib": False, "tehtud": 0, "kokku": 0, "vead": 0}


def init(app, db, ok, andmed, ladu_url):
    S.update(db=db, ok=ok, andmed=andmed, ladu_url=ladu_url)
    os.makedirs(_kaust(), exist_ok=True)
    with db() as c:
        schema(c)
    app.register_blueprint(bp)


def schema(c):
    c.execute("""CREATE TABLE IF NOT EXISTS toode3d (id INTEGER PRIMARY KEY AUTOINCREMENT, sku TEXT UNIQUE, slug TEXT UNIQUE,
        nimi TEXT NOT NULL, kirjeldus TEXT DEFAULT '', kategooria TEXT DEFAULT '', sildid TEXT DEFAULT '[]',
        hind REAL DEFAULT 0, tavahind REAL, laos INTEGER, myygil INTEGER DEFAULT 1, peidus INTEGER DEFAULT 0,
        variandid TEXT DEFAULT '[]', pildid TEXT DEFAULT '[]', voog_id INTEGER, loodud TEXT, muudetud TEXT)""")
    c.execute("""CREATE TABLE IF NOT EXISTS toode3d_liikumine (id INTEGER PRIMARY KEY AUTOINCREMENT, guid TEXT UNIQUE,
        toode INTEGER, variant INTEGER, kogus INTEGER, tyyp TEXT, markus TEXT, aeg TEXT)""")
    try:   # toode võib olla mitmes kategoorias (Timo 05.12); kategooria = esimene (vanem kood/sorteerimine)
        c.execute("ALTER TABLE toode3d ADD COLUMN kategooriad TEXT")
    except Exception:
        pass
    try:   # esile tõstetud toode (Timo 05.12): poes eespool / avalehel
        c.execute("ALTER TABLE toode3d ADD COLUMN esile INTEGER DEFAULT 0")
    except Exception:
        pass


def _kaust():
    return os.path.join(S["andmed"], "pildid3d")


def _aeg():
    return time.strftime("%Y-%m-%d %H:%M")


def _slug(s):
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-") or "toode"


def _json(s, vaikimisi):
    try:
        v = json.loads(s or "")
        return v if isinstance(v, type(vaikimisi)) else vaikimisi
    except ValueError:
        return vaikimisi


def _rida(r):
    d = dict(r)
    d["kategooriad"] = _json(d.get("kategooriad"), []) or ([d["kategooria"]] if d.get("kategooria") else [])
    for k, v in (("variandid", []), ("pildid", []), ("sildid", [])):
        d[k] = _json(d.get(k), v)
    d["myygil"], d["peidus"], d["esile"] = bool(d["myygil"]), bool(d["peidus"]), bool(d.get("esile"))
    return d


def _pildi_url(p, taielik=False):
    return p if p.startswith("http") else f"{S['ladu_url'] if taielik else ''}/pildid3d/{p}"


def _saadaval(laos, myygil=True):
    return bool(myygil) and (laos is None or laos > 0)


def _int_voi_none(v):
    if v in (None, "", "null"):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        abort(400, f"Vigane laoseis: {v}")


def _hind(v, nimi="hind", lubatud_tyhi=False):
    if v in (None, "") and lubatud_tyhi:
        return None
    try:
        h = round(float(str(v).replace(",", ".")), 2)
    except (TypeError, ValueError):
        abort(400, f"Vigane {nimi}: {v}")
    if h < 0:
        abort(400, f"{nimi.capitalize()} ei saa olla negatiivne.")
    return h


# ---------------------------------------------------------------- haldus (veebis sisse loginud)
@bp.get("/api/tooted3d")
def loend():
    with S["db"]() as c:
        tooted = [_rida(r) for r in c.execute("SELECT * FROM toode3d ORDER BY peidus, kategooria, nimi COLLATE NOCASE")]
    for t in tooted:
        t["pildi_urlid"] = [_pildi_url(p) for p in t["pildid"]]
    return S["ok"](tooted=tooted, kategooriad=kategooriad(), alla=_alla_olek(), imporditav=_imporditav())


@bp.post("/api/tooted3d")
def salvesta():
    """Lisa (id puudub) või muuda toodet. Kõik väljad korraga."""
    j = request.get_json(silent=True) or {}
    nimi = (j.get("nimi") or "").strip()
    if not nimi:
        abort(400, "Tootel peab olema nimi.")
    variandid = []
    for v in j.get("variandid") or []:
        vn = (v.get("nimi") or "").strip()
        if not vn:
            continue
        variandid.append({"nimi": vn, "hind": _hind(v.get("hind"), "variandi hind"), "laos": _int_voi_none(v.get("laos"))})
    pildid = [p for p in (j.get("pildid") or []) if isinstance(p, str) and p]
    kats = j.get("kategooriad")
    if not isinstance(kats, list):
        kats = [j.get("kategooria") or ""]
    kats = list(dict.fromkeys(str(k).strip() for k in kats if str(k).strip()))
    v = dict(nimi=nimi, kirjeldus=(j.get("kirjeldus") or "").strip(), kategooria=kats[0] if kats else "",
             kategooriad=json.dumps(kats, ensure_ascii=False),
             sildid=json.dumps([s.strip() for s in (j.get("sildid") or []) if str(s).strip()], ensure_ascii=False),
             hind=_hind(j.get("hind") or 0), tavahind=_hind(j.get("tavahind"), "tavahind", True), laos=_int_voi_none(j.get("laos")),
             myygil=1 if j.get("myygil", True) else 0, peidus=1 if j.get("peidus") else 0, esile=1 if j.get("esile") else 0,
             variandid=json.dumps(variandid, ensure_ascii=False), pildid=json.dumps(pildid, ensure_ascii=False), muudetud=_aeg())
    if v["tavahind"] is not None and v["tavahind"] <= v["hind"]:
        v["tavahind"] = None   # tavahind on ainult soodushinna näitamiseks
    with S["db"]() as c:
        tid = j.get("id")
        if tid:
            if not c.execute("SELECT 1 FROM toode3d WHERE id=?", (tid,)).fetchone():
                abort(404, "Toodet ei leitud.")
            c.execute("UPDATE toode3d SET " + ", ".join(k + "=?" for k in v) + " WHERE id=?", (*v.values(), tid))
        else:
            slug, n = _slug(nimi), 2
            while c.execute("SELECT 1 FROM toode3d WHERE slug=?", (slug,)).fetchone():
                slug, n = f"{_slug(nimi)}-{n}", n + 1
            v.update(slug=slug, loodud=_aeg())
            tid = c.execute("INSERT INTO toode3d (" + ", ".join(v) + ") VALUES (" + ",".join("?" * len(v)) + ")", tuple(v.values())).lastrowid
            c.execute("UPDATE toode3d SET sku=? WHERE id=?", (f"3d-{tid}", tid))
        t = _rida(c.execute("SELECT * FROM toode3d WHERE id=?", (tid,)).fetchone())
    t["pildi_urlid"] = [_pildi_url(p) for p in t["pildid"]]
    return S["ok"](toode=t)


@bp.post("/api/tooted3d/kategooria")
def kategooria():
    """{"lisa": nimi} | {"vana": nimi, "uus": nimi} (ümbernimetus, ka toodetel) | {"kustuta": nimi, "vii": teine kategooria}
    | {"jarjekord": [nimed]}."""
    j = request.get_json(silent=True) or {}
    k = kategooriad()
    with S["db"]() as c:
        if j.get("lisa") is not None:
            n = str(j["lisa"]).strip()
            if not n:
                abort(400, "Kategooria nimi puudub.")
            if n.lower() in (x.lower() for x in k):
                abort(400, f"Kategooria „{n}“ on juba olemas.")
            k.append(n)
        elif j.get("vana") is not None:
            vana, uus = str(j["vana"]), str(j.get("uus") or "").strip()
            if not uus:
                abort(400, "Uus nimi puudub.")
            if uus.lower() != vana.lower() and uus.lower() in (x.lower() for x in k):
                abort(400, f"Kategooria „{uus}“ on juba olemas.")
            k = [uus if x == vana else x for x in k] if vana in k else k + [uus]
            _asenda_kat(c, vana, uus)
        elif j.get("kustuta") is not None:
            n, vii = str(j["kustuta"]), str(j.get("vii") or "")
            jaab = [x for x in k if x != n]
            if not jaab:
                abort(400, "Vähemalt üks kategooria peab jääma.")
            vii = vii if vii in jaab else ""
            ainult = sum(1 for r in c.execute("SELECT * FROM toode3d") if _rida(r)["kategooriad"] in ([n],))
            if ainult and not vii:
                abort(400, f"{ainult} toodet on ainult selles kategoorias. Vali, kuhu need viia.")
            _asenda_kat(c, n, vii, True)
            k = jaab
        elif isinstance(j.get("jarjekord"), list):
            uus = [x for x in j["jarjekord"] if x in k]
            k = uus + [x for x in k if x not in uus]
        _salvesta_kategooriad(k)
    return S["ok"](kategooriad=k)


def _asenda_kat(c, vana, uus, kustuta=False):
    """Kategooria 'vana' -> 'uus' kõigil toodetel (uus tühi = eemalda; kui tootel jääb muid kategooriaid, ei lisata)."""
    for r in c.execute("SELECT * FROM toode3d").fetchall():
        k = _rida(r)["kategooriad"]
        if vana not in k:
            continue
        jaab = [x for x in k if x != vana]
        if kustuta:   # kategooria kustutamine: uus ainult neile, kel muud kategooriat ei jää
            k = jaab or ([uus] if uus else [])
        else:
            k = list(dict.fromkeys(uus if x == vana else x for x in k))
        c.execute("UPDATE toode3d SET kategooria=?, kategooriad=?, muudetud=? WHERE id=?",
                  (k[0] if k else "", json.dumps(k, ensure_ascii=False), _aeg(), r["id"]))


@bp.post("/api/tooted3d/<int:tid>/kustuta")
def kustuta(tid):
    with S["db"]() as c:
        r = c.execute("SELECT pildid FROM toode3d WHERE id=?", (tid,)).fetchone()
        if not r:
            abort(404, "Toodet ei leitud.")
        c.execute("DELETE FROM toode3d WHERE id=?", (tid,))
    for p in _json(r["pildid"], []):
        _kustuta_fail(p)
    return S["ok"]()


def _kustuta_fail(p):
    if p and not p.startswith("http") and "/" not in p and ".." not in p:
        try:
            os.remove(os.path.join(_kaust(), p))
        except OSError:
            pass


def _salvesta_pilt(andmed, tid, laiend=".jpg"):
    """Pilt kausta pildid3d: Pillow olemasolul vähendatakse (pikem külg ≤1400 px) ja tehakse webp."""
    nimi = f"{tid}-{secrets.token_hex(4)}"
    try:
        from PIL import Image, ImageOps
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(andmed)))
        im.thumbnail((1400, 1400))
        if im.mode not in ("RGB", "RGBA"):
            im = im.convert("RGBA" if "A" in im.getbands() else "RGB")
        nimi += ".webp"
        im.save(os.path.join(_kaust(), nimi), "WEBP", quality=84, method=4)
    except ImportError:
        nimi += laiend if laiend in PILDI_LAIENDID else ".jpg"
        with open(os.path.join(_kaust(), nimi), "wb") as fh:
            fh.write(andmed)
    except Exception:
        abort(400, "See fail ei ole pilt (või on vigane).")
    return nimi


@bp.post("/api/tooted3d/<int:tid>/pilt")
def pilt_ules(tid):
    failid = request.files.getlist("pilt")
    if not failid:
        abort(400, "Pilt puudub.")
    with S["db"]() as c:
        r = c.execute("SELECT pildid FROM toode3d WHERE id=?", (tid,)).fetchone()
        if not r:
            abort(404, "Toodet ei leitud.")
    uued = []
    for f in failid:
        b = f.read(MAX_PILT + 1)
        if len(b) > MAX_PILT:
            abort(400, "Pilt on liiga suur (üle 15 MB).")
        uued.append(_salvesta_pilt(b, tid, os.path.splitext(f.filename or "")[1].lower()))
    with S["db"]() as c:   # loe uuesti: vahepeal võis teine üleslaadimine lõppeda
        pildid = _json(c.execute("SELECT pildid FROM toode3d WHERE id=?", (tid,)).fetchone()["pildid"], []) + uued
        c.execute("UPDATE toode3d SET pildid=?, muudetud=? WHERE id=?", (json.dumps(pildid, ensure_ascii=False), _aeg(), tid))
    return S["ok"](pildid=pildid, pildi_urlid=[_pildi_url(p) for p in pildid])


@bp.post("/api/tooted3d/<int:tid>/pilt_asenda")
def pilt_asenda(tid):
    """Töödeldud pilt (nt taust eemaldatud brauseris) vana asemele samale kohale.
    Vana fail jääb kettale alles, et vajadusel saaks selle tagasi tuua."""
    f, vana = request.files.get("pilt"), request.form.get("vana") or ""
    if not f or not vana:
        abort(400, "Pilt puudub.")
    b = f.read(MAX_PILT + 1)
    if len(b) > MAX_PILT:
        abort(400, "Pilt on liiga suur (üle 15 MB).")
    with S["db"]() as c:
        r = c.execute("SELECT pildid FROM toode3d WHERE id=?", (tid,)).fetchone()
        if not r:
            abort(404, "Toodet ei leitud.")
        if vana not in _json(r["pildid"], []):
            abort(409, "Seda pilti tootel enam pole. Laadi leht uuesti.")
    uus = _salvesta_pilt(b, tid, os.path.splitext(f.filename or "")[1].lower())
    with S["db"]() as c:
        pildid = [uus if p == vana else p for p in _json(c.execute("SELECT pildid FROM toode3d WHERE id=?", (tid,)).fetchone()["pildid"], [])]
        c.execute("UPDATE toode3d SET pildid=?, muudetud=? WHERE id=?", (json.dumps(pildid, ensure_ascii=False), _aeg(), tid))
    return S["ok"](pildid=pildid, pildi_urlid=[_pildi_url(p) for p in pildid])


@bp.post("/api/tooted3d/<int:tid>/pilt_kustuta")
def pilt_kustuta(tid):
    p = (request.get_json(silent=True) or {}).get("pilt") or ""
    with S["db"]() as c:
        r = c.execute("SELECT pildid FROM toode3d WHERE id=?", (tid,)).fetchone()
        if not r:
            abort(404, "Toodet ei leitud.")
        pildid = [x for x in _json(r["pildid"], []) if x != p]
        c.execute("UPDATE toode3d SET pildid=?, muudetud=? WHERE id=?", (json.dumps(pildid, ensure_ascii=False), _aeg(), tid))
    _kustuta_fail(p)
    return S["ok"](pildid=pildid, pildi_urlid=[_pildi_url(x) for x in pildid])


@bp.post("/api/tooted3d/<int:tid>/esile")
def esile(tid):
    """Esiletõstmine sisse/välja: {"esile": true|false}."""
    v = 1 if (request.get_json(silent=True) or {}).get("esile") else 0
    with S["db"]() as c:
        if not c.execute("UPDATE toode3d SET esile=?, muudetud=? WHERE id=?", (v, _aeg(), tid)).rowcount:
            abort(404, "Toodet ei leitud.")
    return S["ok"](esile=bool(v))


@bp.post("/api/tooted3d/<int:tid>/laoseis")
def laoseis(tid):
    """Kiire laoseisu muutus: {"muutus": +1|-1, "variant": idx?} või {"laos": N|null, "variant": idx?}."""
    j = request.get_json(silent=True) or {}
    vi = j.get("variant")
    with S["db"]() as c:
        r = c.execute("SELECT * FROM toode3d WHERE id=?", (tid,)).fetchone()
        if not r:
            abort(404, "Toodet ei leitud.")
        t = _rida(r)
        vana = t["variandid"][int(vi)]["laos"] if vi is not None else t["laos"]
        uus = _int_voi_none(j["laos"]) if "laos" in j else (max(0, (vana or 0) + int(j.get("muutus") or 0)))
        _muuda_laos(c, t, vi, uus)
        c.execute("INSERT INTO toode3d_liikumine (guid, toode, variant, kogus, tyyp, markus, aeg) VALUES (?,?,?,?,?,?,?)",
                  (secrets.token_hex(8), tid, vi, (uus or 0) - (vana or 0), "adjust", f"{vana} -> {uus}", _aeg()))
    return S["ok"](laos=uus)


def _muuda_laos(c, t, vi, uus):
    if vi is not None:
        t["variandid"][int(vi)]["laos"] = uus
        c.execute("UPDATE toode3d SET variandid=?, muudetud=? WHERE id=?", (json.dumps(t["variandid"], ensure_ascii=False), _aeg(), t["id"]))
    else:
        c.execute("UPDATE toode3d SET laos=?, muudetud=? WHERE id=?", (uus, _aeg(), t["id"]))


# ---------------------------------------------------------------- import praegusest Voogi poest (ühekordne)
def _imporditav():
    return os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "printed_voog.json"))


@bp.post("/api/tooted3d/impordi")
def impordi():
    """Voogi poe 186 toodet (data/printed_voog.json, poe koodist). Ainult kui sama voog_id-ga toodet veel pole."""
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "printed_voog.json"), encoding="utf-8") as fh:
        rows = json.load(fh)
    lisatud = 0
    with S["db"]() as c:
        olemas = {r[0] for r in c.execute("SELECT voog_id FROM toode3d WHERE voog_id IS NOT NULL")}
        for p in rows:
            if p.get("voogId") in olemas:
                continue
            slug, n = p.get("slug") or _slug(p["name"]), 2
            while c.execute("SELECT 1 FROM toode3d WHERE slug=?", (slug,)).fetchone():
                slug, n = f"{p.get('slug') or _slug(p['name'])}-{n}", n + 1
            variandid = [{"nimi": v["label"], "hind": v["price"], "laos": None if v.get("inStock", True) else 0} for v in p.get("variants") or []]
            c.execute("""INSERT INTO toode3d (sku, slug, nimi, kirjeldus, kategooria, sildid, hind, tavahind, laos, myygil, peidus,
                variandid, pildid, voog_id, loodud, muudetud) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (f"voog-{p['voogId']}", slug, p["name"], p.get("description") or "", p.get("category") or "",
                       json.dumps(p.get("tags") or [], ensure_ascii=False), p.get("price") or 0, p.get("regularPrice"),
                       p.get("stock"), 1 if p.get("inStock") else 0, 0 if (p.get("price") or 0) > 0 and p.get("images") else 1,
                       json.dumps(variandid, ensure_ascii=False), json.dumps(p.get("images") or [], ensure_ascii=False),
                       p["voogId"], _aeg(), _aeg()))
            lisatud += 1
    _alusta_alla()
    return S["ok"](lisatud=lisatud, kokku=len(rows))


def _alla_olek():
    with S["db"]() as c:
        jaanud = sum(1 for r in c.execute("SELECT pildid FROM toode3d") for p in _json(r[0], []) if p.startswith("http"))
    return {"kaib": ALLA["kaib"], "tehtud": ALLA["tehtud"], "kokku": ALLA["kokku"], "vead": ALLA["vead"], "jaanud": jaanud}


@bp.post("/api/tooted3d/pildid_alla")
def pildid_alla():
    _alusta_alla()
    return S["ok"](alla=_alla_olek())


def _alusta_alla():
    with ALLA["lukk"]:
        if ALLA["kaib"]:
            return
        ALLA.update(kaib=True, tehtud=0, kokku=0, vead=0)
    threading.Thread(target=_alla_too, daemon=True).start()


def _alla_too():
    """Voogi pildid (media.voog.com) lattu, et need jääksid alles ka siis, kui Voogi pood suletakse."""
    import requests
    try:
        with S["db"]() as c:
            tood = [(r["id"], p) for r in c.execute("SELECT id, pildid FROM toode3d") for p in _json(r["pildid"], []) if p.startswith("http")]
        ALLA["kokku"] = len(tood)
        for tid, url in tood:
            try:
                x = requests.get(url, timeout=60)
                x.raise_for_status()
                nimi = _salvesta_pilt(x.content, tid, os.path.splitext(url.split("?")[0])[1].lower())
                with S["db"]() as c:
                    r = c.execute("SELECT pildid FROM toode3d WHERE id=?", (tid,)).fetchone()
                    if r:
                        pildid = [nimi if p == url else p for p in _json(r["pildid"], [])]
                        c.execute("UPDATE toode3d SET pildid=? WHERE id=?", (json.dumps(pildid, ensure_ascii=False), tid))
            except Exception as e:
                ALLA["vead"] += 1
                print("3D pildi allalaadimine:", url, e)
            ALLA["tehtud"] += 1
    finally:
        ALLA["kaib"] = False


# ---------------------------------------------------------------- avalik: pildid; e-pood: tooted ja müük
@bp.get("/pildid3d/<nimi>")
def pilt(nimi):
    if "/" in nimi or ".." in nimi or not nimi.lower().endswith(PILDI_LAIENDID):
        abort(404)
    r = send_from_directory(_kaust(), nimi, max_age=30 * 86400)
    r.headers["Cache-Control"] = "public, max-age=2592000, immutable"
    return r


def pood_tooted():
    """E-poe kuju (sama mis poe data/printed.json + sku): ainult nähtavad tooted."""
    with S["db"]() as c:
        rows = [_rida(r) for r in c.execute("SELECT * FROM toode3d WHERE peidus=0 ORDER BY esile DESC, id")]
    out = []
    for t in rows:
        vs = [{"label": v["nimi"], "price": v["hind"], "stock": v["laos"], "inStock": _saadaval(v["laos"], t["myygil"]),
               "sku": f"{t['sku']}-{i}"} for i, v in enumerate(t["variandid"])]
        hinnad = [v["price"] for v in vs] or [t["hind"]]
        out.append({"id": f"p{t['voog_id']}" if t["voog_id"] else t["sku"], "sku": t["sku"], "voogId": t["voog_id"], "slug": t["slug"],
                    "name": t["nimi"], "category": (t["kategooriad"] or kategooriad()[-1:] or ["Muu"])[0], "categories": t["kategooriad"] or kategooriad()[-1:], "tags": t["sildid"], "price": t["hind"] or min(hinnad),
                    "regularPrice": t["tavahind"], "priceMax": max(hinnad) if max(hinnad) > min(hinnad) else None, "stock": t["laos"],
                    "inStock": _saadaval(t["laos"], t["myygil"]) if not vs else any(v["inStock"] for v in vs), "variants": vs, "featured": t["esile"],
                    "images": [_pildi_url(p, True) for p in t["pildid"]], "description": t["kirjeldus"], "updated": t["muudetud"]})
    return out


def leia_sku(c, sku):
    """'voog-123' / '3d-5' / '...-<variant>' -> (toode, variandi indeks | None) või None."""
    r = c.execute("SELECT * FROM toode3d WHERE sku=?", (sku,)).fetchone()
    if r:
        return _rida(r), None
    m = re.match(r"^(.*)-(\d+)$", sku or "")
    if m:
        r = c.execute("SELECT * FROM toode3d WHERE sku=?", (m.group(1),)).fetchone()
        if r:
            t = _rida(r)
            if int(m.group(2)) < len(t["variandid"]):
                return t, int(m.group(2))
    return None


def myyk(c, nr, sku, q):
    """Poe müük: vähendab laoseisu (kui jälgitakse). Korduv sama tellimuse+sku saatmine ei vähenda uuesti. -> True kui lisati."""
    leid = leia_sku(c, sku)
    if not leid:
        return None
    t, vi = leid
    g = f"pood-{nr}-{sku}"
    if c.execute("SELECT 1 FROM toode3d_liikumine WHERE guid=?", (g,)).fetchone():
        return False
    vana = t["variandid"][vi]["laos"] if vi is not None else t["laos"]
    if vana is not None:
        _muuda_laos(c, t, vi, max(0, vana - q))
    c.execute("INSERT INTO toode3d_liikumine (guid, toode, variant, kogus, tyyp, markus, aeg) VALUES (?,?,?,?,?,?,?)",
              (g, t["id"], vi, -q, "sale", f"E-pood tellimus {nr}", _aeg()))
    return True

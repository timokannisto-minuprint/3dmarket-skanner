/* ladu.3dmarket.ee: Ülevaade (ainult veebis). */
const _filSetView0 = filSetView;
filSetView = function(v){
  const on = v === 'yl';
  $('filV-yl').classList.toggle('on', on);
  document.querySelectorAll('.side .nav [data-v]').forEach(b=>b.classList.toggle('on', b.dataset.v === v));
  if (on) {
    S.filView = 'yl';
    document.querySelectorAll('#filViews button').forEach(b=>b.classList.toggle('on', b.dataset.v === 'yl'));
    ['laos','ord','cart','teel'].forEach(x=>$('filV-'+x).classList.remove('on'));
    document.querySelector('section.fil').classList.add('notlaos');
    loadYl(); return;
  }
  _filSetView0(v);
};
const ylNimi = sku => (S.fil.by[sku] || {}).nimi || sku;
const ylPilt = sku => { const p = (S.fil.by[sku] || {}).pilt; return p ? `<img loading="lazy" src="/api/filament/pilt?p=${encodeURIComponent(p)}" onerror="this.style.visibility='hidden'">` : '<img style="visibility:hidden">'; };
const ylKuu = m => ['jaan','veebr','märts','apr','mai','juuni','juuli','aug','sept','okt','nov','dets'][parseInt(m.slice(5,7))-1];
const ylN = n => Number(n||0).toLocaleString('et-EE');

function ylChart(kuud){
  const W = 640, H = 220, P = 26, max = Math.max(1, ...kuud.map(k => Math.max(k.sale, k.receipt)));
  const bw = (W - P) / kuud.length, b = Math.max(4, bw/2 - 5);
  let g = '';
  for (let i = 0; i <= 4; i++) { const y = 10 + (H-40) * i/4; g += `<line x1="${P}" x2="${W}" y1="${y}" y2="${y}" stroke="var(--line)"/><text x="${P-6}" y="${y+4}" text-anchor="end" font-size="10" fill="var(--muted)">${Math.round(max*(1-i/4))}</text>`; }
  kuud.forEach((k, i) => {
    const x = P + i*bw + bw/2, hs = (H-40)*k.sale/max, hr = (H-40)*k.receipt/max;
    g += `<rect x="${x-b-1}" y="${H-30-hs}" width="${b}" height="${hs}" rx="3" fill="var(--ok)"><title>${k.kuu}: välja ${k.sale}</title></rect>`;
    g += `<rect x="${x+1}" y="${H-30-hr}" width="${b}" height="${hr}" rx="3" fill="var(--blue)" opacity=".55"><title>${k.kuu}: sisse ${k.receipt}</title></rect>`;
    g += `<text x="${x}" y="${H-12}" text-anchor="middle" font-size="10.5" fill="var(--muted)">${ylKuu(k.kuu)}</text>`;
  });
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">${g}</svg>`;
}

async function loadYl(){
  const el = $('filV-yl');
  if (!el.dataset.ok) el.innerHTML = '<div class="empty">Laen…</div>';
  await guard(async()=>{
    if (!S.fil.kat) await loadFil(false, true);
    const j = await api('/api/ladu/ylevaade');
    if (!S.fo.loaded) { try { await loadFo(false, true); } catch(e){} }
    const sug = parseInt(($('filN') || {}).textContent) || 0, teel = (S.fo.tell || []).filter(o => o.staatus === 'ordered').reduce((a, o) => a + (o.kogus || 0), 0);
    const maxTop = Math.max(1, ...j.top.map(t => t.q));
    el.dataset.ok = 1;
    el.innerHTML = `
      <div class="kpis">
        <div class="kpi hi"><span class="ic">🧵</span><div class="v">${ylN(j.rulle)}</div><div class="l">rulli laos · ${ylN(j.tooteid)} toodet</div></div>
        <div class="kpi"><span class="ic">💶</span><div class="v">${fmtE(j.vaartus)} €</div><div class="l">laoväärtus ostuhinnas, km-ta</div></div>
        <div class="kpi"><span class="ic">📦</span><div class="v">${ylN(j.myyk30)}</div><div class="l">rulli välja 30 päevaga (${fmtE(j.myyk30_eur)} € ostuhinnas)</div></div>
        <div class="kpi ${sug ? 'warnk' : ''}" style="cursor:pointer" onclick="filSetView('ord')"><span class="ic">🛒</span><div class="v">${sug}</div><div class="l">toodet vaja tellida →</div></div>
        <div class="kpi" style="cursor:pointer" onclick="filSetView('teel')"><span class="ic">🚚</span><div class="v">${teel}</div><div class="l">rulli teel →</div></div>
        <div class="kpi"><span class="ic">⚡</span><div class="v">${ylN(j.tana_kandeid)}</div><div class="l">kannet täna · ${ylN(j.tana_myyk)} välja</div></div>
      </div>
      <div class="grid">
        <div class="card chart"><h3>Liikumine kuude kaupa</h3><div class="hint">Rullid, viimased 12 kuud</div>${ylChart(j.kuud)}
          <div class="legend"><span><i style="background:var(--ok)"></i>Välja (müük)</span><span><i style="background:var(--blue);opacity:.55"></i>Sisse (tarnijalt)</span></div></div>
        <div class="card"><h3>Enim müüdud</h3><div class="hint">Viimased 30 päeva</div><div class="rows">${j.top.length ? j.top.map(t => `
          <div class="r" onclick="filCard('${esc(t.sku)}')">${ylPilt(t.sku)}<span class="n">${esc(ylNimi(t.sku))}</span><span class="bar"><i style="width:${Math.round(100*t.q/maxTop)}%"></i></span><span class="q">${t.q}</span><span class="sub" style="width:58px;text-align:right">laos ${t.laos}</span></div>`).join('') : '<div class="empty2">Müüke veel pole.</div>'}</div></div>
        <div class="card"><h3>Seisev kaup</h3><div class="hint">Laos, aga 90 päeva jooksul pole müüdud. Kõige suurema väärtusega ees: kaalu allahindlust.</div><div class="rows">${j.seisev.length ? j.seisev.map(t => `
          <div class="r" onclick="filCard('${esc(t.sku)}')">${ylPilt(t.sku)}<span class="n">${esc(ylNimi(t.sku))}</span><span class="q">${t.laos} tk</span><span class="sub" style="width:76px;text-align:right">${fmtE(t.vaartus)} €</span></div>`).join('') : '<div class="empty2">Seisvat kaupa pole.</div>'}</div></div>
        <div class="card"><h3>Aruanded</h3><div class="hint">Laoseis Excelisse või raamatupidamisele (SimplBooks). Vali kuupäev, kui vajad seisu kindla päeva lõpu seisuga, näiteks 31.12 inventuuriks.</div>
          <div class="exp"><input type="date" id="ylKp"><button class="green" onclick="location.href='/api/ladu/laoseis.csv'+($('ylKp').value?'?kuupaev='+$('ylKp').value:'')">⬇ Laoseis CSV</button></div>
          ${j.negatiivsed.length ? `<div style="margin-top:16px"><h3>Kontrolli üle</h3><div class="hint">Nende toodete laoseis on miinuses, ilmselt on sisse-kanne puudu.</div><div class="chips">${j.negatiivsed.map(t => `<span class="chip" onclick="filCard('${esc(t.sku)}')">${esc(ylNimi(t.sku))}: ${t.laos}</span>`).join('')}</div></div>` : ''}
          <div class="hint" style="margin-top:16px">Andmebaasist tehakse iga päev automaatne varukoopia (alles 30 päeva).</div></div>
      </div>`;
  });
}

/* ---------- Avatud tellimus -> Smartprinti ostukorv (ladu.3dmarket.ee) */
const _renderFoCart0 = renderFoCart;
renderFoCart = function(){
  _renderFoCart0();
  const el = [...document.querySelectorAll('#filV-cart .sub')].find(x => /pane tellimus korvi/.test(x.textContent));
  if (!el) return;
  el.innerHTML = `<div class="spkorv"><button class="green" onclick="foSpKorvi(this)">🛒 Saada Smartprinti ostukorvi</button>
    <span>Ladu paneb read portaali ja salvestab korvi. Portaalis: Saved carts → Add to cart → Order. Siis vajuta siin „Kinnita tellimus“, et kaup läheks teele.</span></div>`;
};
async function foSpKorvi(b, ikka, guid, tyhjenda){
  const o = guid ? (S.fo.tell || []).find(x => x.guid === guid) : null, read = o ? (o.read || {}) : foDraft();
  const n = Object.keys(read).length, alg = Date.now();
  b.disabled = true; const t0 = b.textContent;
  const tick = () => { b.textContent = `Saadan ${n} rida portaali… ${Math.round((Date.now() - alg) / 1000)} s (kulub ~${Math.max(5, Math.round(n * 0.7))} s)`; };
  tick(); const iv = setInterval(tick, 1000);
  try {
    const j = await api('/api/filament/sp_korvi', {json:{ikka: !!ikka, tyhjenda: !!tyhjenda, guid: guid || ''}});
    if (j.korv_tais) {
      $('mbox').innerHTML = `<h2>Ladu portaali-korvis on juba ${j.korv_tais} rida</h2>
        <p>Need on eelmisest saatmisest (salvestatud korvina alles). Soovitan korvi tühjendada ja selle tellimuse uuesti saata.</p>
        <p style="display:flex;gap:8px;flex-wrap:wrap"><button class="green" onclick="closeModal();foSpKorvi(this,false,'${esc(guid || '')}',true)">🗑 Tühjenda ja saada</button>
        <button onclick="closeModal();foSpKorvi(this,true,'${esc(guid || '')}')">Lisa juurde</button></p>`;
      $('modal').classList.add('open'); clearInterval(iv); b.disabled = false; b.textContent = t0; return;
    }
    const lisa = [];
    if (j.korv_enne) lisa.push(`Korvis oli juba enne ${j.korv_enne} rida, lisasin need juurde.`);
    if (j.puudu.length) lisa.push(`Portaali koodi pole, lisa käsitsi: ${j.puudu.map(ylNimi).join(', ')}`);
    if (j.vead.length) lisa.push(`Vead: ${j.vead.join('; ')}`);
    const sek = Math.round((Date.now() - alg) / 1000);
    $('mbox').innerHTML = `<h2>✅ Valmis: ${j.lisatud} rida (${j.rulle} tk) on portaalis</h2>
      ${j.salvestatud ? `<p>Salvestasin korvi nimega <b>${esc(j.salvestatud)}</b> (aega kulus ${sek} s).</p>
      <ol><li>Ava portaalis <b>Saved carts</b> (nupp all).</li><li>Vajuta korvi „${esc(j.salvestatud)}“ real <b>Add to cart</b> ja kinnita OK.</li><li>Vaata korv üle ja vajuta <b>Order</b>.</li></ol>`
        : `<p class="hint">Korvi salvestamine ebaõnnestus, vaata vigu allpool.</p>`}
      ${lisa.map(x => `<p class="hint">${esc(x)}</p>`).join('')}
      <p><a class="green btnlink" href="${esc(j.link)}" target="_blank" rel="noopener">Ava Smartprinti Saved carts →</a></p>
      <p class="hint">${guid ? 'Tellimus on laos juba teel.' : 'Kui oled portaalis tellimuse esitanud, vajuta siin „Kinnita tellimus“.'}</p>`;
    $('modal').classList.add('open');
  } catch(e){ toast(e.message, true); }
  clearInterval(iv); b.disabled = false; b.textContent = t0;
}

/* ---------- Tellimine: sorteerimine (soodustus, hind, laoseis) */
const FO_SORT = {disc:['Soodustus', -1], price:['Hind', 1], stock:['Laoseis', 1]};
function foDisc(sku){ const h = (S.fo.hinnad||{})[sku] || {}; if (!h.p) return -1e9; return h.u ? (1 - h.p / h.u) * 100 : (h.d || 0); }
function foSortVal(r, k){ const p = r[0], o = foO(p.sku);
  return k==='disc' ? foDisc(p.sku) : k==='price' ? (o.p || 1e9) : foOn(p.sku); }
function foSortFn(a, b){ const {k, dir} = S.fo.sort; return dir * (foSortVal(a, k) - foSortVal(b, k)) || a[0].nimi.localeCompare(b[0].nimi); }
function foFlat(t, items, getP, rowFn){ return items.map(rowFn).join(''); }
function foSortBar(){ const s = S.fo.sort;
  return `<div class="fosort">Sorteeri: <button class="${s ? '' : 'on'}" onclick="foSetSort(null)">Grupeeritud</button>${Object.entries(FO_SORT).map(([k, [nm]])=>
    `<button class="${s && s.k===k ? 'on' : ''}" onclick="foSetSort('${k}')">${nm}${s && s.k===k ? (s.dir * FO_SORT[k][1] > 0 ? (k==='disc' ? ' ↓' : ' ↑') : (k==='disc' ? ' ↑' : ' ↓')) : ''}</button>`).join('')}
    <span class="sub">${s ? (s.k==='disc' ? 'soodustus võrreldes tavalise ostuhinnaga' : s.k==='price' ? 'ostuhind km-ta' : 'meie laoseis') : ''}</span></div>`; }
function foSetSort(k){ const s = S.fo.sort;
  S.fo.sort = !k ? null : (s && s.k===k ? {k, dir: -s.dir} : {k, dir: FO_SORT[k][1]});
  renderFoOrd(); }

/* ---------- hinnad otse portaalist */
async function foHinnad(b){
  if (b) { b.disabled = true; b.textContent = 'Tõmban portaalist… (~20 s)'; }
  try { const j = await api('/api/filament/tarnija_hinnad', {json:{}});
    await loadFo(false, true); toast(`Hinnad uuendatud: ${j.n} toodet, kontrollitud ${foT(j.kontrollitud)}`);
  } catch(e){ toast(e.message, true); if (b) { b.disabled = false; b.textContent = 'Tõmba hinnad kohe'; } }
}
const _renderFoOrd0 = renderFoOrd;
renderFoOrd = function(){ _renderFoOrd0();
  const dl = foDraft(); setTimeout(filKorvMargid, 0);
  document.querySelectorAll('#foList tr[data-id]:not(.vrow)').forEach(tr=>{
    const q = dl[tr.dataset.id] || 0, ls = tr.children[2];   // Timo 03.12: laoseisu juures näha, mitu on juba avatud tellimuses
    if (ls && q) ls.insertAdjacentHTML('beforeend', `<div class="fokorv" title="Juba avatud tellimuses (veel tellimata)">🛒 +${q} tellimuses</div>`);
    if (!S.fo.sort) return;
    const d = foDisc(tr.dataset.id), td = tr.children[6];
    if (td && d >= 1) td.insertAdjacentHTML('beforeend', `<div class="fodisc">−${Math.round(d)}%</div>`); });
};

/* ---------- HS-PLA ei lähe tellimissoovitustesse (Timo 03.12) */
function foHS(p){ return !!p && /\bHS-PLA\b|\bPLA\+? (matte )?high[- ]speed/i.test((p.nimi || '') + ' ' + (p.sari || '')); }
/* Laoseisu vaates: mitu tk on juba avatud (veel tellimata) tellimuses */
function filKorvMargid(){
  if (!S.fo || !S.fo.loaded) return; const dl = foDraft();
  document.querySelectorAll('#filBody tr[data-sku]').forEach(tr=>{ const q = dl[tr.dataset.sku] || 0, td = tr.children[4];
    const old = td && td.querySelector('.fokorv'); if (old && old.dataset.q == q) return; if (old) old.remove();
    if (td && q) td.insertAdjacentHTML('beforeend', `<div class="fokorv" data-q="${q}" title="Juba avatud tellimuses (veel tellimata)">🛒 +${q}</div>`); });
}
try { new MutationObserver(filKorvMargid).observe($('filBody'), {childList: true}); } catch(e){}

// Ansicht Scannen: Gerät und Start, Einstellungen, der gezeigte Stapel mit seinen Seiten und Werkzeugen.
import { api, adressen } from '../schnittstelle.js';
import { lage, gezeigterStapel, scanLaeuft, setzen, stapelEinsetzen } from '../lage.js';
import { groesse, h, seitenZahl, zeitpunkt } from '../format.js';
import { melden, versuchen } from '../meldungen.js';
import { loeschenMitVorschau, menueSchliessen, menueUmschalten, ortFenster } from '../dialoge.js';
import { appsLaden } from '../laden.js';
import { NUR_HIER, istApp, ortZu, ortSymbol, zielSicht } from '../ziele.js';
import { seitenblickAuffrischen, seitenblickOeffnen } from '../seitenblick.js';
import { amMac, stapelImFinder } from '../mac.js';

const $ = (s) => document.querySelector(s);
const WEG = {
  usb: ['USB', 'Über das Kabel an diesem Mac'],
  wlan: ['WLAN', 'Direkt im Heimnetz'],
  hand: ['Adresse', 'Fest eingetragene Adresse'],
};
const SEITE_ART = { vorne: 'vorne', hinten: 'hinten', unbekannt: '' };

let gewaehlt = new Set();     // Nummern der gewählten Seiten (ab 1)
let ordnen = false;

// -- Zeichnen --------------------------------------------------------------------------------------------------------

function geraetSatz(z) {
  if (!z || z.lage === 'kein_geraet') return 'Sucht den Scanner. Ist er an und mit dem Heimnetz oder dem Mac verbunden?';
  if (z.lage === 'scannt') return `Scannt. Seite ${(z.fortschritt?.seiten_fertig ?? 0) + 1} kommt.`;
  if (z.lage === 'beschaeftigt') return 'Der Scanner arbeitet gerade für ein anderes Gerät.';
  if (z.lage === 'stoerung') return z.meldung || 'Störung am Scanner.';
  if (z.einzug === 'stau') return 'Papierstau. Das Blatt am Scanner entnehmen.';
  return z.einzug === 'belegt' ? 'Bereit. Papier liegt im Einzug.' : 'Bereit. Einzug ist leer.';
}

function geraetZeichnen() {
  const z = lage.zustand, g = z?.geraet;
  $('#geraet-name').textContent = g?.name || 'Scanner';
  $('#geraet-satz').textContent = geraetSatz(z);
  $('#geraet-wege').innerHTML = (g?.zugaenge ?? []).map((zu) => {
    const [name, titel] = WEG[zu.weg] ?? [zu.weg, ''];
    const aktiv = zu.weg === z.weg ? ', wird genutzt' : '';
    return `<span class="zustand ${zu.erreichbar ? 'gut' : 'aus'}" title="${h(titel + aktiv)}">${h(name)}</span>`;
  }).join('');
  const karte = $('.sc-geraet');
  karte.classList.toggle('leer', z?.einzug !== 'belegt' && z?.lage !== 'scannt');
  karte.classList.toggle('aus', !g);
}

function startZeichnen() {
  const z = lage.zustand, betrieb = lage.einstellungen?.betriebsart;
  for (const b of $('#betriebsart').querySelectorAll('button')) b.setAttribute('aria-pressed', String(b.dataset.wert === betrieb));
  const da = z && z.lage !== 'kein_geraet', leer = z?.einzug === 'leer', laeuft = scanLaeuft();
  const knopf = $('#scannen');
  knopf.disabled = !da || laeuft || z.lage !== 'bereit' || leer || z.einzug === 'stau';
  knopf.querySelector('span').textContent = laeuft ? 'Scannt' : 'Jetzt scannen';
  let hinweis;
  if (!da) hinweis = 'Startet, sobald der Scanner da ist.';
  else if (laeuft) hinweis = `${seitenZahl(z.fortschritt?.seiten_fertig ?? 0)} fertig, ${lage.einstellungen?.scan.seiten === 'beidseitig' ? 'beidseitig' : 'einseitig'}`;
  else if (betrieb === 'automatisch') hinweis = leer ? 'Wartet auf Papier und startet dann von selbst.' : 'Startet von selbst, sobald Papier im Einzug liegt.';
  else hinweis = leer ? 'Papier einlegen, dann Jetzt scannen.' : 'Papier liegt bereit. Start mit Jetzt scannen.';
  $('#start-hinweis span').textContent = hinweis;
}

function segmentSetzen(feld, wert, erlaubt = () => true) {
  for (const b of document.querySelectorAll(`.sc-einstellungen [data-feld="${feld}"] button`)) {
    b.setAttribute('aria-pressed', String(b.dataset.wert === String(wert)));
    b.disabled = !erlaubt(b.dataset.wert);
    b.title = b.disabled ? 'Kann dieser Scanner nicht' : '';
  }
}

function einstellungenZeichnen() {
  const scan = lage.einstellungen?.scan, f = lage.faehigkeiten;
  if (!scan) return;
  const dpiWerte = f?.dpi?.length ? f.dpi : [scan.dpi];
  const dpiFeld = $('#dpi-wahl');
  if (dpiFeld.dataset.werte !== dpiWerte.join()) {
    dpiFeld.dataset.werte = dpiWerte.join();
    dpiFeld.innerHTML = dpiWerte.map((d) => `<button type="button" data-wert="${d}">${d}</button>`).join('');
    dpiFeld.classList.toggle('viele', dpiWerte.length > 4);
  }
  segmentSetzen('seiten', scan.seiten, (w) => w === 'einseitig' || !f || f.beidseitig);
  segmentSetzen('farbe', scan.farbe, (w) => w === 'auto' || !f || f.farben.includes(w));
  segmentSetzen('dpi', scan.dpi);
  segmentSetzen('format', scan.format);
  const kann = { leere_weglassen: f?.leere_seiten, zuschneiden: f?.zuschnitt, doppeleinzug: f?.doppeleinzug };
  for (const feld of Object.keys(kann)) {
    const box = document.querySelector(`.sc-einstellungen input[data-feld="${feld}"]`);
    box.checked = scan[feld];
    box.disabled = f ? !kann[feld] : false;
    box.closest('label').title = box.disabled ? 'Kann dieser Scanner nicht' : '';
  }
  $('#standard').disabled = !lage.vorgabe || JSON.stringify(lage.vorgabe) === JSON.stringify(scan);
}

function zielZeichnen(stapel) {
  const ziel = stapel?.ziel ?? lage.einstellungen?.ziel ?? NUR_HIER;
  const { symbol, name } = zielSicht(ziel);
  const knopf = $('#ziel-knopf');
  knopf.querySelector('i').className = symbol;
  knopf.querySelector('span').textContent = name;
  const standard = lage.einstellungen?.ziel;
  const eintrag = (wert, sym, titel, klein, gesperrt = false) =>
    `<button type="button" role="menuitemradio" data-ziel="${h(wert)}" aria-checked="${wert === ziel}" ${gesperrt ? 'disabled' : ''}>
      <i class="${sym}"></i><span>${h(titel)}<small>${h(klein + (wert === standard ? ' · Standard' : ''))}</small></span>${wert === ziel ? '<i class="fa-solid fa-check"></i>' : ''}</button>`;
  const orte = lage.orte.map((o) => eintrag(o.kennung, ortSymbol(o), o.name, o.stand?.erreichbar === false ? 'nicht erreichbar' : o.adresse, o.stand?.erreichbar === false));
  const apps = lage.apps.filter((a) => !a.eigene).map((a) => eintrag(`app:${a.name}`, 'fa-solid fa-cube', a.name, 'holt den Stapel ab'));
  $('#ziel-menue').innerHTML = `<div class="sc-menue-gruppe">Speicherort</div>
    ${eintrag(NUR_HIER, 'fa-solid fa-box-archive', 'Nur hier', 'in der Ablage der Scanstation')}${orte.join('')}
    ${apps.length ? `<div class="sc-menue-gruppe">An eine App</div>${apps.join('')}` : ''}
    <div class="sc-menue-trenner"></div>
    <button type="button" data-aktion="ort-neu"><i class="fa-solid fa-folder-plus"></i><span>Ort hinzufügen …</span></button>`;
}

function fortschrittZeichnen() {
  const f = lage.zustand?.fortschritt, laeuft = scanLaeuft();
  $('#fortschritt').hidden = !laeuft;
  if (!laeuft) return;
  $('#fortschritt-text').textContent = `Seite ${(f?.seiten_fertig ?? 0) + 1} kommt`;
}

function blattHtml(stapel, seite, n) {
  const stand = `${seite.datei}-${seite.bytes}-${seite.breite}x${seite.hoehe}`;
  return `<div class="sc-blatt" data-nummer="${n}" aria-selected="${gewaehlt.has(n)}" draggable="${ordnen}" title="Klick wählt, Doppelklick zeigt die Seite groß">
    <button class="sc-blatt-lupe" type="button" data-lupe title="Seite groß ansehen"><i class="fa-solid fa-magnifying-glass-plus"></i></button>
    <div class="papier echt"><img src="${adressen.vorschau(stapel.kennung, n, stand)}" alt="Seite ${n}" loading="lazy" draggable="false"></div>
    <div class="sc-blatt-fuss"><b class="zahl">${n}</b><span class="seite-art">${SEITE_ART[seite.seite] ?? ''}</span><span class="zahl">${groesse(seite.bytes)}</span></div></div>`;
}

function seitenZeichnen(stapel) {
  const feld = $('#seiten');
  feld.classList.toggle('ordnen', ordnen);
  const laeuft = scanLaeuft() && stapel && lage.zustand?.fortschritt?.stapel === stapel.kennung;
  if (!stapel || (!stapel.seiten.length && !laeuft)) {
    feld.innerHTML = `<div class="sc-leer"><i class="fa-regular fa-file-lines"></i>
      <b>Noch keine Seiten</b><span>${lage.einstellungen?.betriebsart === 'automatisch'
        ? 'Papier in den Einzug legen. Der Scan startet von selbst.' : 'Papier in den Einzug legen und Jetzt scannen tippen.'}</span></div>`;
    return;
  }
  feld.innerHTML = stapel.seiten.map((s, i) => blattHtml(stapel, s, i + 1)).join('')
    + (laeuft ? `<div class="sc-blatt"><div class="papier laeuft"></div><div class="sc-blatt-fuss"><b class="zahl">${stapel.seiten.length + 1}</b><span class="seite-art">kommt</span><span></span></div></div>` : '');
}

function werkzeugeZeichnen(stapel) {
  const seiten = stapel?.seiten.length ?? 0, laeuft = scanLaeuft();
  $('#stapel-zahl').textContent = stapel ? `${zeitpunkt(stapel.beginn)} · ${seitenZahl(seiten)} · ${groesse(stapel.bytes)}` : '';
  $('#drehen').disabled = laeuft || !gewaehlt.size;
  $('#seiten-loeschen').disabled = laeuft || !gewaehlt.size;
  const ordnenKnopf = $('#ordnen');
  ordnenKnopf.disabled = laeuft || seiten < 2;
  ordnenKnopf.setAttribute('aria-pressed', String(ordnen));
  const laden = $('#herunterladen');
  if (seiten && !laeuft) {
    laden.href = adressen.pdf(stapel.kennung);
    laden.setAttribute('download', `Stapel ${zeitpunkt(stapel.beginn).replace(/[.:]/g, '-')}.pdf`);
    laden.removeAttribute('aria-disabled');
  } else {
    laden.removeAttribute('href');
    laden.setAttribute('aria-disabled', 'true');
  }
  $('#stapel-finder').hidden = !amMac || !seiten;
  const ziel = stapel?.ziel;
  const weiter = $('#weitergeben');
  weiter.disabled = laeuft || !seiten || !ziel || ziel === NUR_HIER;
  weiter.title = ziel === NUR_HIER ? 'Erst oben ein Ziel wählen' : '';
}

export function zeichnen() {
  const stapel = gezeigterStapel();
  seitenblickAuffrischen(stapel);
  if (stapel?.kennung !== zeichnen.letzter) {
    gewaehlt = new Set();
    ordnen = false;
    zeichnen.letzter = stapel?.kennung;
  }
  gewaehlt = new Set([...gewaehlt].filter((n) => n <= (stapel?.seiten.length ?? 0)));
  geraetZeichnen();
  startZeichnen();
  einstellungenZeichnen();
  zielZeichnen(stapel);
  fortschrittZeichnen();
  werkzeugeZeichnen(stapel);
  seitenZeichnen(stapel);
}

// -- Bedienen --------------------------------------------------------------------------------------------------------

async function scanAendern(teil) {
  const scan = { ...lage.einstellungen.scan, ...teil };
  const e = await versuchen(() => api.aendern({ scan }));
  if (e) setzen({ einstellungen: e });
}

async function zielWaehlen(ziel) {
  const stapel = gezeigterStapel();
  if (stapel) {
    const neu = await versuchen(() => api.zielSetzen(stapel.kennung, ziel));
    if (neu) stapelEinsetzen(neu);
  } else {
    const e = await versuchen(() => api.aendern({ ziel }));
    if (e) setzen({ einstellungen: e });
  }
}

async function weitergeben() {
  const stapel = gezeigterStapel();
  const { name } = zielSicht(stapel.ziel);
  if (istApp(stapel.ziel)) {
    const neu = await versuchen(() => api.abschliessen(stapel.kennung), `Liegt bereit, ${name} kann ihn abholen`);
    if (neu) stapelEinsetzen(neu);
  } else if (ortZu(stapel.ziel)) {
    await versuchen(() => api.ablegen(stapel.kennung, stapel.ziel), `Liegt jetzt in ${name}`);
  }
}

function ziehenEinrichten(feld) {
  let von = null;
  feld.addEventListener('dragstart', (e) => {
    const blatt = e.target.closest('.sc-blatt[data-nummer]');
    if (!ordnen || !blatt) return;
    von = Number(blatt.dataset.nummer);
    blatt.classList.add('zieht');
    e.dataTransfer.effectAllowed = 'move';
  });
  feld.addEventListener('dragover', (e) => {
    if (von === null) return;
    e.preventDefault();
    feld.querySelectorAll('.ueber').forEach((b) => b.classList.remove('ueber'));
    e.target.closest('.sc-blatt[data-nummer]')?.classList.add('ueber');
  });
  feld.addEventListener('dragend', () => {
    von = null;
    feld.querySelectorAll('.zieht, .ueber').forEach((b) => b.classList.remove('zieht', 'ueber'));
  });
  feld.addEventListener('drop', async (e) => {
    e.preventDefault();
    const nach = Number(e.target.closest('.sc-blatt[data-nummer]')?.dataset.nummer);
    const stapel = gezeigterStapel();
    if (von === null || !nach || nach === von || !stapel) return;
    const folge = stapel.seiten.map((_, i) => i + 1);
    folge.splice(nach - 1, 0, ...folge.splice(von - 1, 1));
    const neu = await versuchen(() => api.ordnen(stapel.kennung, folge));
    if (neu) stapelEinsetzen(neu);
  });
}

export function einrichten() {
  $('#betriebsart').onclick = async (e) => {
    const b = e.target.closest('button');
    if (!b) return;
    const neu = await versuchen(() => api.aendern({ betriebsart: b.dataset.wert }));
    if (neu) setzen({ einstellungen: neu });
  };
  $('#scannen').onclick = async () => {
    setzen({ gezeigt: null });
    await versuchen(() => api.scannen());
  };
  $('#abbrechen').onclick = () => versuchen(() => api.abbrechen(), 'Scan abgebrochen');

  document.querySelector('.sc-einstellungen').addEventListener('click', (e) => {
    const b = e.target.closest('.segment button');
    if (!b || b.disabled) return;
    const feld = b.closest('[data-feld]').dataset.feld;
    scanAendern({ [feld]: feld === 'dpi' ? Number(b.dataset.wert) : b.dataset.wert });
  });
  document.querySelector('.sc-einstellungen').addEventListener('change', (e) => {
    if (e.target.matches('input[data-feld]')) scanAendern({ [e.target.dataset.feld]: e.target.checked });
  });
  $('#standard').onclick = () => scanAendern(lage.vorgabe);

  $('#ziel-knopf').onclick = () => {
    menueUmschalten($('#ziel-menue'), $('#ziel-knopf'));
    if (!$('#ziel-menue').hidden) appsLaden();      // eine eben angebundene App gleich als Ziel anbieten
  };
  $('#ziel-menue').onclick = (e) => {
    const b = e.target.closest('button');
    if (!b || b.disabled) return;
    menueSchliessen();
    if (b.dataset.aktion === 'ort-neu') ortFenster(null, (ort) => zielWaehlen(ort.kennung));
    else zielWaehlen(b.dataset.ziel);
  };
  $('#neuer-stapel').onclick = async () => {
    const neu = await versuchen(() => api.neuerStapel());
    if (neu) { stapelEinsetzen(neu); setzen({ gezeigt: null }); }
  };

  const feld = $('#seiten');
  feld.addEventListener('click', (e) => {
    const blatt = e.target.closest('.sc-blatt[data-nummer]');
    if (blatt && e.target.closest('[data-lupe]')) { seitenblickOeffnen(gezeigterStapel(), Number(blatt.dataset.nummer)); return; }
    if (!blatt || ordnen) return;
    const n = Number(blatt.dataset.nummer);
    if (gewaehlt.has(n)) gewaehlt.delete(n); else gewaehlt.add(n);
    zeichnen();
  });
  feld.addEventListener('dblclick', (e) => {
    const blatt = e.target.closest('.sc-blatt[data-nummer]');
    const stapel = gezeigterStapel();
    if (blatt && stapel && !e.target.closest('[data-lupe]')) seitenblickOeffnen(stapel, Number(blatt.dataset.nummer));
  });
  ziehenEinrichten(feld);
  $('#stapel-finder').onclick = () => { const s = gezeigterStapel(); if (s) stapelImFinder(s); };

  $('#drehen').onclick = async () => {
    const stapel = gezeigterStapel();
    let neu;
    for (const n of [...gewaehlt].sort((a, b) => a - b)) neu = await versuchen(() => api.drehen(stapel.kennung, n));
    if (neu) stapelEinsetzen(neu);
  };
  $('#ordnen').onclick = () => {
    ordnen = !ordnen;
    gewaehlt = new Set();
    if (ordnen) melden('Seiten an ihren neuen Platz ziehen. Ordnen noch einmal tippen beendet.');
    zeichnen();
  };
  $('#seiten-loeschen').onclick = async () => {
    const stapel = gezeigterStapel();
    const nummern = [...gewaehlt].sort((a, b) => a - b);
    const titel = nummern.length === 1 ? 'Seite löschen' : `${nummern.length} Seiten löschen`;
    if (await loeschenMitVorschau(titel, (ja) => api.seitenLoeschen(stapel.kennung, nummern, ja))) {
      gewaehlt = new Set();
      melden(nummern.length === 1 ? 'Seite gelöscht' : `${nummern.length} Seiten gelöscht`);
      const neu = await versuchen(() => api.stapel(stapel.kennung));
      if (neu) stapelEinsetzen(neu);
    }
  };
  $('#weitergeben').onclick = weitergeben;
}

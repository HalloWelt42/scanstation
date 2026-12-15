// Ansicht Ablage: Speicherorte mit Platz und Erreichbarkeit, darunter alle Stapel. Nichts verschwindet von selbst;
// gelöscht wird nur nach der Vorschau der Folgen.
import { api, adressen } from '../schnittstelle.js';
import { lage, setzen, stapelEinsetzen } from '../lage.js';
import { FARBE, groesse, h, seitenZahl, zeitpunkt } from '../format.js';
import { melden, versuchen } from '../meldungen.js';
import { loeschenMitVorschau, menueSchliessen, menueUmschalten, ortFenster } from '../dialoge.js';
import { istApp, ortArtName, ortSymbol, ortZu, zielSicht } from '../ziele.js';
import { amMac, imFinder, ortImFinderMoeglich, stapelImFinder } from '../mac.js';

const $ = (s) => document.querySelector(s);

function platzHtml(stand) {
  if (!stand?.erreichbar) return `<span class="zahl" title="${h(stand?.meldung ?? '')}">nicht da</span><div class="sc-balken"></div>`;
  if (stand.frei_bytes == null) return '<span class="zahl">erreichbar</span><div class="sc-balken"></div>';
  const belegt = stand.gesamt_bytes ? Math.round((1 - stand.frei_bytes / stand.gesamt_bytes) * 100) : 0;
  return `<span class="zahl">${groesse(stand.frei_bytes)} frei</span><div class="sc-balken"><span style="inline-size: ${belegt}%"></span></div>`;
}

function orteZeichnen() {
  const standard = lage.einstellungen?.ziel;
  $('#orte').innerHTML = lage.orte.length ? lage.orte.map((o) => `
    <div class="sc-ort" data-ort="${h(o.kennung)}">
      <span class="sc-ort-symbol"><i class="${ortSymbol(o)}"></i></span>
      <div class="sc-ort-titel"><b>${h(o.name)}</b><code>${h(o.adresse)}</code></div>
      <span class="sc-ort-art">${ortArtName(o)}</span>
      <div class="sc-ort-platz">${platzHtml(o.stand)}</div>
      ${o.kennung === standard ? '<span class="zustand gut">Standard</span>' : '<span></span>'}
      <div class="sc-mehr"><button class="knopf still rund" type="button" title="Mehr" data-mehr><i class="fa-solid fa-ellipsis"></i></button>
        <div class="sc-menue" role="menu" hidden>
          ${ortImFinderMoeglich(o) ? '<button type="button" data-aktion="finder"><i class="fa-solid fa-folder-open"></i><span>Im Finder zeigen</span></button>' : ''}
          <button type="button" data-aktion="aendern"><i class="fa-solid fa-pen"></i><span>Ändern</span></button>
          <button type="button" data-aktion="standard" ${o.kennung === standard ? 'disabled' : ''}><i class="fa-solid fa-star"></i><span>Als Standard</span></button>
          <div class="sc-menue-trenner"></div>
          <button type="button" class="gefahr" data-aktion="entfernen"><i class="fa-solid fa-trash-can"></i><span>Entfernen</span></button>
        </div></div>
    </div>`).join('')
    : `<div class="sc-leer"><i class="fa-solid fa-hard-drive"></i><b>Noch kein Speicherort</b>
        <span>Stapel bleiben in der Ablage der Scanstation. Ein Ordner, ein Laufwerk, ein NAS oder WebDAV nimmt sie zusätzlich auf.</span></div>`;
}

function lageVon(s) {
  if (s.offen) return ['info', 'hier, offen'];
  if (s.abgeholt.length) return ['gut', `von ${s.abgeholt.at(-1).app} geholt`];
  if (s.abgelegt.length) return ['gut', `liegt in ${ortZu(s.abgelegt.at(-1).ort)?.name ?? 'einem Ort'}`];
  if (istApp(s.ziel)) return ['info', `wartet auf ${s.ziel.slice(4)}`];
  return ['', 'hier'];
}

function stapelHtml(s) {
  const e = s.einstellungen, { symbol, name } = zielSicht(s.ziel), [art, text] = lageVon(s);
  const bild = s.anzahl
    ? `<div class="papier echt"><img src="${adressen.vorschau(s.kennung, 1, `${s.seiten[0].datei}-${s.seiten[0].bytes}`)}" alt="" loading="lazy"></div>`
    : '<div class="papier"></div>';
  return `<div class="sc-stapel" data-stapel="${h(s.kennung)}">
    <div class="sc-stapel-bild">${bild}<div class="papier"></div></div>
    <div class="sc-stapel-titel"><b>Stapel ${zeitpunkt(s.beginn)}</b><span class="zahl">${seitenZahl(s.anzahl)} · ${e.seiten} · ${e.dpi} dpi · ${FARBE[e.farbe]}</span></div>
    <div class="sc-stapel-ort"><b class="zahl">${groesse(s.bytes)}</b><span><i class="${symbol}"></i>${h(name)}</span></div>
    <div><span class="zustand ${art}">${h(text)}</span></div>
    <div class="sc-stapel-tasten"><button class="knopf" type="button" data-aktion="oeffnen"><i class="fa-solid fa-folder-open"></i><span>Öffnen</span></button>
      <div class="sc-mehr"><button class="knopf still rund" type="button" title="Mehr" data-mehr><i class="fa-solid fa-ellipsis"></i></button>
        <div class="sc-menue" role="menu" hidden>
          ${amMac ? '<button type="button" data-aktion="finder"><i class="fa-solid fa-folder-open"></i><span>Im Finder zeigen</span></button>' : ''}
          ${s.anzahl ? `<a class="sc-menue-link" href="${adressen.pdf(s.kennung)}" download><i class="fa-solid fa-download"></i><span>Als PDF laden</span></a>` : ''}
          ${s.anzahl ? lage.orte.filter((o) => o.stand?.erreichbar !== false).map((o) =>
            `<button type="button" data-aktion="ablegen" data-ort="${h(o.kennung)}"><i class="${ortSymbol(o)}"></i><span>In ${h(o.name)} ablegen</span></button>`).join('') : ''}
          <div class="sc-menue-trenner"></div>
          <button type="button" class="gefahr" data-aktion="loeschen"><i class="fa-solid fa-trash-can"></i><span>Löschen</span></button>
        </div></div></div>
  </div>`;
}

function ablageZeichnen() {
  const liste = lage.stapelListe;
  const seiten = liste.reduce((n, s) => n + s.anzahl, 0), bytes = liste.reduce((n, s) => n + s.bytes, 0);
  $('#ablage-zahl').textContent = liste.length ? `${liste.length} Stapel · ${seitenZahl(seiten)} · ${groesse(bytes)}` : '';
  $('#ablage').innerHTML = liste.length ? liste.map(stapelHtml).join('')
    : '<div class="sc-leer"><i class="fa-solid fa-layer-group"></i><b>Noch keine Stapel</b><span>Was gescannt wird, landet hier.</span></div>';
}

export function zeichnen() {
  orteZeichnen();
  ablageZeichnen();
}

async function ortHandeln(aktion, kennung) {
  const ort = lage.orte.find((o) => o.kennung === kennung);
  if (aktion === 'aendern') ortFenster(ort);
  if (aktion === 'finder') imFinder(ort.adresse);
  if (aktion === 'standard') {
    const e = await versuchen(() => api.aendern({ ziel: kennung }), `${ort.name} ist jetzt Standard`);
    if (e) setzen({ einstellungen: e });
  }
  if (aktion === 'entfernen' && await loeschenMitVorschau(`${ort.name} entfernen`, (ja) => api.ortEntfernen(kennung, ja))) {
    melden(`${ort.name} entfernt`);
  }
}

async function stapelHandeln(aktion, kennung, knopf) {
  const s = lage.stapelListe.find((x) => x.kennung === kennung);
  if (aktion === 'finder') stapelImFinder(s);
  if (aktion === 'oeffnen') {
    setzen({ gezeigt: kennung, ansicht: 'scannen' });
  }
  if (aktion === 'ablegen') {
    const ort = ortZu(knopf.dataset.ort);
    await versuchen(() => api.ablegen(kennung, ort.kennung), `Liegt jetzt in ${ort.name}`);
  }
  if (aktion === 'loeschen' && await loeschenMitVorschau(`Stapel ${zeitpunkt(s.beginn)} löschen`, (ja) => api.stapelLoeschen(kennung, ja))) {
    stapelEinsetzen(s, { geloescht: true });
    melden('Stapel gelöscht');
  }
}

export function einrichten() {
  $('#ort-neu').onclick = () => ortFenster(null);
  for (const feld of [$('#orte'), $('#ablage')]) {
    feld.addEventListener('click', (e) => {
      const mehr = e.target.closest('[data-mehr]');
      if (mehr) { menueUmschalten(mehr.nextElementSibling, mehr); return; }
      const b = e.target.closest('[data-aktion]');
      if (!b || b.disabled) return;
      menueSchliessen();
      const ort = b.closest('[data-ort]:not(button)')?.dataset.ort;
      const stapel = b.closest('[data-stapel]')?.dataset.stapel;
      if (stapel) stapelHandeln(b.dataset.aktion, stapel, b);
      else if (ort) ortHandeln(b.dataset.aktion, ort);
    });
  }
}


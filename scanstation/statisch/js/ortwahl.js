// Ort wählen im Fenster "Speicherort": erkannte Orte als Tasten, für Ordner eine eingebaute Ordnerwahl.
// Die Ordner liegen am Rechner der Scanstation, darum fragt die Wahl den Dienst und nicht den Browser.
import { api } from './schnittstelle.js';
import { h } from './format.js';
import { melden } from './meldungen.js';

const SYMBOL = { persoenlich: 'fa-folder', laufwerk: 'fa-hard-drive', netzlaufwerk: 'fa-network-wired', heimnetz: 'fa-server' };
const SUCHE = { ordner: 'Sucht Ordner und Laufwerke', smb: 'Sucht NAS im Heimnetz', webdav: 'Sucht WebDAV im Heimnetz' };
const LEER = { ordner: '', smb: 'Kein NAS im Heimnetz gefunden. Die Adresse lässt sich auch von Hand eintragen.',
  webdav: 'Kein WebDAV-Server im Heimnetz gefunden. Die Adresse lässt sich auch von Hand eintragen.' };

const $ = (s) => document.querySelector(s);
const funde = $('#ortwahl-funde');
const wahl = $('#ordnerwahl');
const liste = $('#ordner-liste');
const neuZeile = $('#ordner-neu-zeile');
const neuName = $('#ordner-neu-name');

let art = 'ordner', blick = null, vorschlaege = [], lauf = 0, gewaehlt = () => {};

function fundeZeigen() {
  if (!vorschlaege.length) {
    funde.innerHTML = LEER[art] ? `<p class="sc-funde-still">${LEER[art]}</p>` : '';
    return;
  }
  const adresse = art === 'ordner' && blick ? blick.pfad : $('#ort-formular').adresse.value;
  funde.innerHTML = vorschlaege.map((v, i) => `<button type="button" class="knopf sc-fund" data-i="${i}"
      aria-pressed="${v.adresse === adresse}" title="${h(v.hinweis)}: ${h(v.adresse)}">
      <i class="fa-solid ${v.herkunft === 'persoenlich' && i === 0 ? 'fa-house' : SYMBOL[v.herkunft]}"></i><span>${h(v.name)}</span></button>`).join('');
}

async function vorschlaegeLaden() {
  const meiner = ++lauf;
  vorschlaege = [];
  funde.innerHTML = `<p class="sc-funde-still"><i class="fa-solid fa-circle-notch fa-spin"></i>${SUCHE[art]}</p>`;
  try {
    const neu = await api.ortVorschlaege(art);
    if (meiner !== lauf) return;
    vorschlaege = neu;
  } catch (f) {
    if (meiner !== lauf) return;
    melden(f.message, { fehler: true });
  }
  fundeZeigen();
}

function blickZeigen() {
  $('#ordner-pfad').textContent = blick.anzeige;
  $('#ordner-hoch').disabled = !blick.oben;
  $('#ordner-nur-lesen').hidden = blick.schreibbar;
  liste.innerHTML = blick.ordner.length
    ? blick.ordner.map((o) => `<li><button type="button" data-pfad="${h(o.pfad)}"><i class="fa-solid fa-folder"></i>
        <span>${h(o.name)}</span><i class="fa-solid fa-chevron-right"></i></button></li>`).join('')
    : '<li class="sc-ordner-leer">Keine Unterordner</li>';
  liste.scrollTop = 0;
}

/** Öffnet einen Ordner in der Wahl und übernimmt ihn als Adresse. `name` schlägt einen Namen für den Ort vor. */
async function oeffnen(pfad, name = null) {
  try {
    blick = await api.ordner(pfad);
  } catch (f) {
    if (!blick) blick = await api.ordner(null);
    melden(f.message, { fehler: true });
  }
  blickZeigen();
  const erkannt = vorschlaege.find((v) => v.adresse === blick.pfad)?.name;
  // als Adresse die kurze Form wie oben angezeigt (~/…); der Dienst löst ~ selbst auf
  gewaehlt({ adresse: blick.anzeige, name: name ?? erkannt ?? blick.pfad.split('/').filter(Boolean).pop() ?? blick.pfad });
  fundeZeigen();
}

funde.onclick = (e) => {
  const v = vorschlaege[e.target.closest('[data-i]')?.dataset.i];
  if (!v) return;
  if (art === 'ordner') oeffnen(v.adresse, v.name);
  else { gewaehlt({ adresse: v.adresse, name: v.name, benutzer: v.benutzer }); fundeZeigen(); }
};
liste.onclick = (e) => { const b = e.target.closest('[data-pfad]'); if (b) oeffnen(b.dataset.pfad); };
$('#ordner-hoch').onclick = () => blick?.oben && oeffnen(blick.oben);

function neuSchliessen() { neuZeile.hidden = true; neuName.value = ''; }
$('#ordner-neu').onclick = () => { neuZeile.hidden = false; neuName.focus(); };
$('#ordner-neu-weg').onclick = neuSchliessen;
async function anlegen() {
  if (!neuName.value.trim()) { neuName.focus(); return; }
  try {
    blick = await api.ordnerNeu(blick.pfad, neuName.value);
    neuSchliessen();
    blickZeigen();
    gewaehlt({ adresse: blick.anzeige, name: blick.pfad.split('/').pop() });
    fundeZeigen();
  } catch (f) { melden(f.message, { fehler: true }); }
}
$('#ordner-neu-ok').onclick = anlegen;
neuName.onkeydown = (e) => {
  if (e.key === 'Enter') { e.preventDefault(); anlegen(); }
  if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); neuSchliessen(); }
};

/** Zeigt die Wahl für eine Art. `adresse` ist der bisherige Ort; `beiWahl({adresse, name, benutzer})` übernimmt. */
export function ortwahlZeigen(neueArt, adresse, beiWahl) {
  art = neueArt;
  gewaehlt = beiWahl;
  neuSchliessen();
  wahl.hidden = art !== 'ordner';
  const geladen = vorschlaegeLaden();
  if (art === 'ordner') { blick = null; geladen.then(() => oeffnen(adresse || null)); }
}

/** Von Hand eingetragene Adresse: die Ordnerwahl springt hin, wenn es den Ordner gibt. */
export function adresseEingetragen(adresse) {
  if (art === 'ordner' && adresse) oeffnen(adresse);
  else fundeZeigen();
}

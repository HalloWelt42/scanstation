// Ansicht Anbinden: offen im Heimnetz oder nur an diesem Mac, die Adresse für andere Apps, wer schon angebunden ist.
import { api } from '../schnittstelle.js';
import { lage, setzen } from '../lage.js';
import { h, wann } from '../format.js';
import { melden, versuchen } from '../meldungen.js';

const $ = (s) => document.querySelector(s);
const AKTIV_MIN = 10;     // so lange nach der letzten Anfrage gilt eine App als aktiv

// Letzte Anfrage einer App in Worten; die Schnittstelle meldet sie als Methode und Weg
const TATEN = [
  [/^POST \/api\/v1\/scans$/, 'startet Scans'],
  [/^DELETE \/api\/v1\/scans/, 'bricht einen Scan ab'],
  [/^POST \/api\/v1\/stapel\/[^/]+\/abgeholt$/, 'holt Stapel ab'],
  [/^GET \/api\/v1\/stapel\/[^/]+\/(seiten|pdf)/, 'lädt Seiten'],
  [/^GET \/api\/v1\/stapel/, 'schaut nach Stapeln'],
  [/^GET \/api\/v1\/ereignisse$/, 'hört mit'],
  [/^GET \/api\/v1\/(zustand|faehigkeiten|stand)$/, 'fragt den Scanner ab'],
  [/^(PATCH|PUT) \/api\/v1\/einstellungen/, 'ändert Einstellungen'],
];

function tat(aktion) {
  return TATEN.find(([muster]) => muster.test(aktion))?.[1] ?? aktion;
}

/** Adresse, unter der andere Geräte die Scanstation erreichen: der Name im Heimnetz, sonst die aufgerufene. */
export function adresse() {
  return lage.stand?.adresse || location.origin;
}

function appsZeichnen() {
  const apps = lage.apps.filter((a) => !a.eigene);
  const tag = apps.filter((a) => Date.now() - new Date(a.zuletzt) < 864e5).length;
  $('#apps-zahl').textContent = apps.length ? `${tag} in 24 h` : '';
  $('#apps').innerHTML = apps.length ? apps.map((a) => {
    const aktiv = Date.now() - new Date(a.zuletzt) < AKTIV_MIN * 6e4;
    return `<div class="sc-app-zeile"><span class="sc-app-symbol"><i class="fa-solid fa-cube"></i></span>
      <div><b>${h(a.name)}</b><span class="zahl">${h(tat(a.letzte_aktion))} · zuletzt ${wann(a.zuletzt)}</span></div>
      <span class="zustand ${aktiv ? 'gut' : 'aus'}">${aktiv ? 'aktiv' : 'ruht'}</span></div>`;
  }).join('') : '<div class="sc-leer"><i class="fa-solid fa-cubes"></i><b>Noch keine App angebunden</b><span>Sobald eine App die Adresse nutzt, steht sie hier.</span></div>';
}

export function zeichnen() {
  const offen = lage.einstellungen?.offen ?? true;
  $('#offen').checked = offen;
  $('#offen-text').textContent = offen ? 'an' : 'aus';
  $('#offen-satz').textContent = offen
    ? 'Jedes Gerät und jede App im Heimnetz kann den Scanner über diese Adresse nutzen und steuern, ohne Anmeldung.'
    : 'Nur dieser Mac kann die Scanstation gerade nutzen. Andere Geräte und Apps bekommen eine Absage.';
  $('#adresse').textContent = adresse();
  $('#beispiel').textContent = `curl -X POST ${adresse()}/api/v1/scans \\
  -H 'Content-Type: application/json' \\
  -d '{"einstellungen": {"farbe": "grau", "dpi": 300}}'`;
  appsZeichnen();
}

export function einrichten() {
  $('#offen').onchange = async (e) => {
    const neu = await versuchen(() => api.aendern({ offen: e.target.checked }),
      e.target.checked ? 'Offen im Heimnetz' : 'Nur noch an diesem Mac');
    if (neu) setzen({ einstellungen: neu }); else zeichnen();
  };
  $('#kopieren').onclick = async () => {
    try {
      await navigator.clipboard.writeText(adresse());
      melden('Adresse kopiert');
    } catch {
      getSelection().selectAllChildren($('#adresse'));
      melden('Adresse markiert, kopieren mit Befehl C');
    }
  };
}

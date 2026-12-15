// Einstieg der Oberfläche: lädt den Stand, hört auf die Ereignisse der Scanstation, schaltet zwischen den Ansichten
// und zeichnet die sichtbare neu, sobald sich die Lage ändert.
import { ereignisseHoeren } from './schnittstelle.js';
import { allesLaden, appsLaden, faehigkeitenLaden, orteLaden, stapelLaden } from './laden.js';
import { lage, beobachten, setzen, stapelEinsetzen } from './lage.js';
import { darstellungEinrichten } from './darstellung.js';
import { kopfEinrichten } from './kopf.js';
import { melden } from './meldungen.js';
import * as scannen from './ansichten/scannen.js';
import * as ablage from './ansichten/ablage.js';
import * as anbinden from './ansichten/anbinden.js';
import * as geraet from './ansichten/geraet.js';

const ANSICHTEN = { scannen, ablage, anbinden, geraet };
const APPS_ALLE_MS = 30_000;     // Liste der Apps auffrischen, solange Anbinden offen ist

// -- Ereignisse ------------------------------------------------------------------------------------------------------

const stapelHolen = (() => {
  const geplant = new Map();
  return (kennung) => {
    clearTimeout(geplant.get(kennung));
    geplant.set(kennung, setTimeout(async () => {
      geplant.delete(kennung);
      const s = await stapelLaden(kennung);
      if (s) stapelEinsetzen(s);
    }, 150));
  };
})();

function beiEreignis(art, daten) {
  if (art === 'zustand') {
    const vorher = lage.zustand;
    setzen({ zustand: daten });
    if (daten.geraet && (!vorher?.geraet || !lage.faehigkeiten)) faehigkeitenLaden();
    if (!daten.geraet && lage.faehigkeiten) setzen({ faehigkeiten: null });
    if (daten.aktueller_stapel && daten.aktueller_stapel !== vorher?.aktueller_stapel
        && !lage.stapelListe.some((s) => s.kennung === daten.aktueller_stapel)) stapelHolen(daten.aktueller_stapel);
    if (daten.lage === 'scannt' && vorher?.lage !== 'scannt') setzen({ gezeigt: null });
  }
  if (art === 'seite') stapelHolen(daten.stapel);
  if (art === 'stapel') {
    if (daten.geloescht) stapelEinsetzen({ kennung: daten.kennung }, { geloescht: true });
    else stapelEinsetzen(daten);
  }
  if (art === 'orte') orteLaden();
  if (art === 'fehler') melden(daten.meldung, { fehler: true });
}

let ersteVerbindung = true;
function beiVerbindung(steht) {
  setzen({ verbunden: steht });
  if (steht && !ersteVerbindung) allesLaden().catch(() => {});      // nach einer Pause alles frisch holen
  if (steht) ersteVerbindung = false;
}

// -- Kopf und Ansichten ----------------------------------------------------------------------------------------------

function kopfZeichnen() {
  const z = lage.zustand, feld = document.querySelector('#kopf-zustand');
  const [art, text] = !lage.verbunden ? ['aus', 'Verbindet']
    : !z?.geraet ? ['aus', 'Kein Scanner']
      : z.lage === 'scannt' ? ['info', 'Scannt']
        : z.lage === 'stoerung' ? ['warn', 'Störung']
          : z.lage === 'beschaeftigt' ? ['info', 'Beschäftigt'] : ['gut', 'Scanner bereit'];
  feld.className = `zustand ${art}`;
  feld.textContent = text;
}

function ansichtAusAdresse() {
  const name = new URLSearchParams(location.search).get('ansicht');
  return name in ANSICHTEN ? name : 'scannen';
}

function ansichtZeigen() {
  for (const seite of document.querySelectorAll('.sc-seite')) seite.hidden = seite.dataset.seite !== lage.ansicht;
  for (const a of document.querySelectorAll('.sc-tabs a')) {
    if (a.dataset.ansicht === lage.ansicht) a.setAttribute('aria-current', 'page'); else a.removeAttribute('aria-current');
  }
  const adresse = new URL(location.href);
  adresse.searchParams.set('ansicht', lage.ansicht);
  if (adresse.href !== location.href) history.pushState(null, '', adresse);
}

function zeichnen() {
  kopfZeichnen();
  if (lage.einstellungen) ANSICHTEN[lage.ansicht].zeichnen();
}

let appsUhr = null;
function beiAenderung(_, teil) {
  if ('ansicht' in teil) {
    ansichtZeigen();
    clearInterval(appsUhr);
    if (lage.ansicht === 'anbinden') { appsLaden(); appsUhr = setInterval(appsLaden, APPS_ALLE_MS); }
  }
  zeichnen();
}

// -- Start -----------------------------------------------------------------------------------------------------------

async function starten() {
  darstellungEinrichten();
kopfEinrichten();
  for (const a of Object.values(ANSICHTEN)) a.einrichten();
  document.querySelector('.sc-tabs').addEventListener('click', (e) => {
    const a = e.target.closest('a[data-ansicht]');
    if (!a || e.metaKey || e.ctrlKey) return;
    e.preventDefault();
    setzen({ ansicht: a.dataset.ansicht, gezeigt: a.dataset.ansicht === 'scannen' ? null : lage.gezeigt });
  });
  addEventListener('popstate', () => setzen({ ansicht: ansichtAusAdresse() }));
  beobachten(beiAenderung);
  setzen({ ansicht: ansichtAusAdresse() });
  try {
    await allesLaden();
  } catch (f) {
    melden(f.status === 403 && f.daten?.nur_hier
      ? 'Die Scanstation ist gerade nur an ihrem Mac offen. Dort unter Anbinden lässt sie sich für das Heimnetz öffnen.'
      : f.message, { fehler: true });
  }
  ereignisseHoeren(beiEreignis, beiVerbindung);
}

starten();

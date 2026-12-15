// Meldungen unten rechts: jede Störung in Klartext mit ihrer Folge. Hinweise gehen nach einer Weile, Fehler bleiben,
// bis man sie schließt.
import { h } from './format.js';

const ort = () => document.querySelector('#meldungen');

export function melden(text, { fehler = false, dauer = 6000 } = {}) {
  const m = document.createElement('div');
  m.className = 'sc-meldung' + (fehler ? ' fehler' : '');
  m.setAttribute('role', fehler ? 'alert' : 'status');
  m.innerHTML = `<i class="fa-solid ${fehler ? 'fa-triangle-exclamation' : 'fa-circle-check'}"></i><div>${h(text)}</div>
    <button class="knopf still rund" type="button" title="Schließen"><i class="fa-solid fa-xmark"></i></button>`;
  m.querySelector('button').onclick = () => m.remove();
  ort().append(m);
  while (ort().children.length > 4) ort().firstElementChild.remove();
  if (!fehler) setTimeout(() => m.remove(), dauer);
}

/** Führt eine Handlung aus und meldet einen Fehler, statt ihn zu verschlucken. */
export async function versuchen(handlung, erfolg) {
  try {
    const ergebnis = await handlung();
    if (erfolg) melden(erfolg);
    return ergebnis;
  } catch (f) {
    melden(f.message || String(f), { fehler: true });
    return undefined;
  }
}

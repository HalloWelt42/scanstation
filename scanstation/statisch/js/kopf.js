// Kopfzeile: Reiter in einer Zeile, wenn sie passen; sonst in einer zweiten Zeile mit Text, zuletzt nur als Symbole.
// Gemessen statt an festen Breiten, damit auch die größere Schrift nie Reiter abschneidet.

const kopf = document.querySelector('.sc-kopf');
const reiter = document.querySelector('.sc-tabs');
const STUFEN = ['eine', 'zwei', 'symbole'];

function passt() {
  return reiter.scrollWidth <= reiter.clientWidth + 1;
}

function anpassen() {
  for (const stufe of STUFEN) {
    kopf.dataset.kopf = stufe;
    if (passt()) return;
  }
}

export function kopfEinrichten() {
  const beobachter = new ResizeObserver(() => anpassen());
  beobachter.observe(kopf);
  beobachter.observe(document.querySelector('.sc-marke'));
  beobachter.observe(document.querySelector('.sc-kopf-rechts'));      // Zustand rechts ändert seine Breite
  new MutationObserver(() => anpassen()).observe(document.documentElement, { attributes: true, attributeFilter: ['data-schrift'] });
  document.fonts?.ready.then(anpassen);
  anpassen();
}

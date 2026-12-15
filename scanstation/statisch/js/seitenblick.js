// Seite ansehen: eine Seite groß, blättern, vergrößern. Öffnet über die Lupe am Blatt oder per Doppelklick.
// Tasten: Pfeil links und rechts blättern, + und - ändern die Größe, 0 zeigt die ganze Seite, Escape schließt.
import { adressen } from './schnittstelle.js';

const STUFEN = [{ name: 'Ganz', faktor: 0 }, { name: 'Breite', faktor: 1 }, { name: '150 %', faktor: 1.5 },
  { name: '200 %', faktor: 2 }, { name: '300 %', faktor: 3 }];

const $ = (s) => document.querySelector(s);
const grund = $('#seitenblick');
const flaeche = $('#blick-flaeche');
const bild = $('#blick-bild');

let stapel = null, nummer = 1, stufe = 0;

function stand(seite) {
  return `${seite.datei}-${seite.bytes}-${seite.breite}x${seite.hoehe}`;
}

function groesseSetzen() {
  const s = STUFEN[stufe];
  flaeche.classList.toggle('ganz', s.faktor === 0);
  bild.style.inlineSize = s.faktor ? `${Math.round((flaeche.clientWidth - 32) * s.faktor)}px` : '';
  $('#blick-mass').textContent = s.name;
  $('#blick-kleiner').disabled = stufe === 0;
  $('#blick-groesser').disabled = stufe === STUFEN.length - 1;
}

function zeigen() {
  const seite = stapel.seiten[nummer - 1];
  bild.src = `${adressen.seite(stapel.kennung, nummer)}?v=${encodeURIComponent(stand(seite))}`;
  bild.alt = `Seite ${nummer}`;
  $('#blick-zahl').textContent = `Seite ${nummer} von ${stapel.seiten.length}`;
  $('#blick-zurueck').disabled = nummer === 1;
  $('#blick-vor').disabled = nummer === stapel.seiten.length;
  groesseSetzen();
  flaeche.scrollTo(0, 0);
}

function blaettern(schritt) {
  const neu = Math.min(stapel.seiten.length, Math.max(1, nummer + schritt));
  if (neu !== nummer) { nummer = neu; zeigen(); }
}

/** Ändert die Größe und hält dabei den Punkt unter `um` (Bildschirmpunkt) fest, sonst die Mitte. */
function stufeSetzen(neu, um = null) {
  neu = Math.min(STUFEN.length - 1, Math.max(0, neu));
  if (neu === stufe) return;
  const r = flaeche.getBoundingClientRect();
  const px = (um?.x ?? r.left + r.width / 2) - r.left, py = (um?.y ?? r.top + r.height / 2) - r.top;
  const anteilX = (flaeche.scrollLeft + px) / Math.max(1, flaeche.scrollWidth);
  const anteilY = (flaeche.scrollTop + py) / Math.max(1, flaeche.scrollHeight);
  stufe = neu;
  groesseSetzen();
  flaeche.scrollLeft = anteilX * flaeche.scrollWidth - px;
  flaeche.scrollTop = anteilY * flaeche.scrollHeight - py;
}

export function seitenblickOeffnen(s, n) {
  stapel = s;
  nummer = n;
  stufe = 0;
  grund.hidden = false;
  zeigen();
  $('#blick-schliessen').focus();
}

/** Neue Fassung des gezeigten Stapels (Seite gedreht, neue Seiten); schließt, wenn die Seite fehlt. */
export function seitenblickAuffrischen(s) {
  if (grund.hidden || s?.kennung !== stapel?.kennung) return;
  stapel = s;
  if (nummer > s.seiten.length) { schliessen(); return; }
  zeigen();
}

function schliessen() {
  grund.hidden = true;
  bild.removeAttribute('src');
}

$('#blick-zurueck').onclick = () => blaettern(-1);
$('#blick-vor').onclick = () => blaettern(1);
$('#blick-kleiner').onclick = () => stufeSetzen(stufe - 1);
$('#blick-groesser').onclick = () => stufeSetzen(stufe + 1);
$('#blick-ganz').onclick = () => stufeSetzen(stufe === 0 ? 1 : 0);
$('#blick-schliessen').onclick = schliessen;
grund.addEventListener('click', (e) => { if (e.target === grund) schliessen(); });
bild.addEventListener('dblclick', (e) => stufeSetzen(stufe === 0 ? 3 : 0, { x: e.clientX, y: e.clientY }));
flaeche.addEventListener('wheel', (e) => {
  if (!e.ctrlKey) return;            // Zwei-Finger-Zoom am Trackpad kommt als Rad mit Strg
  e.preventDefault();
  stufeSetzen(stufe + (e.deltaY < 0 ? 1 : -1), { x: e.clientX, y: e.clientY });
}, { passive: false });
new ResizeObserver(() => { if (!grund.hidden) groesseSetzen(); }).observe(flaeche);

// Ziehen verschiebt die vergrößerte Seite
let ziehen = null;
flaeche.addEventListener('pointerdown', (e) => {
  if (stufe === 0 || e.button !== 0) return;
  ziehen = { x: e.clientX, y: e.clientY, links: flaeche.scrollLeft, oben: flaeche.scrollTop };
  flaeche.setPointerCapture(e.pointerId);
  flaeche.classList.add('zieht');
});
flaeche.addEventListener('pointermove', (e) => {
  if (!ziehen) return;
  flaeche.scrollLeft = ziehen.links - (e.clientX - ziehen.x);
  flaeche.scrollTop = ziehen.oben - (e.clientY - ziehen.y);
});
for (const art of ['pointerup', 'pointercancel']) {
  flaeche.addEventListener(art, () => { ziehen = null; flaeche.classList.remove('zieht'); });
}

document.addEventListener('keydown', (e) => {
  if (grund.hidden) return;
  const taste = { ArrowLeft: () => blaettern(-1), ArrowRight: () => blaettern(1), '+': () => stufeSetzen(stufe + 1),
    '=': () => stufeSetzen(stufe + 1), '-': () => stufeSetzen(stufe - 1), 0: () => stufeSetzen(0), Escape: schliessen }[e.key];
  if (taste) { e.preventDefault(); e.stopPropagation(); taste(); }
}, true);

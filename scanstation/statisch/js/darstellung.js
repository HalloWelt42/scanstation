// Darstellung: Hell, Dunkel oder System und drei Schriftgrößen, dauerhaft im Browser gespeichert. Die Mac-App ruft
// dieselben Wege über ihr Menü Darstellung (window.scanstationDarstellung) und erfährt jede Änderung (darstellung_melden).
const THEMEN = ['hell', 'dunkel', 'system'];
const SYMBOL = { hell: 'fa-sun', dunkel: 'fa-moon', system: 'fa-circle-half-stroke' };
const NAME = { hell: 'Hell', dunkel: 'Dunkel', system: 'System' };
const SCHRIFT = ['klein', 'mittel', 'gross'];
const wurzel = document.documentElement;
const systemDunkel = matchMedia('(prefers-color-scheme: dark)');

let thema = THEMEN.includes(localStorage.getItem('sc-thema')) ? localStorage.getItem('sc-thema') : 'system';
let schrift = SCHRIFT.includes(localStorage.getItem('sc-schrift')) ? localStorage.getItem('sc-schrift') : 'klein';

function anwenden() {
  const dunkel = thema === 'dunkel' || (thema === 'system' && systemDunkel.matches);
  wurzel.dataset.theme = dunkel ? 'dunkel' : 'hell';
  wurzel.dataset.schrift = schrift;
  const knopf = document.querySelector('#thema');
  knopf.querySelector('i').className = 'fa-solid ' + SYMBOL[thema];
  knopf.title = `Darstellung: ${NAME[thema]}`;
  document.querySelector('#kleiner').disabled = schrift === SCHRIFT[0];
  document.querySelector('#groesser').disabled = schrift === SCHRIFT.at(-1);
  localStorage.setItem('sc-thema', thema);
  localStorage.setItem('sc-schrift', schrift);
  // In der Mac-App geht die Titelleiste mit; im Browser gibt es diesen Weg nicht.
  window.__TAURI_INTERNALS__?.invoke('darstellung_melden', { thema }).catch(() => {});
}

export const darstellung = {
  thema(t) { if (THEMEN.includes(t)) { thema = t; anwenden(); } },
  weiter() { thema = THEMEN[(THEMEN.indexOf(thema) + 1) % THEMEN.length]; anwenden(); },
  schrift(schritt) {
    schrift = SCHRIFT[Math.min(SCHRIFT.length - 1, Math.max(0, SCHRIFT.indexOf(schrift) + schritt))];
    anwenden();
  },
};

export function darstellungEinrichten() {
  document.querySelector('#thema').onclick = () => darstellung.weiter();
  document.querySelector('#kleiner').onclick = () => darstellung.schrift(-1);
  document.querySelector('#groesser').onclick = () => darstellung.schrift(1);
  systemDunkel.addEventListener('change', anwenden);
  window.scanstationDarstellung = darstellung;
  anwenden();
}

// Fenster und Menüs: Löschen mit Folgenvorschau, Speicherort anlegen oder ändern, aufklappende Menüs.
import { api, Fehler } from './schnittstelle.js';
import { groesse, h } from './format.js';
import { melden } from './meldungen.js';
import { adresseEingetragen, ortwahlZeigen } from './ortwahl.js';
import { lage } from './lage.js';

// -- Menüs: eines offen, Klick daneben oder Escape schließt ------------------------------------------------------------

let offenesMenue = null;

export function menueUmschalten(menue, knopf) {
  const auf = menue.hidden;
  menueSchliessen();
  if (auf) {
    menue.hidden = false;
    knopf?.setAttribute('aria-expanded', 'true');
    offenesMenue = { menue, knopf };
  }
}

export function menueSchliessen() {
  if (!offenesMenue) return;
  offenesMenue.menue.hidden = true;
  offenesMenue.knopf?.setAttribute('aria-expanded', 'false');
  offenesMenue = null;
}

document.addEventListener('click', (e) => {
  if (offenesMenue && !offenesMenue.menue.contains(e.target) && !offenesMenue.knopf?.contains(e.target)) menueSchliessen();
});
document.addEventListener('keydown', (e) => {
  if (e.key !== 'Escape') return;
  menueSchliessen();
  document.querySelectorAll('.sc-dialog-grund:not([hidden])').forEach((d) => { d.hidden = true; });
});

function fensterEinrichten(grund) {
  grund.querySelectorAll('[data-zu]').forEach((b) => { b.onclick = () => { grund.hidden = true; }; });
  grund.addEventListener('click', (e) => { if (e.target === grund) grund.hidden = true; });
}

// -- Löschen: erst fragen, Antwort 428 zeigt, was ginge -----------------------------------------------------------------

const loeschenGrund = document.querySelector('#loeschen-dialog');
fensterEinrichten(loeschenGrund);

/**
 * `aufruf(bestaetigt)` ruft den Löschweg. Ohne Bestätigung antwortet die Scanstation mit 428 und der Vorschau; sie
 * steht im Fenster, und erst "Endgültig löschen" ruft mit Bestätigung.
 */
export async function loeschenMitVorschau(titel, aufruf) {
  let vorschau;
  try {
    await aufruf(false);
    return true;                           // nichts zu bestätigen
  } catch (f) {
    if (!(f instanceof Fehler) || f.status !== 428) { melden(f.message, { fehler: true }); return false; }
    vorschau = f.daten.vorschau;
  }
  loeschenGrund.querySelector('#loeschen-titel span').textContent = titel;
  loeschenGrund.querySelector('#loeschen-folgen').innerHTML = folgenHtml(vorschau);
  loeschenGrund.hidden = false;
  return new Promise((fertig) => {
    const ja = loeschenGrund.querySelector('#loeschen-ja');
    const zu = () => { loeschenGrund.hidden = true; beobachter.disconnect(); };
    const beobachter = new MutationObserver(() => { if (loeschenGrund.hidden) { beobachter.disconnect(); fertig(false); } });
    beobachter.observe(loeschenGrund, { attributes: true, attributeFilter: ['hidden'] });
    ja.focus();
    ja.onclick = async () => {
      ja.disabled = true;
      try {
        await aufruf(true);
        beobachter.disconnect();
        loeschenGrund.hidden = true;
        fertig(true);
      } catch (f) {
        melden(f.message, { fehler: true });
        zu();
        fertig(false);
      } finally {
        ja.disabled = false;
      }
    };
  });
}

function folgenHtml(v) {
  if (v.ort) {
    return `<p style="margin: 0">Der Speicherort <b>${h(v.ort)}</b> verschwindet aus der Scanstation.</p>
      <ul class="sc-folgen"><li><code>${h(v.adresse)}</code></li></ul>
      ${v.standard ? '<p class="still" style="margin: 0">Er ist Standard. Neue Stapel bleiben danach nur hier.</p>' : ''}
      <div class="sc-hinweis info"><i class="fa-solid fa-circle-info"></i><div>${h(v.hinweis)}</div></div>`;
  }
  const n = v.seiten.length;
  return `<p style="margin: 0">${n === 1 ? 'Eine Seite' : `${n} Seiten`} mit zusammen <b class="zahl">${groesse(v.bytes)}</b>
      gehen endgültig verloren. Das lässt sich nicht rückgängig machen.</p>
    <ul class="sc-folgen">${v.pfade.map((p) => `<li><code>${h(p)}</code></li>`).join('')}</ul>
    <p class="still" style="margin: 0">Was schon an einem Speicherort liegt oder eine App abgeholt hat, bleibt dort.</p>`;
}

// -- Speicherort anlegen oder ändern -------------------------------------------------------------------------------------

const ortGrund = document.querySelector('#ort-dialog');
const form = document.querySelector('#ort-formular');
fensterEinrichten(ortGrund);

const HILFE = {
  ordner: ['/Users/ich/Scans', 'Oben wählen oder den Pfad eintragen'],
  smb: ['smb://nas/scans', 'Freigabe und Ordner, wie im Finder unter Mit Server verbinden'],
  webdav: ['https://dav.example/scans', 'Adresse des Ordners beim WebDAV-Dienst'],
};
let ortArt = 'ordner', ortKennung = null, nachher = null, vorgeschlagenerName = '';

/** Übernimmt einen gewählten Ort. Den Namen nur, solange er leer ist oder selbst ein Vorschlag war. */
function uebernehmen({ adresse, name, benutzer }) {
  form.adresse.value = adresse;
  if (!form.name.value.trim() || form.name.value === vorgeschlagenerName) {
    form.name.value = name;
    vorgeschlagenerName = name;
  }
  if (benutzer && !form.benutzer.value) form.benutzer.value = benutzer;
  pruefungZeigen(null);
}

function artSetzen(art) {
  ortArt = art;
  form.querySelectorAll('#ort-art button').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.wert === art)));
  form.adresse.placeholder = HILFE[art][0];
  form.querySelector('#ort-adresse-hilfe').textContent = HILFE[art][1];
  form.querySelector('#ort-zugang').hidden = art === 'ordner';
  ortwahlZeigen(art, form.adresse.value.trim(), uebernehmen);
}
form.querySelector('#ort-art').onclick = (e) => {
  const b = e.target.closest('button');
  if (!b || b.dataset.wert === ortArt) return;
  form.adresse.value = '';            // eine Adresse der anderen Art passt nicht
  artSetzen(b.dataset.wert);
  pruefungZeigen(null);
};
form.adresse.onchange = () => adresseEingetragen(form.adresse.value.trim());

function musterProbe() {
  const jetzt = new Date(), z = (n) => String(n).padStart(2, '0');
  const werte = { jahr: jetzt.getFullYear(), monat: z(jetzt.getMonth() + 1), tag: z(jetzt.getDate()),
    uhrzeit: `${z(jetzt.getHours())}-${z(jetzt.getMinutes())}`, datum: `${jetzt.getFullYear()}-${z(jetzt.getMonth() + 1)}-${z(jetzt.getDate())}`,
    stapel: 'a1b2c3d4e5' };
  const probe = form.muster.value.replace(/\{(\w+)\}/g, (ganz, name) => werte[name] ?? ganz);
  form.querySelector('#ort-muster-probe').textContent = `ergibt ${probe || 'keinen Unterordner'}`;
}
form.muster.oninput = musterProbe;

function daten() {
  return {
    name: form.name.value.trim(), art: ortArt, adresse: form.adresse.value.trim(),
    benutzer: ortArt === 'ordner' ? null : form.benutzer.value.trim() || null,
    // leeres Feld beim Ändern heißt: Passwort bleibt
    passwort: ortArt === 'ordner' ? null : form.passwort.value || null,
    muster: form.muster.value.trim(), standard: form.standard.checked,
  };
}

function pruefungZeigen(stand) {
  const feld = form.querySelector('#ort-pruefung');
  feld.hidden = !stand;
  if (!stand) return;
  const gut = stand.erreichbar && stand.schreiben_geprueft;
  feld.className = 'sc-hinweis ' + (gut ? 'info' : 'fehler');
  feld.querySelector('i').className = 'fa-solid ' + (gut ? 'fa-circle-check' : 'fa-circle-xmark');
  feld.querySelector('b').textContent = gut ? 'Verbindung steht' : 'Geht so nicht';
  feld.querySelector('.still').textContent = gut
    ? `${stand.frei_bytes != null ? `${groesse(stand.frei_bytes)} frei, ` : ''}Schreiben geprüft`
    : stand.meldung || 'Keine Verbindung';
}

form.querySelector('#ort-pruefen').onclick = async () => {
  const knopf = form.querySelector('#ort-pruefen');
  knopf.disabled = true;
  try { pruefungZeigen(await api.ortPruefen(daten(), ortKennung)); }
  catch (f) { pruefungZeigen({ erreichbar: false, meldung: f.message }); }
  finally { knopf.disabled = false; }
};

form.onsubmit = async (e) => {
  e.preventDefault();
  const knopf = form.querySelector('#ort-speichern');
  knopf.disabled = true;
  try {
    const ort = ortKennung ? await api.ortAendern(ortKennung, daten()) : await api.ortNeu(daten());
    ortGrund.hidden = true;
    melden(ortKennung ? `${ort.name} geändert` : `${ort.name} hinzugefügt`);
    nachher?.(ort);
  } catch (f) {
    melden(f.message, { fehler: true });
  } finally {
    knopf.disabled = false;
  }
};

/** Öffnet das Fenster; mit `ort` zum Ändern, sonst zum Anlegen. `fertig(ort)` läuft nach dem Speichern. */
export function ortFenster(ort = null, fertig = null) {
  ortKennung = ort?.kennung ?? null;
  nachher = fertig;
  form.reset();
  vorgeschlagenerName = '';
  form.name.value = ort?.name ?? '';
  form.adresse.value = ort?.adresse ?? '';
  form.benutzer.value = ort?.benutzer ?? '';
  form.passwort.placeholder = ort?.hat_passwort ? 'gespeichert, leer lassen zum Behalten' : '';
  form.muster.value = ort?.muster ?? '{jahr}/{monat}/{tag} {uhrzeit}';
  form.standard.checked = ort?.standard ?? !lage.orte.length;   // der erste Ort wird Standard, sonst bleibt alles nur hier
  form.querySelector('#ort-titel span').textContent = ort ? 'Speicherort ändern' : 'Speicherort hinzufügen';
  form.querySelector('#ort-titel i').className = 'fa-solid ' + (ort ? 'fa-pen' : 'fa-folder-plus');
  form.querySelector('#ort-speichern span').textContent = ort ? 'Speichern' : 'Hinzufügen';
  musterProbe();
  pruefungZeigen(null);
  ortGrund.hidden = false;
  artSetzen(ort?.art ?? 'ordner');
  (ort ? form.name : form.querySelector('#ort-art [aria-pressed="true"]')).focus();
}

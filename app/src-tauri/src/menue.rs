//! Natives Menü: App, Bearbeiten, Ansicht, Darstellung, Fenster. Ansicht und Darstellung steuern die Oberfläche über
//! das, was sie selbst anbietet (`window.scanstationDarstellung`, die Reiter mit `data-ansicht`).

use tauri::menu::{AboutMetadataBuilder, Menu, MenuEvent, MenuItem, PredefinedMenuItem, Submenu};
use tauri::{AppHandle, Manager, Runtime};

use crate::HAUPTFENSTER;

/// Eintrag des Menüs: Kennung, Text, Taste, Wirkung in der Oberfläche.
struct Eintrag {
    kennung: &'static str,
    text: &'static str,
    taste: Option<&'static str>,
    skript: &'static str,
}

const ANSICHTEN: [Eintrag; 4] = [
    Eintrag { kennung: "ansicht-scannen", text: "Scannen", taste: Some("CmdOrCtrl+1"),
              skript: "document.querySelector('a[data-ansicht=\"scannen\"]')?.click()" },
    Eintrag { kennung: "ansicht-ablage", text: "Ablage", taste: Some("CmdOrCtrl+2"),
              skript: "document.querySelector('a[data-ansicht=\"ablage\"]')?.click()" },
    Eintrag { kennung: "ansicht-anbinden", text: "Anbinden", taste: Some("CmdOrCtrl+3"),
              skript: "document.querySelector('a[data-ansicht=\"anbinden\"]')?.click()" },
    Eintrag { kennung: "ansicht-geraet", text: "Gerät", taste: Some("CmdOrCtrl+4"),
              skript: "document.querySelector('a[data-ansicht=\"geraet\"]')?.click()" },
];

const NEU_LADEN: Eintrag = Eintrag { kennung: "neu-laden", text: "Neu laden", taste: Some("CmdOrCtrl+R"), skript: "location.reload()" };

const DARSTELLUNG: [Eintrag; 6] = [
    Eintrag { kennung: "thema-hell", text: "Hell", taste: None, skript: "window.scanstationDarstellung?.thema('hell')" },
    Eintrag { kennung: "thema-dunkel", text: "Dunkel", taste: None, skript: "window.scanstationDarstellung?.thema('dunkel')" },
    Eintrag { kennung: "thema-system", text: "Wie das System", taste: None, skript: "window.scanstationDarstellung?.thema('system')" },
    Eintrag { kennung: "schrift-groesser", text: "Schrift größer", taste: Some("CmdOrCtrl+="),
              skript: "window.scanstationDarstellung?.schrift(1)" },
    Eintrag { kennung: "schrift-kleiner", text: "Schrift kleiner", taste: Some("CmdOrCtrl+-"),
              skript: "window.scanstationDarstellung?.schrift(-1)" },
    // Die kleinste Stufe ist die Vorgabe der Oberfläche.
    Eintrag { kennung: "schrift-normal", text: "Normale Schriftgröße", taste: Some("CmdOrCtrl+0"),
              skript: "window.scanstationDarstellung?.schrift(-99)" },
];

pub const IM_BROWSER: &str = "im-browser";

fn punkt<R: Runtime>(app: &AppHandle<R>, e: &Eintrag) -> tauri::Result<MenuItem<R>> {
    MenuItem::with_id(app, e.kennung, e.text, true, e.taste)
}

pub fn bauen<R: Runtime>(app: &AppHandle<R>) -> tauri::Result<Menu<R>> {
    let info = app.package_info();
    let ueber = AboutMetadataBuilder::new()
        .name(Some("Scanstation"))
        .version(Some(info.version.to_string()))
        .copyright(Some("Copyright (c) 2025-2026 HalloWelt42"))
        .build();
    let trenner = || PredefinedMenuItem::separator(app);

    let app_menue = Submenu::with_items(app, "Scanstation", true, &[
        &PredefinedMenuItem::about(app, Some("Über Scanstation"), Some(ueber))?,
        &trenner()?,
        &PredefinedMenuItem::services(app, Some("Dienste"))?,
        &trenner()?,
        &PredefinedMenuItem::hide(app, Some("Scanstation ausblenden"))?,
        &PredefinedMenuItem::hide_others(app, Some("Andere ausblenden"))?,
        &PredefinedMenuItem::show_all(app, Some("Alle einblenden"))?,
        &trenner()?,
        &PredefinedMenuItem::quit(app, Some("Scanstation beenden"))?,
    ])?;
    let bearbeiten = Submenu::with_items(app, "Bearbeiten", true, &[
        &PredefinedMenuItem::undo(app, Some("Widerrufen"))?,
        &PredefinedMenuItem::redo(app, Some("Wiederholen"))?,
        &trenner()?,
        &PredefinedMenuItem::cut(app, Some("Ausschneiden"))?,
        &PredefinedMenuItem::copy(app, Some("Kopieren"))?,
        &PredefinedMenuItem::paste(app, Some("Einsetzen"))?,
        &PredefinedMenuItem::select_all(app, Some("Alles auswählen"))?,
    ])?;
    let ansicht = Submenu::with_items(app, "Ansicht", true, &[
        &punkt(app, &ANSICHTEN[0])?,
        &punkt(app, &ANSICHTEN[1])?,
        &punkt(app, &ANSICHTEN[2])?,
        &punkt(app, &ANSICHTEN[3])?,
        &trenner()?,
        &punkt(app, &NEU_LADEN)?,
        &MenuItem::with_id(app, IM_BROWSER, "Im Browser öffnen", true, None::<&str>)?,
        &trenner()?,
        &PredefinedMenuItem::fullscreen(app, Some("Vollbild"))?,
    ])?;
    let darstellung = Submenu::with_items(app, "Darstellung", true, &[
        &punkt(app, &DARSTELLUNG[0])?,
        &punkt(app, &DARSTELLUNG[1])?,
        &punkt(app, &DARSTELLUNG[2])?,
        &trenner()?,
        &punkt(app, &DARSTELLUNG[3])?,
        &punkt(app, &DARSTELLUNG[4])?,
        &punkt(app, &DARSTELLUNG[5])?,
    ])?;
    let fenster = Submenu::with_items(app, "Fenster", true, &[
        &PredefinedMenuItem::minimize(app, Some("Im Dock ablegen"))?,
        &PredefinedMenuItem::maximize(app, Some("Zoomen"))?,
        &trenner()?,
        &PredefinedMenuItem::close_window(app, Some("Fenster schließen"))?,
    ])?;
    Menu::with_items(app, &[&app_menue, &bearbeiten, &ansicht, &darstellung, &fenster])
}

/// Skript eines Eintrags; `None` für Einträge, die nicht in der Oberfläche wirken.
fn skript(kennung: &str) -> Option<&'static str> {
    ANSICHTEN.iter().chain(DARSTELLUNG.iter()).chain(std::iter::once(&NEU_LADEN))
        .find(|e| e.kennung == kennung)
        .map(|e| e.skript)
}

pub fn ausfuehren<R: Runtime>(app: &AppHandle<R>, ereignis: &MenuEvent, im_browser: impl Fn()) {
    let kennung = ereignis.id().as_ref();
    if kennung == IM_BROWSER {
        im_browser();
    } else if let (Some(s), Some(f)) = (skript(kennung), app.get_webview_window(HAUPTFENSTER)) {
        let _ = f.eval(s);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn jeder_eintrag_hat_eine_eigene_kennung_und_ein_skript() {
        let alle: Vec<&Eintrag> = ANSICHTEN.iter().chain(DARSTELLUNG.iter()).chain(std::iter::once(&NEU_LADEN)).collect();
        let mut kennungen: Vec<&str> = alle.iter().map(|e| e.kennung).collect();
        kennungen.push(IM_BROWSER);
        let anzahl = kennungen.len();
        kennungen.sort_unstable();
        kennungen.dedup();
        assert_eq!(kennungen.len(), anzahl);
        for e in alle {
            assert_eq!(skript(e.kennung), Some(e.skript));
        }
        assert_eq!(skript(IM_BROWSER), None);
    }
}

//! Mac-App der Scanstation: ein Fenster auf den Dienst, der Dienst selbst als gebündeltes Programm in der App.
//!
//! Beim Start zeigt das Fenster die Ladeseite (`app/laden`), die App startet den Dienst (oder nutzt einen, der am
//! Port schon läuft) und lädt dann seine Oberfläche. Beim Beenden hält sie nur einen selbst gestarteten Dienst an.
//! Das Menü Darstellung und Ansicht steuert die Oberfläche (`menue.rs`). Links nach außen gehen an das System.

mod dienst;
mod einstellung;
mod finder;
mod menue;

use std::path::Path;
use std::process::Command;
use std::sync::Mutex;
use std::thread;
use std::time::Duration;

use tauri::webview::{DownloadEvent, NewWindowResponse, PageLoadEvent};
use tauri::{AppHandle, Manager, RunEvent, Theme, Url, WebviewWindow};

use dienst::{Dienst, Protokoll};
use einstellung::Einstellung;

pub const HAUPTFENSTER: &str = "main";
/// So lange darf der erste Start dauern (das gebündelte Programm entpackt nichts, braucht aber einige Sekunden).
const STARTFRIST: Duration = Duration::from_secs(60);

/// Was beim Start schiefging, für die Ladeseite (auch wenn sie erst nach der Meldung fertig lädt).
#[derive(Default)]
struct Startfehler(Mutex<Option<String>>);

fn im_system_oeffnen(ziel: &str) {
    let _ = Command::new("/usr/bin/open").arg(ziel).spawn();
}

fn im_finder_zeigen(pfad: &Path) {
    let _ = Command::new("/usr/bin/open").arg("-R").arg(pfad).spawn();
}

/// Lädt die Webansicht selbst: die Ladeseite der App und die Oberfläche des eigenen Dienstes.
fn eigene_seite(ziel: &Url, port: u16) -> bool {
    match ziel.scheme() {
        "tauri" | "about" => true,
        "http" | "https" => match ziel.host_str() {
            Some("tauri.localhost") => true,
            Some("127.0.0.1") => ziel.port() == Some(port),
            _ => false,
        },
        _ => false,
    }
}

fn nach_aussen(ziel: &Url) -> bool {
    matches!(ziel.scheme(), "http" | "https" | "mailto")
}

/// Öffnet einen Ordner eines Speicherorts oder einen abgelegten Stapel im Finder (Taste "Im Finder").
#[tauri::command]
fn finder_zeigen(pfad: String) -> Result<(), String> {
    finder::zeigen(&finder::ziel(&pfad, &dirs::home_dir().unwrap_or_default())?)
}

/// Öffnet den Ordner eines Stapels in der Ablage der Scanstation im Finder.
#[tauri::command]
fn stapel_zeigen(kennung: String) -> Result<(), String> {
    finder::zeigen(&finder::Ziel::Ordner(finder::stapel_ordner(&einstellung::datenordner(), &kennung)?))
}

fn fehler_zeigen(fenster: &WebviewWindow, text: &str) {
    let text = serde_json::to_string(text).unwrap_or_default();
    let _ = fenster.eval(format!("window.melden && window.melden({text})"));
}

/// Die Oberfläche meldet ihre Darstellung (auch wenn sie über ihre eigene Taste wechselt); die Titelleiste geht mit.
#[tauri::command]
fn darstellung_melden(fenster: WebviewWindow, thema: String) {
    let _ = fenster.set_theme(match thema.as_str() {
        "hell" => Some(Theme::Light),
        "dunkel" => Some(Theme::Dark),
        _ => None,
    });
}

fn dienst_bereitstellen(app: &AppHandle, e: &Einstellung) -> Result<(), String> {
    match dienst::lage(e.port, dienst::FREI_FRIST) {
        dienst::Lage::Scanstation => return Ok(()),
        dienst::Lage::Fremd => {
            let datei = einstellung::datenordner().join(einstellung::DATEI);
            return Err(format!("Port {} ist von einem anderen Programm belegt.\nEin anderer Port lässt sich in {} eintragen.",
                               e.port, datei.display()));
        }
        dienst::Lage::Frei => {}
    }
    let programm = app.path().resource_dir().map_err(|f| f.to_string())?.join("dienst/scanstation-dienst/scanstation-dienst");
    let protokolle = dirs::home_dir().unwrap_or_default().join("Library/Logs/Scanstation");
    let protokoll = Protokoll::im_ordner(&protokolle);
    app.state::<Dienst>().starten(&programm, e, &protokoll, STARTFRIST).map_err(|f| {
        let ende = protokoll.ende(8);
        format!("{f}.\nProtokoll: {}{}", protokoll.0.display(), if ende.is_empty() { String::new() } else { format!("\n\n{ende}") })
    })
}

fn bereitstellen_und_laden(app: AppHandle, e: Result<Einstellung, String>) {
    let ergebnis = e.and_then(|e| dienst_bereitstellen(&app, &e).map(|()| e));
    let Some(fenster) = app.get_webview_window(HAUPTFENSTER) else { return };
    match ergebnis {
        Ok(e) => {
            if let Ok(ziel) = Url::parse(&e.eigene_adresse()) {
                let _ = fenster.navigate(ziel);
            }
        }
        Err(text) => {
            *app.state::<Startfehler>().0.lock().expect("Startfehler gesperrt") = Some(text.clone());
            fehler_zeigen(&fenster, &text);
        }
    }
}

pub fn starten() {
    tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(f) = app.get_webview_window(HAUPTFENSTER) {
                let _ = f.unminimize();
                let _ = f.show();
                let _ = f.set_focus();
            }
        }))
        .plugin(tauri_plugin_window_state::Builder::default().build())
        .manage(Dienst::default())
        .manage(Startfehler::default())
        .invoke_handler(tauri::generate_handler![darstellung_melden, finder_zeigen, stapel_zeigen])
        .menu(menue::bauen)
        .on_menu_event(|app, ereignis| {
            let port = app.try_state::<Einstellung>().map(|e| e.eigene_adresse());
            menue::ausfuehren(app, &ereignis, || {
                if let Some(adresse) = &port {
                    im_system_oeffnen(adresse);
                }
            });
        })
        .setup(|app| {
            let einstellung = Einstellung::laden(&einstellung::datenordner());
            let port = einstellung.as_ref().map(|e| e.port).unwrap_or_default();
            if let Ok(e) = &einstellung {
                app.manage(e.clone());
            }
            let konfig = app.config().app.windows.iter().find(|f| f.label == HAUPTFENSTER).cloned()
                .ok_or("Hauptfenster fehlt in tauri.conf.json")?;
            tauri::WebviewWindowBuilder::from_config(app.handle(), &konfig)?
                .on_navigation(move |ziel| {
                    if eigene_seite(ziel, port) {
                        return true;
                    }
                    if nach_aussen(ziel) {
                        im_system_oeffnen(ziel.as_str());
                    }
                    false
                })
                .on_new_window(|ziel, _| {
                    if nach_aussen(&ziel) {
                        im_system_oeffnen(ziel.as_str());
                    }
                    NewWindowResponse::Deny
                })
                // PDF und Seiten landen wie im Browser in Downloads; danach zeigt der Finder die Datei.
                .on_download(|_, ereignis| {
                    if let DownloadEvent::Finished { path: Some(pfad), success: true, .. } = ereignis {
                        im_finder_zeigen(&pfad);
                    }
                    true
                })
                .on_page_load(|fenster, laden| {
                    if laden.event() == PageLoadEvent::Finished && laden.url().scheme() == "tauri" {
                        if let Some(text) = fenster.app_handle().state::<Startfehler>().0.lock().expect("gesperrt").clone() {
                            fehler_zeigen(&fenster, &text);
                        }
                    }
                })
                .build()?;
            let handle = app.handle().clone();
            thread::spawn(move || bereitstellen_und_laden(handle, einstellung));
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("Scanstation startet nicht")
        .run(|app, ereignis| {
            if let RunEvent::Exit = ereignis {
                app.state::<Dienst>().beenden();
            }
        });
}

#[cfg(test)]
mod tests {
    use super::*;

    fn url(text: &str) -> Url {
        Url::parse(text).unwrap()
    }

    #[test]
    fn laedt_nur_die_ladeseite_und_den_eigenen_dienst() {
        assert!(eigene_seite(&url("tauri://localhost/index.html"), 8583));
        assert!(eigene_seite(&url("http://127.0.0.1:8583/?ansicht=ablage"), 8583));
        assert!(!eigene_seite(&url("http://127.0.0.1:8590/"), 8583));
        assert!(!eigene_seite(&url("http://scanner.local/"), 8583));
        assert!(!eigene_seite(&url("file:///etc/passwd"), 8583));
    }

    #[test]
    fn nach_aussen_gehen_nur_netz_und_post() {
        assert!(nach_aussen(&url("https://example.org/")));
        assert!(nach_aussen(&url("mailto:jemand@example.org")));
        assert!(!nach_aussen(&url("file:///etc/passwd")));
    }
}

//! Einstellung der App in `app.json` im Datenordner der Scanstation. Fehlt sie, schreibt die App die Vorgaben hinein,
//! damit man sieht, was sich einstellen lässt.

use std::fs;
use std::path::{Path, PathBuf};
use std::process::Command;

use serde::{Deserialize, Serialize};

pub const DATEI: &str = "app.json";

#[derive(Debug, Clone, PartialEq, Deserialize, Serialize)]
#[serde(default)]
pub struct Einstellung {
    /// Wo der Dienst lauscht. `0.0.0.0`: auch andere Geräte im Heimnetz erreichen ihn, ob sie die Schnittstelle nutzen
    /// dürfen, entscheidet der Schalter unter Anbinden. `127.0.0.1`: nur dieser Mac (etwa hinter einem Vorbau mit https).
    pub host: String,
    pub port: u16,
    /// Adresse, unter der andere Geräte die Scanstation finden (Ansicht Anbinden). Leer: Name des Macs im Netz.
    pub adresse: Option<String>,
}

impl Default for Einstellung {
    fn default() -> Self {
        Self { host: "0.0.0.0".into(), port: 8583, adresse: None }
    }
}

impl Einstellung {
    pub fn laden(ordner: &Path) -> Result<Self, String> {
        let datei = ordner.join(DATEI);
        match fs::read_to_string(&datei) {
            Ok(text) => serde_json::from_str(&text).map_err(|f| format!("{} ist nicht lesbar: {f}", datei.display())),
            Err(_) => {
                let vorgabe = Self::default();
                fs::create_dir_all(ordner).map_err(|f| format!("{} lässt sich nicht anlegen: {f}", ordner.display()))?;
                let text = serde_json::to_string_pretty(&vorgabe).expect("Einstellung lässt sich immer schreiben");
                fs::write(&datei, text + "\n").map_err(|f| format!("{} lässt sich nicht schreiben: {f}", datei.display()))?;
                Ok(vorgabe)
            }
        }
    }

    /// Die Oberfläche lädt die App immer über diesen Mac selbst.
    pub fn eigene_adresse(&self) -> String {
        format!("http://127.0.0.1:{}/", self.port)
    }

    pub fn nur_hier(&self) -> bool {
        matches!(self.host.as_str(), "127.0.0.1" | "localhost" | "::1")
    }

    /// Adresse für andere Geräte: eingestellt, sonst der Bonjour-Name des Macs, wenn der Dienst im Heimnetz lauscht.
    pub fn adresse_im_netz(&self) -> Option<String> {
        if let Some(a) = self.adresse.as_ref().filter(|a| !a.trim().is_empty()) {
            return Some(a.trim().to_owned());
        }
        if self.nur_hier() {
            return None;
        }
        let aus = Command::new("/usr/sbin/scutil").args(["--get", "LocalHostName"]).output().ok()?;
        let name = String::from_utf8_lossy(&aus.stdout).trim().to_owned();
        (!name.is_empty()).then(|| format!("http://{name}.local:{}", self.port))
    }
}

/// Datenordner wie im Dienst: SCANSTATION_DATEN oder ~/Library/Application Support/Scanstation.
pub fn datenordner() -> PathBuf {
    std::env::var_os("SCANSTATION_DATEN")
        .map(PathBuf::from)
        .unwrap_or_else(|| dirs::data_dir().unwrap_or_default().join("Scanstation"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn schreibt_die_vorgaben_wenn_nichts_da_ist_und_liest_sie_wieder() {
        let ordner = std::env::temp_dir().join(format!("scanstation-einstellung-{}", std::process::id()));
        let _ = fs::remove_dir_all(&ordner);
        assert_eq!(Einstellung::laden(&ordner).unwrap(), Einstellung::default());
        fs::write(ordner.join(DATEI), r#"{"port": 8600, "host": "127.0.0.1"}"#).unwrap();
        let e = Einstellung::laden(&ordner).unwrap();
        assert_eq!((e.port, e.nur_hier(), e.adresse_im_netz()), (8600, true, None));
        assert_eq!(e.eigene_adresse(), "http://127.0.0.1:8600/");
        let _ = fs::remove_dir_all(&ordner);
    }

    #[test]
    fn eingestellte_adresse_geht_vor() {
        let e = Einstellung { adresse: Some(" https://scanstation.example ".into()), ..Einstellung::default() };
        assert_eq!(e.adresse_im_netz().as_deref(), Some("https://scanstation.example"));
    }
}

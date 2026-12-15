//! Im Finder zeigen: Ordner von Speicherorten und Stapeln. Die Oberfläche nennt nur einen Pfad, eine SMB-Adresse oder
//! die Kennung eines Stapels; geöffnet wird nur, was es gibt. Ordner öffnet der Finder, Dateien zeigt er markiert.

use std::path::{Path, PathBuf};
use std::process::Command;

#[derive(Debug, PartialEq)]
pub enum Ziel {
    Ordner(PathBuf),
    Datei(PathBuf),
    Freigabe(String),
}

/// Pfad (auch mit ~) oder smb://-Adresse zu einem Ziel im Finder.
pub fn ziel(pfad: &str, heim: &Path) -> Result<Ziel, String> {
    if pfad.starts_with("smb://") {
        return Ok(Ziel::Freigabe(pfad.to_string()));
    }
    let voll = match pfad.strip_prefix('~') {
        Some(rest) => heim.join(rest.trim_start_matches('/')),
        None => PathBuf::from(pfad),
    };
    if !voll.is_absolute() {
        return Err(format!("Kein Pfad am Mac: {pfad}"));
    }
    if voll.is_dir() {
        Ok(Ziel::Ordner(voll))
    } else if voll.exists() {
        Ok(Ziel::Datei(voll))
    } else {
        Err(format!("{} gibt es gerade nicht", voll.display()))
    }
}

/// Ordner eines Stapels in der Ablage der Scanstation; die Kennung ist hexadezimal.
pub fn stapel_ordner(daten: &Path, kennung: &str) -> Result<PathBuf, String> {
    let gueltig = (6..=40).contains(&kennung.len()) && kennung.chars().all(|z| z.is_ascii_hexdigit());
    if !gueltig {
        return Err(format!("Keine Kennung eines Stapels: {kennung}"));
    }
    let ordner = daten.join("stapel").join(kennung);
    if ordner.is_dir() { Ok(ordner) } else { Err("Den Stapel gibt es in der Ablage nicht mehr".into()) }
}

pub fn zeigen(z: &Ziel) -> Result<(), String> {
    let mut befehl = Command::new("/usr/bin/open");
    match z {
        Ziel::Ordner(p) => befehl.arg(p),
        Ziel::Datei(p) => befehl.arg("-R").arg(p),
        Ziel::Freigabe(a) => befehl.arg(a),
    };
    befehl.spawn().map(|_| ()).map_err(|f| format!("Finder lässt sich nicht öffnen: {f}"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn pfade_werden_zu_zielen() {
        let heim = std::env::temp_dir().join(format!("finder-{}", std::process::id()));
        std::fs::create_dir_all(heim.join("Scans")).unwrap();
        std::fs::write(heim.join("Scans/brief.pdf"), b"%PDF").unwrap();
        assert_eq!(ziel("~/Scans", &heim), Ok(Ziel::Ordner(heim.join("Scans"))));
        assert_eq!(ziel(heim.join("Scans/brief.pdf").to_str().unwrap(), &heim), Ok(Ziel::Datei(heim.join("Scans/brief.pdf"))));
        assert_eq!(ziel("smb://nas.local/scans", &heim), Ok(Ziel::Freigabe("smb://nas.local/scans".into())));
        assert!(ziel("~/fehlt", &heim).is_err());
        assert!(ziel("relativ/pfad", &heim).is_err());
        std::fs::remove_dir_all(&heim).unwrap();
    }

    #[test]
    fn stapel_nur_mit_gueltiger_kennung() {
        let daten = std::env::temp_dir().join(format!("stapel-{}", std::process::id()));
        std::fs::create_dir_all(daten.join("stapel/cebab4755e")).unwrap();
        assert_eq!(stapel_ordner(&daten, "cebab4755e"), Ok(daten.join("stapel/cebab4755e")));
        assert!(stapel_ordner(&daten, "../../etc").is_err());
        assert!(stapel_ordner(&daten, "abcdef12").is_err());
        std::fs::remove_dir_all(&daten).unwrap();
    }
}

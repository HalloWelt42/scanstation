//! Befehle der App sind nur mit ausdrücklicher Berechtigung erreichbar (`capabilities/oberflaeche.json`).

const BEFEHLE: &[&str] = &["darstellung_melden", "finder_zeigen", "stapel_zeigen"];

fn main() {
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(tauri_build::AppManifest::new().commands(BEFEHLE)))
        .expect("Bau der App scheitert");
}

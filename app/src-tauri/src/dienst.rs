//! Der Dienst der Scanstation als Kindprozess der App: starten, auf Antwort warten, beim Beenden sauber anhalten.
//! Läuft am eingestellten Port schon eine Scanstation (etwa über das Stellwerk), nutzt die App sie und startet keine.

use std::fs::{self, File};
use std::io::{Read, Write};
use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};

use crate::einstellung::Einstellung;

const ANTWORT_FRIST: Duration = Duration::from_millis(800);
const ANHALTEN_FRIST: Duration = Duration::from_secs(8);
const NACHFRAGE_ALLE: Duration = Duration::from_millis(200);

/// Antwortet am Port eine Scanstation? Ein anderer Dienst am selben Port zählt nicht.
pub fn antwortet(port: u16) -> bool {
    let ziel = SocketAddr::from(([127, 0, 0, 1], port));
    let Ok(mut s) = TcpStream::connect_timeout(&ziel, ANTWORT_FRIST) else { return false };
    let _ = s.set_read_timeout(Some(ANTWORT_FRIST));
    let _ = s.set_write_timeout(Some(ANTWORT_FRIST));
    if s.write_all(b"GET /api/v1/stand HTTP/1.0\r\nHost: 127.0.0.1\r\nX-Scanstation-App: Scanstation\r\n\r\n").is_err() {
        return false;
    }
    let mut antwort = String::new();
    let _ = s.read_to_string(&mut antwort);
    antwort.starts_with("HTTP/1.1 200") && antwort.contains("\"name\":\"Scanstation\"")
}

/// Nimmt am Port irgendein Programm Verbindungen an?
pub fn belegt(port: u16) -> bool {
    TcpStream::connect_timeout(&SocketAddr::from(([127, 0, 0, 1], port)), ANTWORT_FRIST).is_ok()
}

/// Wie lange ein Port frei werden darf (etwa ein Dienst, der gerade noch herunterfährt).
pub const FREI_FRIST: Duration = Duration::from_secs(4);

/// Was am Port los ist, bevor die App einen Dienst startet.
#[derive(Debug, PartialEq, Eq)]
pub enum Lage {
    Scanstation,
    Frei,
    Fremd,
}

pub fn lage(port: u16, frist: Duration) -> Lage {
    let beginn = Instant::now();
    loop {
        if antwortet(port) {
            return Lage::Scanstation;
        }
        if !belegt(port) {
            return Lage::Frei;
        }
        if beginn.elapsed() > frist {
            return Lage::Fremd;
        }
        thread::sleep(NACHFRAGE_ALLE);
    }
}

/// Hält den Kindprozess, wenn die App ihn gestartet hat.
#[derive(Default)]
pub struct Dienst {
    kind: Mutex<Option<Child>>,
}

pub struct Protokoll(pub PathBuf);

impl Protokoll {
    pub fn im_ordner(ordner: &Path) -> Self {
        Self(ordner.join("dienst.log"))
    }

    /// Letzte Zeilen, für die Meldung, wenn der Dienst nicht anläuft.
    pub fn ende(&self, zeilen: usize) -> String {
        let text = fs::read_to_string(&self.0).unwrap_or_default();
        let alle: Vec<&str> = text.lines().collect();
        alle[alle.len().saturating_sub(zeilen)..].join("\n")
    }
}

impl Dienst {
    /// Startet das gebündelte Programm und wartet, bis es antwortet. Das alte Protokoll bleibt als `dienst.alt.log`.
    pub fn starten(&self, programm: &Path, e: &Einstellung, protokoll: &Protokoll, frist: Duration) -> Result<(), String> {
        if let Some(ordner) = protokoll.0.parent() {
            fs::create_dir_all(ordner).map_err(|f| format!("Ordner der Protokolle fehlt: {f}"))?;
        }
        let _ = fs::rename(&protokoll.0, protokoll.0.with_file_name("dienst.alt.log"));
        let aus = File::create(&protokoll.0).map_err(|f| format!("Protokoll lässt sich nicht anlegen: {f}"))?;
        let fehler = aus.try_clone().map_err(|f| f.to_string())?;
        let mut befehl = Command::new(programm);
        befehl.args(["--host", &e.host, "--port", &e.port.to_string()]).stdin(Stdio::null()).stdout(aus).stderr(fehler);
        if let Some(adresse) = e.adresse_im_netz() {
            befehl.env("SCANSTATION_ADRESSE", adresse);
        }
        let kind = befehl.spawn().map_err(|f| format!("{} startet nicht: {f}", programm.display()))?;
        // Sofort festhalten: wird die App noch während des Starts beendet, hält `beenden` auch diesen Dienst an.
        *self.kind.lock().expect("Dienst gesperrt") = Some(kind);
        let beginn = Instant::now();
        loop {
            if antwortet(e.port) {
                return Ok(());
            }
            {
                let mut gehalten = self.kind.lock().expect("Dienst gesperrt");
                let Some(kind) = gehalten.as_mut() else { return Err("Die App wird beendet".into()) };
                if let Ok(Some(stand)) = kind.try_wait() {
                    gehalten.take();
                    return Err(format!("Der Dienst hat sich beendet ({stand})"));
                }
            }
            if beginn.elapsed() > frist {
                self.beenden();
                return Err(format!("Der Dienst antwortet nach {} s noch nicht", frist.as_secs()));
            }
            thread::sleep(NACHFRAGE_ALLE);
        }
    }

    /// Beim Beenden der App: nur einen selbst gestarteten Dienst anhalten.
    pub fn beenden(&self) {
        if let Some(mut kind) = self.kind.lock().expect("Dienst gesperrt").take() {
            anhalten(&mut kind);
        }
    }
}

/// Erst höflich (SIGTERM, der Dienst schließt laufende Scans und speichert), nach der Frist hart.
fn anhalten(kind: &mut Child) {
    if let Ok(Some(_)) = kind.try_wait() {
        return;
    }
    // SAFETY: kill mit der Kennung des eigenen Kindprozesses, der noch nicht abgeholt ist.
    unsafe {
        libc::kill(kind.id() as libc::pid_t, libc::SIGTERM);
    }
    let beginn = Instant::now();
    while beginn.elapsed() < ANHALTEN_FRIST {
        if let Ok(Some(_)) = kind.try_wait() {
            return;
        }
        thread::sleep(NACHFRAGE_ALLE);
    }
    let _ = kind.kill();
    let _ = kind.wait();
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::net::TcpListener;

    #[test]
    fn ein_fremder_dienst_am_port_ist_keine_scanstation() {
        let horcher = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = horcher.local_addr().unwrap().port();
        thread::spawn(move || {
            if let Ok((mut s, _)) = horcher.accept() {
                let mut puffer = [0u8; 512];
                let _ = s.read(&mut puffer);
                let _ = s.write_all(b"HTTP/1.1 200 OK\r\n\r\n{\"name\":\"Anderes\"}");
            }
        });
        assert!(!antwortet(port));
    }

    #[test]
    fn eine_scanstation_antwortet() {
        let horcher = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = horcher.local_addr().unwrap().port();
        thread::spawn(move || {
            if let Ok((mut s, _)) = horcher.accept() {
                let mut puffer = [0u8; 512];
                let _ = s.read(&mut puffer);
                let _ = s.write_all(b"HTTP/1.1 200 OK\r\ncontent-type: application/json\r\n\r\n{\"name\":\"Scanstation\",\"fassung\":\"v0\"}");
            }
        });
        assert!(antwortet(port));
    }

    #[test]
    fn ein_fremdes_programm_belegt_den_port() {
        let horcher = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = horcher.local_addr().unwrap().port();
        thread::spawn(move || {
            for s in horcher.incoming().flatten() {
                drop(s);
            }
        });
        assert_eq!(lage(port, Duration::from_millis(300)), Lage::Fremd);
    }

    #[test]
    fn ohne_dienst_antwortet_niemand() {
        let port = TcpListener::bind("127.0.0.1:0").unwrap().local_addr().unwrap().port();
        assert!(!antwortet(port));
        assert_eq!(lage(port, Duration::from_millis(300)), Lage::Frei);
    }
}

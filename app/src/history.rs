//! Historial en %APPDATA%\Piano Overlay\history.json (escritura atómica).
use serde::{Deserialize, Serialize};
use std::{fs, path::PathBuf};

#[derive(Serialize, Deserialize, Clone)]
pub struct Event {
    pub t: String,
    pub name: String,
    pub notes: Vec<u8>,
    #[serde(default)]
    pub star: bool,
}

#[derive(Serialize, Deserialize, Clone)]
pub struct Session {
    pub start: String,
    pub events: Vec<Event>,
}

#[derive(Serialize, Deserialize, Default)]
pub struct History {
    pub sessions: Vec<Session>,
}

fn path() -> PathBuf {
    let dir = PathBuf::from(std::env::var("APPDATA").unwrap_or_else(|_| ".".into())).join("Piano Overlay");
    let _ = fs::create_dir_all(&dir);
    dir.join("history.json")
}

impl History {
    pub fn load() -> Self {
        let p = path();
        if !p.exists() {
            // trae el historial de la versión en Python si existe
            if let Ok(home) = std::env::var("USERPROFILE") {
                let old = PathBuf::from(home).join("Documents").join("Piano Overlay").join("history.json");
                let _ = fs::copy(old, &p);
            }
        }
        match fs::read(&p).map(|b| serde_json::from_slice::<History>(&b)) {
            Ok(Ok(h)) => h,
            Ok(Err(_)) => {
                // archivo roto: apartarlo, nunca pisarlo
                let _ = fs::rename(&p, p.with_extension(format!("roto-{}.json", now().0.replace(':', ""))));
                History::default()
            }
            Err(_) => History::default(),
        }
    }

    pub fn save(&self) {
        let p = path();
        let tmp = p.with_extension("tmp");
        if let Ok(b) = serde_json::to_vec_pretty(self) {
            if fs::write(&tmp, b).is_ok() {
                let _ = fs::rename(&tmp, &p);
            }
        }
    }
}

/// (fecha ISO, hora HH:MM:SS) en hora local.
pub fn now() -> (String, String) {
    let mut t: windows_sys::Win32::Foundation::SYSTEMTIME = unsafe { std::mem::zeroed() };
    unsafe { windows_sys::Win32::System::SystemInformation::GetLocalTime(&mut t) };
    let hms = format!("{:02}:{:02}:{:02}", t.wHour, t.wMinute, t.wSecond);
    (format!("{:04}-{:02}-{:02}T{}", t.wYear, t.wMonth, t.wDay, hms), hms)
}

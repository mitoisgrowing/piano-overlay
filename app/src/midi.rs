//! Escucha todas las entradas MIDI y se reconecta sola si enchufas/desenchufas el piano.
use midir::{MidiInput, MidiInputConnection};
use std::{collections::HashMap, sync::{mpsc::Sender, Arc, Mutex}, thread, time::Duration};

#[derive(Default, Clone)]
pub struct Status {
    pub ok: Vec<String>,
    pub busy: Vec<String>,
}

pub fn start(tx: Sender<[u8; 3]>, ctx: eframe::egui::Context) -> Arc<Mutex<Status>> {
    let status = Arc::new(Mutex::new(Status::default()));
    let st = status.clone();
    thread::spawn(move || {
        let mut conns: HashMap<String, MidiInputConnection<()>> = HashMap::new();
        loop {
            let mut s = Status::default();
            if let Ok(scan) = MidiInput::new("piano-overlay-scan") {
                let names: Vec<String> = scan.ports().iter().map(|p| scan.port_name(p).unwrap_or_default()).collect();
                let keys: Vec<String> = names.iter().enumerate().map(|(i, n)| format!("{n}#{i}")).collect();
                conns.retain(|k, _| keys.contains(k));
                for (i, key) in keys.iter().enumerate() {
                    if !conns.contains_key(key) {
                        let Ok(mi) = MidiInput::new("piano-overlay") else { continue };
                        let ports = mi.ports();
                        let Some(port) = ports.get(i) else { continue };
                        let (tx, ctx) = (tx.clone(), ctx.clone());
                        match mi.connect(port, "piano-overlay-in", move |_, m, _| {
                            if m.len() >= 3 {
                                let _ = tx.send([m[0], m[1], m[2]]);
                                ctx.request_repaint();
                            }
                        }, ()) {
                            Ok(c) => { conns.insert(key.clone(), c); }
                            Err(_) => { s.busy.push(names[i].clone()); continue; }
                        }
                    }
                    s.ok.push(names[i].clone());
                }
            }
            *st.lock().unwrap() = s;
            thread::sleep(Duration::from_secs(2));
        }
    });
    status
}

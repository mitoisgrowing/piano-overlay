//! Servidor en la red local: el móvil abre http://<ip-del-pc>:8765 y recibe cada nota al instante (SSE).
use crate::history::History;
use include_dir::{include_dir, Dir};
use std::{
    io::{BufRead, BufReader, Write},
    net::{TcpListener, TcpStream, UdpSocket},
    sync::{mpsc, Arc, Mutex},
    thread,
    time::Duration,
};

pub const PORT: u16 = 8765;
pub static ASSETS: Dir = include_dir!("$CARGO_MANIFEST_DIR/../assets");
const LIVE: &str = include_str!("../web/live.html");
const HISTORY: &str = include_str!("../web/history.html");

#[derive(Default)]
pub struct Hub {
    clients: Mutex<Vec<mpsc::Sender<Arc<str>>>>,
    last: Mutex<Arc<str>>,
}

impl Hub {
    pub fn publish(&self, json: String) {
        let msg: Arc<str> = json.into();
        *self.last.lock().unwrap() = msg.clone();
        self.clients.lock().unwrap().retain(|c| c.send(msg.clone()).is_ok());
    }
}

/// IP del PC en la Wi-Fi (no envía nada: solo elige la interfaz de salida).
pub fn lan_ip() -> String {
    UdpSocket::bind("0.0.0.0:0")
        .and_then(|s| s.connect("8.8.8.8:80").map(|_| s))
        .and_then(|s| s.local_addr())
        .map(|a| a.ip().to_string())
        .unwrap_or_else(|_| "localhost".into())
}

pub fn serve(listener: TcpListener, hub: Arc<Hub>, hist: Arc<Mutex<History>>, url: String) {
    thread::spawn(move || {
        for s in listener.incoming().flatten() {
            let (hub, hist, url) = (hub.clone(), hist.clone(), url.clone());
            thread::spawn(move || {
                let _ = handle(s, &hub, &hist, &url);
            });
        }
    });
}

fn send(s: &mut TcpStream, code: &str, ctype: &str, body: &[u8], cache: bool) -> std::io::Result<()> {
    let cc = if cache { "max-age=86400" } else { "no-store" };
    write!(s, "HTTP/1.1 {code}\r\nContent-Type: {ctype}\r\nContent-Length: {}\r\nCache-Control: {cc}\r\nConnection: close\r\n\r\n", body.len())?;
    s.write_all(body)
}

fn handle(mut s: TcpStream, hub: &Hub, hist: &Mutex<History>, url: &str) -> std::io::Result<()> {
    s.set_nodelay(true)?; // sin esto Windows agrupa paquetes y mete ~40 ms
    s.set_read_timeout(Some(Duration::from_secs(5)))?;
    let mut r = BufReader::new(s.try_clone()?);
    let mut line = String::new();
    let mut first = [0u8; 1];
    let n = s.peek(&mut first)?;
    // el móvil prueba https:// primero: cerrar al instante para que pase a http:// sin esperar
    if n == 1 && first[0] == 0x16 {
        return Ok(());
    }
    r.read_line(&mut line)?;
    loop {
        let mut h = String::new();
        if r.read_line(&mut h)? <= 2 { break; }
    }
    let mut parts = line.split_whitespace();
    let (method, target) = (parts.next().unwrap_or(""), parts.next().unwrap_or("/"));
    let (path, query) = target.split_once('?').unwrap_or((target, ""));
    match (method, path) {
        ("GET", "/") => send(&mut s, "200 OK", "text/html; charset=utf-8", LIVE.as_bytes(), false),
        ("GET", "/history") => send(&mut s, "200 OK", "text/html; charset=utf-8", HISTORY.as_bytes(), false),
        ("GET", "/history.json") => {
            let b = serde_json::to_vec(&*hist.lock().unwrap()).unwrap_or_default();
            send(&mut s, "200 OK", "application/json", &b, false)
        }
        ("GET", "/info") => send(&mut s, "200 OK", "application/json", format!("{{\"url\":\"{url}\"}}").as_bytes(), false),
        ("GET", "/events") => {
            s.set_read_timeout(None)?;
            write!(s, "HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nCache-Control: no-store\r\nConnection: keep-alive\r\n\r\n")?;
            let (tx, rx) = mpsc::channel();
            let first = hub.last.lock().unwrap().clone();
            hub.clients.lock().unwrap().push(tx);
            if !first.is_empty() { write!(s, "data: {first}\n\n")?; }
            loop {
                match rx.recv_timeout(Duration::from_secs(15)) {
                    Ok(m) => write!(s, "data: {m}\n\n")?,
                    Err(mpsc::RecvTimeoutError::Timeout) => write!(s, ": ping\n\n")?,
                    Err(_) => return Ok(()),
                }
                s.flush()?;
            }
        }
        // marcar ★ solo desde el propio PC
        ("POST", "/star") if s.peer_addr()?.ip().is_loopback() => {
            let get = |k: &str| query.split('&').find_map(|p| p.strip_prefix(k)?.strip_prefix('=')?.parse::<usize>().ok());
            let mut h = hist.lock().unwrap();
            if let (Some(si), Some(ei)) = (get("s"), get("e")) {
                if let Some(e) = h.sessions.get_mut(si).and_then(|x| x.events.get_mut(ei)) {
                    e.star = !e.star;
                    h.save();
                    return send(&mut s, "200 OK", "text/plain", b"ok", false);
                }
            }
            send(&mut s, "404 Not Found", "text/plain", b"no", false)
        }
        ("GET", p) if !p.contains("..") => match ASSETS.get_file(&p[1..]) {
            Some(f) => {
                let ct = if p.ends_with(".png") { "image/png" } else { "application/json" };
                send(&mut s, "200 OK", ct, f.contents(), true)
            }
            None => send(&mut s, "404 Not Found", "text/plain", b"no", false),
        },
        _ => send(&mut s, "404 Not Found", "text/plain", b"no", false),
    }
}


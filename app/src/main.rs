#![windows_subsystem = "windows"]
//! Piano Overlay — tu Thomann DP-28 Plus encima de todo, en directo.
mod chord;
mod history;
mod icon;
mod midi;
mod server;

use eframe::egui::{
    self, pos2, vec2, Color32, CursorIcon, FontFamily, FontId, Rect, TextureHandle, TextureOptions,
    ViewportCommand,
};
use history::{Event, History, Session};
use server::Hub;
use std::{
    collections::{BTreeMap, BTreeSet, HashMap},
    sync::{mpsc, Arc, Mutex},
    time::{Duration, Instant},
};

const TOP: f32 = 0.0;
const HIDE_AFTER: Duration = Duration::from_secs(2);
const BUTTONS: [(&str, &str); 7] = [
    ("power", "CERRAR"), ("alpha", "OPACIDAD"), ("names", "Do / C"), ("star", "★"),
    ("hist", "HIST"), ("pin", "FIJO"), ("pedal", "PED"),
];

#[derive(serde::Deserialize)]
struct KeyLay {
    pos: [f32; 2],
    label: [f32; 2],
}

#[derive(serde::Deserialize)]
struct Layout {
    size: [f32; 2],
    keys: HashMap<String, KeyLay>,
    buttons: HashMap<String, [f32; 3]>,
    status: [f32; 2],
    chord: [f32; 2],
}

struct App {
    lay: Layout,
    tex: HashMap<String, TextureHandle>,
    rx: mpsc::Receiver<[u8; 3]>,
    held: BTreeMap<u8, u8>,
    sus: BTreeSet<u8>,
    pedal: bool,
    es: bool,
    always: bool,
    opacity: f32,
    card: Option<[String; 2]>,
    cur: Option<String>,
    cur_since: Instant,
    last_logged: Option<String>,
    hist: Arc<Mutex<History>>,
    session: Option<usize>,
    hub: Arc<Hub>,
    midi: Arc<Mutex<midi::Status>>,
    url: String,
    last_act: Instant,
    last_frame: Instant,
    flash_until: Instant,
    vis: f32,
    passthrough: bool,
    placed: bool,
    was_focused: bool,
}

fn capitalize(s: &str) -> String {
    let mut c = s.chars();
    c.next().map(|f| f.to_uppercase().collect::<String>() + c.as_str()).unwrap_or_default()
}

impl App {
    fn tex(&mut self, ctx: &egui::Context, path: &str) -> Option<TextureHandle> {
        if !self.tex.contains_key(path) {
            // se carga al usarse por primera vez: menos RAM
            let img = image::load_from_memory(server::ASSETS.get_file(path)?.contents()).ok()?.to_rgba8();
            let ci = egui::ColorImage::from_rgba_unmultiplied([img.width() as usize, img.height() as usize], &img);
            self.tex.insert(path.into(), ctx.load_texture(path, ci, TextureOptions::LINEAR));
        }
        self.tex.get(path).cloned()
    }

    fn midi_msg(&mut self, [st, d1, d2]: [u8; 3]) -> bool {
        match st & 0xF0 {
            0x90 if d2 > 0 => {
                self.held.insert(d1, d2);
                self.sus.remove(&d1);
            }
            0x80 | 0x90 => {
                self.held.remove(&d1);
                if self.pedal {
                    self.sus.insert(d1);
                }
            }
            0xB0 if d1 == 64 => {
                self.pedal = d2 >= 64;
                if !self.pedal {
                    self.sus.clear();
                }
            }
            _ => return false,
        }
        true
    }

    fn on_change(&mut self) {
        let notes: Vec<u8> = self.held.keys().copied().collect();
        let ch = chord::detect(&notes);
        if let Some(c) = &ch {
            self.card = Some([c.name.clone(), capitalize(&c.long)]);
        }
        let name = ch.map(|c| c.name);
        if name != self.cur {
            self.cur = name;
            self.cur_since = Instant::now();
        }
        self.publish();
    }

    fn publish(&self) {
        let held: Vec<[u8; 2]> = self.held.iter().map(|(m, v)| [*m, *v]).collect();
        let msg = serde_json::json!({"held": held, "sus": self.sus, "pedal": self.pedal,
            "card": self.card, "es": self.es});
        self.hub.publish(msg.to_string());
    }

    // acorde mantenido ≥0,35 s y distinto del anterior → al historial
    fn check_log(&mut self) {
        if let Some(name) = self.cur.clone() {
            if self.held.len() >= 2 && self.cur_since.elapsed() >= Duration::from_millis(350)
                && self.last_logged.as_ref() != Some(&name)
            {
                self.log(name);
            }
        }
    }

    fn log(&mut self, name: String) {
        let (iso, hms) = history::now();
        let notes = self.held.keys().copied().collect();
        let mut h = self.hist.lock().unwrap();
        let si = *self.session.get_or_insert_with(|| {
            h.sessions.push(Session { start: iso, events: vec![] });
            h.sessions.len() - 1
        });
        let evs = &mut h.sessions[si].events;
        evs.push(Event { t: hms, name: name.clone(), notes, star: false });
        h.save();
        drop(h);
        self.last_logged = Some(name);
        self.publish();
    }

    fn star(&mut self) {
        if let Some(c) = self.cur.clone() {
            if self.held.len() >= 2 && self.last_logged.as_ref() != Some(&c) {
                self.log(c);
            }
        }
        let Some(si) = self.session else { return };
        let mut h = self.hist.lock().unwrap();
        if let Some(e) = h.sessions[si].events.last_mut() {
            e.star = true;
            h.save();
        }
        drop(h);
        self.flash_until = Instant::now() + Duration::from_millis(300);
        self.publish();
    }

    fn input(&mut self, ctx: &egui::Context, k: f32) {
        let (pressed, pos) = ctx.input(|i| (i.pointer.primary_pressed(), i.pointer.interact_pos()));
        let Some(pos) = pos else { return };
        let (x, y) = (pos.x / k, pos.y / k - TOP);
        let hit = BUTTONS.iter().map(|b| b.0).filter(|n| *n != "pedal").find(|n| {
            let [bx, by, r] = self.lay.buttons[*n];
            (x - bx).powi(2) + (y - by).powi(2) <= r * r
        });
        if hit.is_some() {
            ctx.set_cursor_icon(CursorIcon::PointingHand);
        }
        if !pressed {
            return;
        }
        match hit {
            Some("power") => ctx.send_viewport_cmd(ViewportCommand::Close),
            Some("alpha") => self.opacity = if self.opacity > 0.9 { 0.8 } else if self.opacity > 0.7 { 0.6 } else { 1.0 },
            Some("names") => {
                self.es = !self.es;
                self.on_change();
            }
            Some("star") => self.star(),
            Some("hist") => {
                let _ = std::process::Command::new("explorer").arg(format!("http://localhost:{}/history", server::PORT)).spawn();
            }
            Some("pin") => self.always = !self.always,
            _ => ctx.send_viewport_cmd(ViewportCommand::StartDrag),
        }
    }

    fn draw(&mut self, ctx: &egui::Context, k: f32) {
        let a = self.vis * self.opacity;
        let col = |r: u8, g: u8, b: u8| Color32::from_rgba_unmultiplied(r, g, b, (a * 255.0) as u8);
        let tint = Color32::from_white_alpha((a * 255.0) as u8);
        let px = |x: f32, y: f32| pos2(x * k, (y + TOP) * k);
        let uv = Rect::from_min_max(pos2(0.0, 0.0), pos2(1.0, 1.0));
        let p = ctx.layer_painter(egui::LayerId::background());

        if let Some(t) = self.tex(ctx, "base.png") {
            p.image(t.id(), Rect::from_min_size(px(0.0, 0.0), t.size_vec2() * k), uv, tint);
        }
        let mut layers: Vec<(u8, &str)> = self.sus.iter().filter(|m| !self.held.contains_key(m)).map(|&m| (m, "sus")).collect();
        layers.extend(self.held.keys().map(|&m| (m, "dn")));
        for (m, kind) in layers {
            let [x, y] = self.lay.keys[&m.to_string()].pos;
            if let Some(t) = self.tex(ctx, &format!("keys/{kind}_{m}.png")) {
                p.image(t.id(), Rect::from_min_size(px(x, y), t.size_vec2() * k), uv, tint);
            }
        }
        let small = |s: f32| FontId::new(s * k, FontFamily::Proportional);
        for &m in self.held.keys() {
            let [x, y] = self.lay.keys[&m.to_string()].label;
            let c = if chord::is_black(m) { col(232, 232, 232) } else { col(27, 27, 27) };
            p.text(px(x, y), egui::Align2::CENTER_CENTER, chord::note_name(m, self.es), small(9.5), c);
        }

        // botonera: rótulos y luces de estado
        let flash = Instant::now() < self.flash_until;
        for (key, lbl) in BUTTONS {
            let [x, y, r] = self.lay.buttons[key];
            p.text(px(x, y + r + 6.0), egui::Align2::CENTER_CENTER, lbl, small(8.0), col(150, 150, 150));
            let on = match key { "pin" => self.always, "pedal" => self.pedal, "star" => flash, _ => false };
            if on {
                p.circle_filled(px(x, y), r * 0.38 * k, col(233, 246, 255));
            }
        }
        let st = self.midi.lock().unwrap().clone();
        let (txt, c) = if !st.ok.is_empty() {
            (format!("● {}", st.ok.join(", ")), col(95, 211, 138))
        } else if !st.busy.is_empty() {
            ("MIDI ocupado: cierra el DAW".into(), col(224, 160, 80))
        } else {
            ("conecta el piano por USB".into(), col(130, 130, 130))
        };
        let [sx, sy] = self.lay.status;
        p.text(px(sx, sy - 6.0), egui::Align2::RIGHT_CENTER, txt, small(8.5), c);
        p.text(px(sx, sy + 7.0), egui::Align2::RIGHT_CENTER, format!("móvil: {}", self.url), small(8.5), col(120, 132, 142));

        // acorde escrito en el panel, entre la botonera y el logo: abreviatura y debajo el nombre
        if let Some([name, long]) = &self.card {
            let [cx, cy] = self.lay.chord;
            p.text(px(cx, cy - 8.0), egui::Align2::CENTER_CENTER, name,
                   FontId::new(25.0 * k, FontFamily::Name("sb".into())), col(244, 247, 250));
            p.text(px(cx, cy + 14.0), egui::Align2::CENTER_CENTER, long, small(11.5), col(150, 160, 168));
        }
    }
}

impl eframe::App for App {
    fn clear_color(&self, _: &egui::Visuals) -> [f32; 4] {
        [0.0; 4]
    }

    fn update(&mut self, ctx: &egui::Context, _: &mut eframe::Frame) {
        let k = 1.0 / ctx.pixels_per_point();
        let (w, h) = (self.lay.size[0], self.lay.size[1] + TOP);
        if !self.placed {
            if let Some(ms) = ctx.input(|i| i.viewport().monitor_size) {
                self.placed = true;
                ctx.send_viewport_cmd(ViewportCommand::InnerSize(vec2(w * k, h * k)));
                ctx.send_viewport_cmd(ViewportCommand::OuterPosition(pos2((ms.x - w * k) / 2.0, ms.y - h * k - 56.0)));
            }
        }
        let mut changed = false;
        while let Ok(m) = self.rx.try_recv() {
            changed |= self.midi_msg(m);
        }
        if changed {
            self.on_change();
        }
        let now = Instant::now();
        let (hover, focused) = ctx.input(|i| (i.pointer.has_pointer(), i.viewport().focused.unwrap_or(false)));
        let gained_focus = focused && !self.was_focused; // clic en el icono de la barra de tareas → aparece
        self.was_focused = focused;
        let busy = self.always || changed || gained_focus || !self.held.is_empty() || !self.sus.is_empty()
            || self.pedal || (self.vis > 0.0 && hover);
        if busy {
            self.last_act = now;
        }
        let dt = (now - self.last_frame).as_secs_f32().min(0.1);
        self.last_frame = now;
        self.vis = if now.saturating_duration_since(self.last_act) < HIDE_AFTER { 1.0 } else { (self.vis - dt * 5.0).max(0.0) };
        // oculto = transparente y sin capturar el ratón (no roba el foco a tu DAW)
        let pt = self.vis == 0.0;
        if pt != self.passthrough {
            self.passthrough = pt;
            ctx.send_viewport_cmd(ViewportCommand::MousePassthrough(pt));
        }
        self.check_log();
        if self.vis > 0.0 {
            self.draw(ctx, k);
            self.input(ctx, k);
            ctx.request_repaint_after(Duration::from_millis(if self.vis < 1.0 { 16 } else { 100 }));
        }
    }
}

fn fonts(ctx: &egui::Context) {
    let mut f = egui::FontDefinitions::default();
    for (name, file) in [("segoe", "segoeui.ttf"), ("segoe_sb", "seguisb.ttf")] {
        if let Ok(b) = std::fs::read(format!("C:\\Windows\\Fonts\\{file}")) {
            f.font_data.insert(name.into(), egui::FontData::from_owned(b).into());
        }
    }
    let mut prop = f.families[&FontFamily::Proportional].clone();
    if f.font_data.contains_key("segoe") {
        prop.insert(0, "segoe".into());
    }
    let mut sb = prop.clone();
    if f.font_data.contains_key("segoe_sb") {
        sb.insert(0, "segoe_sb".into());
    }
    f.families.insert(FontFamily::Proportional, prop);
    f.families.insert(FontFamily::Name("sb".into()), sb);
    ctx.set_fonts(f);
}

fn main() -> eframe::Result {
    // el puerto hace de candado: si ya hay una abierta, no abrimos otra
    let Ok(listener) = std::net::TcpListener::bind(("0.0.0.0", server::PORT)) else { return Ok(()) };
    let hist = Arc::new(Mutex::new(History::load()));
    let hub = Arc::new(Hub::default());
    let url = format!("http://{}:{}", server::lan_ip(), server::PORT);
    server::serve(listener, hub.clone(), hist.clone(), url.clone());
    let lay: Layout = serde_json::from_slice(server::ASSETS.get_file("layout.json").expect("layout").contents()).expect("layout");
    let viewport = egui::ViewportBuilder::default()
        .with_title("Piano Overlay")
        .with_inner_size(vec2(lay.size[0], lay.size[1] + TOP))
        .with_decorations(false)
        .with_transparent(true)
        .with_always_on_top()
        .with_resizable(false)
        .with_icon(egui::IconData { rgba: icon::rgba(64), width: 64, height: 64 });
    let opts = eframe::NativeOptions { viewport, renderer: eframe::Renderer::Glow, ..Default::default() };
    eframe::run_native("Piano Overlay", opts, Box::new(move |cc| {
        fonts(&cc.egui_ctx);
        let (tx, rx) = mpsc::channel();
        if std::env::args().any(|a| a == "--demo") {
            // toca una progresión sola, para probar sin piano
            let (tx, ctx) = (tx.clone(), cc.egui_ctx.clone());
            std::thread::spawn(move || loop {
                for ch in [[45u8, 57, 60, 64, 67], [41, 57, 60, 64, 69], [40, 55, 60, 64, 72], [43, 59, 62, 64, 67]] {
                    for n in ch { let _ = tx.send([0x90, n, 90]); }
                    ctx.request_repaint();
                    std::thread::sleep(Duration::from_millis(1600));
                    for n in ch { let _ = tx.send([0x80, n, 0]); }
                    ctx.request_repaint();
                    std::thread::sleep(Duration::from_millis(150));
                }
            });
        }
        let midi = midi::start(tx, cc.egui_ctx.clone());
        let now = Instant::now();
        Ok(Box::new(App {
            lay, tex: HashMap::new(), rx, held: BTreeMap::new(), sus: BTreeSet::new(), pedal: false,
            es: true, always: false, opacity: 1.0, card: None,
            cur: None, cur_since: now, last_logged: None, hist, session: None, hub, midi, url,
            last_act: now + Duration::from_secs(2), last_frame: now, flash_until: now,
            vis: 1.0, passthrough: false, placed: false, was_focused: false,
        }))
    }))
}

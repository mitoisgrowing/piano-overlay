//! Icono dibujado por código (lo usan build.rs para el .ico y main.rs para la ventana).
#![allow(dead_code)]

fn shape(u: f32, v: f32) -> [f32; 4] {
    // cuadrado redondeado
    let (m, r) = (0.04, 0.2);
    let dx = (u - 0.5).abs() - (0.5 - m - r);
    let dy = (v - 0.5).abs() - (0.5 - m - r);
    let d = (dx.max(0.0).powi(2) + dy.max(0.0).powi(2)).sqrt() + dx.max(dy).min(0.0);
    if d > r {
        return [0.0; 4];
    }
    let g = 0.11 - 0.05 * v;
    let mut c = [g, g * 1.05, g * 1.15, 1.0];
    // tres luces redondas como la botonera del DP-28
    for x in [0.30, 0.43, 0.56] {
        let rr = ((u - x).powi(2) + (v - 0.25).powi(2)).sqrt();
        if (rr - 0.037).abs() < 0.011 {
            c = [0.91, 0.96, 1.0, 1.0];
        }
    }
    // teclas
    if (0.40..0.84).contains(&v) && (0.14..0.86).contains(&u) {
        let k = ((u - 0.14) / 0.18) as i32;
        let local = (u - 0.14) - k as f32 * 0.18;
        if local > 0.012 {
            c = if k == 2 { [0.33, 0.78, 1.0, 1.0] } else { [0.95, 0.93, 0.89, 1.0] };
        }
        for b in 1..4 {
            let bx = 0.14 + 0.18 * b as f32;
            if (u - bx).abs() < 0.045 && v < 0.65 {
                c = [0.06, 0.06, 0.07, 1.0];
            }
        }
    }
    c
}

/// RGBA de `size`×`size` con antialias 4×4.
pub fn rgba(size: u32) -> Vec<u8> {
    let mut out = Vec::with_capacity((size * size * 4) as usize);
    for y in 0..size {
        for x in 0..size {
            let mut acc = [0.0f32; 4];
            for sy in 0..4 {
                for sx in 0..4 {
                    let u = (x as f32 + (sx as f32 + 0.5) / 4.0) / size as f32;
                    let v = (y as f32 + (sy as f32 + 0.5) / 4.0) / size as f32;
                    let c = shape(u, v);
                    for i in 0..3 {
                        acc[i] += c[i] * c[3];
                    }
                    acc[3] += c[3];
                }
            }
            let a = acc[3] / 16.0;
            for i in 0..3 {
                out.push(if acc[3] > 0.0 { (acc[i] / acc[3] * 255.0) as u8 } else { 0 });
            }
            out.push((a * 255.0) as u8);
        }
    }
    out
}

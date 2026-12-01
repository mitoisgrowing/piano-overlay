//! Nombre del acorde a partir de las notas mantenidas.

pub const EN: [&str; 12] = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"];
pub const ES: [&str; 12] = ["Do", "Re♭", "Re", "Mi♭", "Mi", "Fa", "Fa♯", "Sol", "La♭", "La", "Si♭", "Si"];
const INTERVALS: [&str; 12] = [
    "unísono", "2ª menor", "2ª mayor", "3ª menor", "3ª mayor", "4ª justa",
    "tritono", "5ª justa", "6ª menor", "6ª mayor", "7ª menor", "7ª mayor",
];
// (sufijo, intervalos, nombre) — el orden desempata cuando dos lecturas valen igual
const CHORDS: &[(&str, &[u8], &str)] = &[
    ("", &[0, 4, 7], "mayor"), ("m", &[0, 3, 7], "menor"), ("5", &[0, 7], "quinta (power)"),
    ("dim", &[0, 3, 6], "disminuido"), ("aug", &[0, 4, 8], "aumentado"),
    ("sus4", &[0, 5, 7], "sus4"), ("sus2", &[0, 2, 7], "sus2"),
    ("7", &[0, 4, 7, 10], "séptima"), ("maj7", &[0, 4, 7, 11], "séptima mayor"),
    ("m7", &[0, 3, 7, 10], "menor séptima"), ("m7b5", &[0, 3, 6, 10], "semidisminuido"),
    ("dim7", &[0, 3, 6, 9], "disminuido séptima"), ("mMaj7", &[0, 3, 7, 11], "menor séptima mayor"),
    ("6", &[0, 4, 7, 9], "sexta"), ("m6", &[0, 3, 7, 9], "menor sexta"),
    ("add9", &[0, 2, 4, 7], "add9"), ("madd9", &[0, 2, 3, 7], "menor add9"),
    ("7sus4", &[0, 5, 7, 10], "séptima sus4"), ("maj7#11", &[0, 4, 6, 7, 11], "séptima mayor ♯11"),
    ("9", &[0, 2, 4, 7, 10], "novena"), ("maj9", &[0, 2, 4, 7, 11], "novena mayor"),
    ("m9", &[0, 2, 3, 7, 10], "menor novena"), ("6/9", &[0, 2, 4, 7, 9], "seis nueve"),
    ("7b9", &[0, 1, 4, 7, 10], "séptima ♭9"), ("7#9", &[0, 3, 4, 7, 10], "séptima ♯9"),
    ("11", &[0, 2, 4, 5, 7, 10], "oncena"), ("m11", &[0, 2, 3, 5, 7, 10], "menor oncena"),
    ("13", &[0, 2, 4, 7, 9, 10], "trecena"), ("maj13", &[0, 2, 4, 7, 9, 11], "trecena mayor"),
];

pub fn is_black(m: u8) -> bool {
    matches!(m % 12, 1 | 3 | 6 | 8 | 10)
}

pub fn note_name(m: u8, es: bool) -> &'static str {
    if es { ES[(m % 12) as usize] } else { EN[(m % 12) as usize] }
}

pub struct Chord {
    pub name: String,
    pub long: String,
}

fn bits(iv: &[u8]) -> u16 {
    iv.iter().fold(0, |a, &x| a | 1 << x)
}

pub fn detect(notes: &[u8]) -> Option<Chord> {
    let bass = (*notes.iter().min()? % 12) as usize;
    let pcs: u16 = notes.iter().fold(0, |a, &n| a | 1 << (n % 12));
    if pcs.count_ones() == 1 {
        return Some(Chord { name: EN[bass].into(), long: format!("nota {}", ES[bass]) });
    }
    if pcs.count_ones() == 2 {
        let other = (0..12).find(|&p| p != bass && pcs >> p & 1 == 1)?;
        let iv = (other + 12 - bass) % 12;
        if iv != 5 && iv != 7 {  // quinta/cuarta → power chord por las plantillas
            return Some(Chord { name: format!("{}–{}", EN[bass], EN[other]), long: INTERVALS[iv].into() });
        }
    }
    // (penalización, root, índice de plantilla, notas extra)
    let mut best: Option<(f32, usize, usize, u16)> = None;
    for root in (0..12).filter(|&r| pcs >> r & 1 == 1) {
        let iv: u16 = (0..12).filter(|&p| pcs >> p & 1 == 1).fold(0, |a, p| a | 1 << ((p + 12 - root) % 12));
        for (rank, (_, tpl, _)) in CHORDS.iter().enumerate() {
            let t = bits(tpl);
            let pen = if root != bass { 10.0 } else { 0.0 } + rank as f32 * 0.01;
            let cand = if iv == t {
                (pen, 0)
            } else if iv & 1 << 7 == 0 && iv | 1 << 7 == t && t & (1 << 10 | 1 << 11) != 0 {
                (pen + 3.0, 0) // cuatriada sin 5ª
            } else if tpl.len() >= 3 && iv & t == t {
                let extra = iv & !t;
                (pen + 50.0 + 5.0 * extra.count_ones() as f32, extra)
            } else {
                continue;
            };
            if best.map_or(true, |b| cand.0 < b.0) {
                best = Some((cand.0, root, rank, cand.1));
            }
        }
    }
    let Some((_, root, rank, extra)) = best else {
        return Some(Chord { name: "?".into(), long: "sin nombre claro".into() });
    };
    let (suf, _, es) = CHORDS[rank];
    let mut name = format!("{}{}", EN[root], suf);
    let mut long = format!("{} {}", ES[root], es);
    if extra != 0 {
        let ex: Vec<&str> = (0..12).filter(|e| extra >> e & 1 == 1).map(|e| EN[(root + e) % 12]).collect();
        name += &format!("(+{})", ex.join(","));
    }
    if root != bass {
        name += &format!("/{}", EN[bass]);
        long += &format!(", bajo en {}", ES[bass]);
    }
    Some(Chord { name, long })
}

#[cfg(test)]
mod tests {
    #[test]
    fn acordes() {
        let cases: &[(&[u8], &str)] = &[
            (&[60, 64, 67], "C"), (&[64, 67, 72], "C/E"), (&[57, 60, 64, 67], "Am7"), (&[60, 64, 67, 69], "C6"),
            (&[60, 64, 70], "C7"), (&[59, 62, 65, 69], "Bm7b5"), (&[60, 64, 69], "Am/C"), (&[60, 67], "C5"),
            (&[60, 64], "C–E"), (&[48, 55, 62, 64, 71], "Cmaj9"), (&[55, 59, 62, 64], "G6"),
            (&[50, 53, 57, 60], "Dm7"), (&[52, 55, 60], "C/E"), (&[60, 63, 66, 69], "Cdim7"),
        ];
        for (n, want) in cases {
            assert_eq!(super::detect(n).unwrap().name, *want, "{n:?}");
        }
    }
}

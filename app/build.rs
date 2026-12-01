#[path = "src/icon.rs"]
mod icon;
use image::codecs::ico::{IcoEncoder, IcoFrame};

fn main() {
    let ico = format!("{}/app.ico", std::env::var("OUT_DIR").unwrap());
    let frames: Vec<IcoFrame> = [16, 24, 32, 48, 64, 128, 256]
        .iter()
        .map(|&s| IcoFrame::as_png(&icon::rgba(s), s, s, image::ExtendedColorType::Rgba8).unwrap())
        .collect();
    IcoEncoder::new(std::fs::File::create(&ico).unwrap()).encode_images(&frames).unwrap();
    let mut res = winresource::WindowsResource::new();
    res.set_icon(&ico);
    res.set("ProductName", "Piano Overlay");
    res.set("FileDescription", "Piano Overlay");
    res.compile().unwrap();
    println!("cargo:rerun-if-changed=src/icon.rs");
    println!("cargo:rerun-if-changed=../assets");
}

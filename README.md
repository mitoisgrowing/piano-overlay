# Piano Overlay

App de Windows en Rust que lee el MIDI de un piano digital y dibuja las teclas en 3D encima de todo, con el acorde escrito (abreviatura y nombre completo).

- Aparece al tocar y se oculta 2 s después de soltar: transparente y sin capturar el ratón.
- Clic en su icono de la barra de tareas para que aparezca.
- Vista en el móvil: en la misma Wi-Fi, abre `http://<ip-del-pc>:8765` (la URL sale bajo el logo; en el historial hay un QR).
- Modelado para un Thomann DP-28 Plus («USB Piano»), pero lee cualquier entrada MIDI.

## Compilar

```
cd app
cargo build --release
```

El ejecutable queda en `app/target/release/piano-overlay.exe`, con el icono y las imágenes de `assets/` incrustadas.

## Modelo 3D

`build_model.py` modela el piano y renderiza las capas del overlay en `assets/`:

```
blender -b -P build_model.py
```

## Licencia

MIT

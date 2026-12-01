"""Piano Overlay — imita el Thomann DP-28 Plus, siempre encima de todo.
Lee el MIDI del piano (winmm por ctypes, sin dependencias), pinta las teclas que mantienes,
nombra el acorde y guarda cada acorde en history.json (historial visual con ★).

  pythonw piano_overlay.py         normal
  python  piano_overlay.py --demo  sin piano (toca una progresión sola)
  python  piano_overlay.py --test  autocomprobación de la detección de acordes
"""
import ctypes, ctypes.wintypes as wt, json, os, queue, sys, threading, time
import tkinter as tk
from datetime import datetime

HERE = os.path.dirname(os.path.abspath(__file__))
HISTORY = os.path.join(HERE, "history.json")

# ---------------------------------------------------------------- teoría
EN = ["C", "Db", "D", "Eb", "E", "F", "F#", "G", "Ab", "A", "Bb", "B"]
ES = ["Do", "Re♭", "Re", "Mi♭", "Mi", "Fa", "Fa♯", "Sol", "La♭", "La", "Si♭", "Si"]
INTERVALS = ["unísono", "2ª menor", "2ª mayor", "3ª menor", "3ª mayor", "4ª justa",
             "tritono", "5ª justa", "6ª menor", "6ª mayor", "7ª menor", "7ª mayor"]
# (sufijo, intervalos, nombre) — el orden desempata cuando dos lecturas valen igual
CHORDS = [(s, frozenset(i), n) for s, i, n in [
    ("", {0, 4, 7}, "mayor"), ("m", {0, 3, 7}, "menor"), ("5", {0, 7}, "quinta (power)"),
    ("dim", {0, 3, 6}, "disminuido"), ("aug", {0, 4, 8}, "aumentado"),
    ("sus4", {0, 5, 7}, "sus4"), ("sus2", {0, 2, 7}, "sus2"),
    ("7", {0, 4, 7, 10}, "séptima"), ("maj7", {0, 4, 7, 11}, "séptima mayor"),
    ("m7", {0, 3, 7, 10}, "menor séptima"), ("m7b5", {0, 3, 6, 10}, "semidisminuido"),
    ("dim7", {0, 3, 6, 9}, "disminuido séptima"), ("mMaj7", {0, 3, 7, 11}, "menor séptima mayor"),
    ("6", {0, 4, 7, 9}, "sexta"), ("m6", {0, 3, 7, 9}, "menor sexta"),
    ("add9", {0, 2, 4, 7}, "add9"), ("madd9", {0, 2, 3, 7}, "menor add9"),
    ("7sus4", {0, 5, 7, 10}, "séptima sus4"), ("maj7#11", {0, 4, 6, 7, 11}, "séptima mayor ♯11"),
    ("9", {0, 2, 4, 7, 10}, "novena"), ("maj9", {0, 2, 4, 7, 11}, "novena mayor"),
    ("m9", {0, 2, 3, 7, 10}, "menor novena"), ("6/9", {0, 2, 4, 7, 9}, "seis nueve"),
    ("7b9", {0, 1, 4, 7, 10}, "séptima ♭9"), ("7#9", {0, 3, 4, 7, 10}, "séptima ♯9"),
    ("11", {0, 2, 4, 5, 7, 10}, "oncena"), ("m11", {0, 2, 3, 5, 7, 10}, "menor oncena"),
    ("13", {0, 2, 4, 7, 9, 10}, "trecena"), ("maj13", {0, 2, 4, 7, 9, 11}, "trecena mayor"),
]]


def is_black(m):
    return m % 12 in (1, 3, 6, 8, 10)


def note_name(m, es=False):
    return (ES if es else EN)[m % 12]


def detect(notes):
    """notes: notas MIDI mantenidas -> {name, long, root} o None."""
    if not notes:
        return None
    notes = sorted(notes)
    pcs = {n % 12 for n in notes}
    bass = notes[0] % 12
    if len(pcs) == 1:
        return {"name": EN[bass], "long": f"nota {ES[bass]}", "root": bass}
    if len(pcs) == 2:
        iv = ((pcs - {bass}).pop() - bass) % 12
        if iv not in (5, 7):  # quinta/cuarta → power chord por las plantillas
            other = (pcs - {bass}).pop()
            return {"name": f"{EN[bass]}–{EN[other]}", "long": INTERVALS[iv], "root": bass}
    best = None  # (penalización, root, sufijo, nombre, extras)
    for root in pcs:
        iv = frozenset((p - root) % 12 for p in pcs)
        for rank, (suf, tpl, es_) in enumerate(CHORDS):
            pen = (root != bass) * 10 + rank * 0.01
            if iv == tpl:
                cand = (pen, root, suf, es_, ())
            elif 7 not in iv and iv | {7} == tpl and tpl & {10, 11}:  # cuatriada sin 5ª
                cand = (pen + 3, root, suf, es_, ())
            elif len(tpl) >= 3 and tpl < iv:  # contiene la plantilla + notas extra
                extra = tuple(sorted(iv - tpl))
                cand = (pen + 50 + 5 * len(extra), root, suf, es_, extra)
            else:
                continue
            if best is None or cand[0] < best[0]:
                best = cand
    if best is None:
        return {"name": "?", "long": "sin nombre claro", "root": bass}
    _, root, suf, es_, extra = best
    name = EN[root] + suf
    long = f"{ES[root]} {es_}"
    if extra:
        name += "(+" + ",".join(EN[(root + e) % 12] for e in extra) + ")"
    if root != bass:
        name += "/" + EN[bass]
        long += f", bajo en {ES[bass]}"
    return {"name": name, "long": long, "root": root}


def self_test():
    cases = {(60, 64, 67): "C", (64, 67, 72): "C/E", (57, 60, 64, 67): "Am7", (60, 64, 67, 69): "C6",
             (60, 64, 70): "C7", (59, 62, 65, 69): "Bm7b5", (60, 64, 69): "Am/C", (60, 67): "C5",
             (60, 64): "C–E", (48, 55, 62, 64, 71): "Cmaj9", (55, 59, 62, 64): "G6",
             (50, 53, 57, 60): "Dm7", (52, 55, 60): "C/E", (60, 63, 66, 69): "Cdim7"}
    for notes, want in cases.items():
        got = detect(notes)["name"]
        assert got == want, f"{notes}: {got} != {want}"
    print(f"ok — {len(cases)} acordes")


# ---------------------------------------------------------------- historial
def load_history():
    if not os.path.exists(HISTORY):
        return {"sessions": []}
    try:
        with open(HISTORY, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):  # no perder un archivo roto: apartarlo
        os.replace(HISTORY, HISTORY + f".roto-{int(time.time())}")
        return {"sessions": []}


def save_history(h):
    tmp = HISTORY + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(h, f, ensure_ascii=False, indent=1)
    os.replace(tmp, HISTORY)


# ---------------------------------------------------------------- MIDI (winmm)
winmm = ctypes.WinDLL("winmm")
MidiInProc = ctypes.WINFUNCTYPE(None, wt.HANDLE, wt.UINT, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_size_t)


class MIDIINCAPSW(ctypes.Structure):
    _fields_ = [("wMid", wt.WORD), ("wPid", wt.WORD), ("vDriverVersion", wt.UINT),
                ("szPname", wt.WCHAR * 32), ("dwSupport", wt.DWORD)]


winmm.midiInOpen.argtypes = [ctypes.POINTER(wt.HANDLE), wt.UINT, MidiInProc, ctypes.c_size_t, wt.DWORD]
winmm.midiInGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.POINTER(MIDIINCAPSW), wt.UINT]
for fn in ("midiInStart", "midiInStop", "midiInReset", "midiInClose"):
    getattr(winmm, fn).argtypes = [wt.HANDLE]
MIM_DATA, CALLBACK_FUNCTION = 0x3C3, 0x30000


def dev_name(i):
    caps = MIDIINCAPSW()
    winmm.midiInGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps))
    return caps.szPname


# ---------------------------------------------------------------- dibujo
KEY = "#010203"  # color transparente (esquinas redondeadas)
BODY, BODY_HI = "#141414", "#262626"
WHITE, WHITE_EDGE, WHITE_LIP = "#f3efe6", "#a9a397", "#d9d3c6"
BLACK = "#161616"
ACC, GLOW, GOLD = "#53c8ff", "#e9f6ff", "#ffcf5a"


def mix(a, b, t):
    a, b = [int(a[i:i + 2], 16) for i in (1, 3, 5)], [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def round_rect(c, x0, y0, x1, y1, r, **kw):
    p = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1,
         x0 + r, y1, x0, y1, x0, y1 - r, x0, y0 + r, x0, y0]
    return c.create_polygon(p, smooth=True, **kw)


def draw_keyboard(c, x, y, w, h, lo, hi, tags=()):
    """Teclado lo..hi; devuelve ({midi: rect_id}, ancho tecla blanca, alto tecla negra)."""
    whites = sum(1 for m in range(lo, hi + 1) if not is_black(m))
    ww, bh = w / whites, h * 0.62
    keys, blacks, i = {}, {}, 0
    for m in range(lo, hi + 1):
        if is_black(m):
            blacks[m] = x + i * ww
        else:
            keys[m] = c.create_rectangle(x + i * ww, y, x + (i + 1) * ww, y + h,
                                         fill=WHITE, outline=WHITE_EDGE, tags=tags)
            i += 1
    bw = ww * 0.62
    for m, bx in blacks.items():
        keys[m] = c.create_rectangle(bx - bw / 2, y, bx + bw / 2, y + bh, fill=BLACK, outline="#000", tags=tags)
    return keys, ww, bh


def key_fill(m, vel, sustained=False):
    if is_black(m):
        return mix(BLACK, ACC, 0.25) if sustained else mix(BLACK, ACC, 0.55 + 0.4 * vel / 127)
    return mix(WHITE, ACC, 0.2) if sustained else mix(WHITE, ACC, 0.45 + 0.5 * vel / 127)


# ---------------------------------------------------------------- app
class App:
    ACTIONS = {"power": "quit", "alpha": "cycle_alpha", "names": "toggle_names", "star": "star",
               "hist": "open_history", "pin": "toggle_always", "pedal": None}
    LABELS = {"power": "CERRAR", "alpha": "OPACIDAD", "names": "Do / C", "star": "★",
              "hist": "HIST", "pin": "FIJO", "pedal": "PED"}

    def __init__(s, demo=False):
        s.q = queue.Queue()
        s.held, s.sus, s.pedal = {}, set(), False
        s.es, s.always, s.alpha = True, False, 1.0
        s.visible, s.hover, s.fading, s.shown = True, False, False, set()
        s.last_act = time.time() + 2  # al arrancar se ve unos segundos
        s.hist = load_history()
        s.session = {"start": datetime.now().isoformat(timespec="seconds"), "events": []}
        s.cur, s.cur_since, s.last_logged = None, 0.0, None
        s.handles, s.ndev, s._last_scan = {}, -1, 0.0
        s._cb = MidiInProc(s._on_midi)  # referencia viva: si se recolecta, winmm crashea
        s.hw = None
        s.solo_star = False
        s.A = os.path.join(HERE, "assets")
        if not os.path.exists(os.path.join(s.A, "layout.json")):
            sys.exit("Faltan los renders: ejecuta  blender -b -P build_model.py")
        with open(os.path.join(s.A, "layout.json")) as f:
            s.lay = json.load(f)
        s.W, s.H = s.lay["size"]
        T = s.TOP = 76  # franja transparente arriba para la tarjeta del acorde
        for k in s.lay["keys"].values():
            k["pos"][1] += T; k["label"][1] += T
        for b in s.lay["buttons"].values():
            b[1] += T
        s.lay["status"][1] += T
        s.H += T
        s.card, s.recent_text = None, ""

        r = s.root = tk.Tk()
        r.title("Piano Overlay")
        r.overrideredirect(True)
        r.attributes("-topmost", True, "-alpha", s.alpha, "-transparentcolor", KEY)
        sw, sh = r.winfo_screenwidth(), r.winfo_screenheight()
        r.geometry(f"{s.W}x{s.H}+{(sw - s.W) // 2}+{sh - s.H - 60}")
        c = s.c = tk.Canvas(r, width=s.W, height=s.H, bg=KEY, highlightthickness=0)
        c.pack()
        s.build()
        c.bind("<ButtonPress-1>", s.drag_start)
        c.bind("<B1-Motion>", s.drag_move)
        c.bind("<Motion>", lambda e: c.config(cursor="hand2" if s.hit(e) else ""))
        r.bind("<Escape>", lambda e: s.quit())
        if demo:
            threading.Thread(target=s.demo, daemon=True).start()
        s.tick()

    # ---- el piano es el render 3D de Blender; las teclas pulsadas son recortes iluminados encima
    def build(s):
        c, A, lay = s.c, s.A, s.lay
        s.img = {"base": tk.PhotoImage(file=os.path.join(A, "base.png"))}
        c.create_image(0, s.TOP, image=s.img["base"], anchor="nw")
        s.keyimg = {}  # se cargan al pulsar cada tecla por primera vez (menos RAM)
        s.labels = {m: c.create_text(*lay["keys"][str(m)]["label"], text="", font=("Segoe UI", 7, "bold"),
                                     fill="#1b1b1b" if not is_black(m) else "#e8e8e8", state="hidden")
                    for m in range(21, 109)}
        s.leds = {}
        for k, lbl in s.LABELS.items():
            x, y, r = lay["buttons"][k]
            c.create_text(x, y + r + 5, text=lbl, fill="#9a9a9a", font=("Segoe UI", 6))
            s.leds[k] = c.create_oval(x - r * 0.35, y - r * 0.35, x + r * 0.35, y + r * 0.35,
                                      fill=GLOW, outline="", state="hidden")
        s.t_status = c.create_text(*lay["status"], text="buscando MIDI…", fill="#888", font=("Segoe UI", 7))
        s.light("pin", s.always)
        s.root.bind("<Enter>", lambda e: setattr(s, "hover", True))
        s.root.bind("<Leave>", lambda e: setattr(s, "hover", False))

    def key_item(s, kind, m):
        it = s.keyimg.get((kind, m))
        if it is None:
            im = s.img[kind + str(m)] = tk.PhotoImage(file=os.path.join(s.A, "keys", f"{kind}_{m}.png"))
            it = s.keyimg[kind, m] = s.c.create_image(*s.lay["keys"][str(m)]["pos"], image=im, anchor="nw", state="hidden")
            s.c.tag_raise(s.labels[m])
        return it

    def hit(s, e):
        for k, (x, y, r) in s.lay["buttons"].items():
            if k in s.ACTIONS and (e.x - x) ** 2 + (e.y - y) ** 2 <= r * r and s.ACTIONS[k]:
                return k
        return None

    def light(s, key, on):
        s.c.itemconfig(s.leds[key], state="normal" if on else "hidden")

    def flash(s, key):
        s.light(key, True)
        s.root.after(250, lambda: s.light(key, key == "pin" and s.always))

    # ---- ventana
    def drag_start(s, e):
        k = s.hit(e)
        s._drag = None if k else (e.x_root - s.root.winfo_x(), e.y_root - s.root.winfo_y())
        if k:
            getattr(s, s.ACTIONS[k])()

    def drag_move(s, e):
        if getattr(s, "_drag", None):
            s.root.geometry(f"+{e.x_root - s._drag[0]}+{e.y_root - s._drag[1]}")

    def cycle_alpha(s):
        s.alpha = {1.0: 0.85, 0.85: 0.65, 0.65: 1.0}.get(s.alpha, 1.0)
        s.root.attributes("-alpha", s.alpha)

    def toggle_names(s):
        s.es = not s.es
        s.redraw()

    def toggle_always(s):
        s.always = not s.always
        s.light("pin", s.always)

    # ---- aparece al tocar, se va 2 s después de soltar (fuera de pantalla: no roba el foco)
    def show(s):
        s.last_act, s.fading = time.time(), False
        if not s.visible:
            s.visible = True
            s.root.geometry(s.pos)
        s.root.attributes("-alpha", s.alpha, "-topmost", True)

    def maybe_hide(s):
        busy = s.always or s.held or s.sus or s.pedal or s.hover or (s.hw and s.hw.winfo_exists())
        if busy:
            s.last_act = max(s.last_act, time.time())
        elif s.visible and not s.fading and time.time() - s.last_act > 2:
            s.fading = True
            s.fade(1.0)

    def fade(s, a):
        if not s.fading:
            return
        a -= 0.15
        if a > 0:
            s.root.attributes("-alpha", a * s.alpha)
            s.root.after(30, lambda: s.fade(a))
        else:
            s.pos = f"+{s.root.winfo_x()}+{s.root.winfo_y()}"
            s.root.geometry("+-10000+-10000")
            s.visible = s.fading = False

    def quit(s):
        for h in s.handles.values():
            winmm.midiInStop(h); winmm.midiInReset(h); winmm.midiInClose(h)
        s.root.destroy()

    # ---- MIDI
    def _on_midi(s, h, msg, inst, p1, p2):  # hilo de winmm: solo encolar
        if msg == MIM_DATA:
            s.q.put((p1 & 0xFF, (p1 >> 8) & 0xFF, (p1 >> 16) & 0xFF))

    def scan(s):
        s._last_scan = time.time()
        n = winmm.midiInGetNumDevs()
        if n != s.ndev:  # se ha enchufado/desenchufado algo: los IDs cambian
            for h in s.handles.values():
                winmm.midiInStop(h); winmm.midiInReset(h); winmm.midiInClose(h)
            s.handles, s.ndev = {}, n
        ok, busy = [], []
        for i in range(n):
            name = dev_name(i)
            if i not in s.handles:
                h = wt.HANDLE()
                if winmm.midiInOpen(ctypes.byref(h), i, s._cb, 0, CALLBACK_FUNCTION) != 0:
                    busy.append(name); continue
                winmm.midiInStart(h)
                s.handles[i] = h
            ok.append(name)
        if ok:
            s.c.itemconfig(s.t_status, text="● " + ", ".join(ok), fill="#5fd38a")
        elif busy:
            s.c.itemconfig(s.t_status, text="MIDI ocupado por otra app (cierra el DAW): " + ", ".join(busy), fill="#e0a050")
        else:
            s.c.itemconfig(s.t_status, text="conecta el piano por USB", fill="#777")

    def midi(s, st, d1, d2):
        kind = st & 0xF0
        if kind == 0x90 and d2 > 0:
            s.held[d1] = d2; s.sus.discard(d1)
        elif kind in (0x80, 0x90):
            s.held.pop(d1, None)
            if s.pedal:
                s.sus.add(d1)
        elif kind == 0xB0 and d1 == 64:
            s.pedal = d2 >= 64
            if not s.pedal:
                s.sus.clear()
        else:
            return False
        return True

    # ---- bucle
    def tick(s):
        changed = False
        while not s.q.empty():
            changed |= s.midi(*s.q.get_nowait())
        if changed:
            s.show()
            s.redraw()
        s.check_log()
        s.maybe_hide()
        if time.time() - s._last_scan > 2:
            s.scan()
        s.root.after(12 if s.visible else 30, s.tick)

    def redraw(s):
        c = s.c
        now = set(s.held) | s.sus
        for m in now | s.shown:
            c.itemconfig(s.key_item("dn", m), state="normal" if m in s.held else "hidden")
            c.itemconfig(s.key_item("sus", m), state="normal" if m in s.sus and m not in s.held else "hidden")
            c.itemconfig(s.labels[m], text=note_name(m, s.es), state="normal" if m in s.held else "hidden")
        s.shown = now
        s.light("pedal", s.pedal)
        ch = detect(s.held)
        if ch:
            seen = []
            for n in sorted(s.held):
                if note_name(n, s.es) not in seen:
                    seen.append(note_name(n, s.es))
            s.card = (ch["name"], ch["long"][0].upper() + ch["long"][1:], "  ·  ".join(seen))
            s.draw_card()
        if (ch and ch["name"]) != (s.cur and s.cur["name"]):
            s.cur, s.cur_since = ch, time.time()

    def draw_card(s):
        """Tarjeta flotante sobre el piano: acorde grande | nombre, notas y lo último que tocaste."""
        c = s.c
        c.delete("card")
        if not s.card:
            return
        name, long, notes = s.card
        cx, bottom = s.W / 2, s.TOP - 4
        t1 = c.create_text(0, 0, text=name, fill="#ffffff", font=("Segoe UI Semibold", 26), anchor="w", tags="card")
        t2 = c.create_text(0, 0, text=long, fill="#dfe6eb", font=("Segoe UI", 10), anchor="w", tags="card")
        t3 = c.create_text(0, 0, text=notes, fill="#8fcaf0", font=("Segoe UI", 9, "bold"), anchor="w", tags="card")
        t4 = c.create_text(0, 0, text=s.recent_text, fill="#6d7b86", font=("Segoe UI", 8), anchor="w", tags="card")
        w1 = c.bbox(t1)[2] - c.bbox(t1)[0]
        w2 = max(c.bbox(t)[2] - c.bbox(t)[0] for t in (t2, t3, t4))
        pad, gap = 20, 18
        w, h = pad * 2 + w1 + gap * 2 + w2, 66
        x0, y0 = cx - w / 2, bottom - h
        c.coords(t1, x0 + pad, y0 + h / 2)
        div = x0 + pad + w1 + gap
        c.create_line(div, y0 + 14, div, y0 + h - 14, fill="#2f363c", tags="card")
        for t, dy in ((t2, 17), (t3, 34), (t4, 51)):
            c.coords(t, div + gap, y0 + dy)
        bg = round_rect(c, x0, y0, x0 + w, y0 + h, 16, fill="#111316", outline="#2a3036", width=1, tags="card")
        c.tag_lower(bg, t1)

    def check_log(s):
        # acorde mantenido ≥0.35 s y distinto del anterior → al historial
        if s.cur and len(s.held) >= 2 and time.time() - s.cur_since >= 0.35 and s.cur["name"] != s.last_logged:
            s.log(s.cur["name"])

    def log(s, name):
        ev = {"t": datetime.now().strftime("%H:%M:%S"), "name": name, "notes": sorted(s.held), "star": False}
        s.session["events"].append(ev)
        if s.session not in s.hist["sessions"]:
            s.hist["sessions"].append(s.session)
        s.last_logged = name
        save_history(s.hist)
        recent = [e["name"] for e in s.session["events"][-8:]]
        s.recent_text = "  →  ".join(recent)
        s.draw_card()
        s.render_history()
        return ev

    def star(s):
        ev = s.session["events"][-1] if s.session["events"] else None
        if s.cur and len(s.held) >= 2 and s.cur["name"] != s.last_logged:
            ev = s.log(s.cur["name"])
        if not ev:
            return
        ev["star"] = True
        save_history(s.hist)
        s.flash("star")
        s.recent_text = "★ guardado: " + ev["name"]
        s.draw_card()
        s.render_history()

    # ---- historial visual
    def open_history(s):
        if s.hw and s.hw.winfo_exists():
            s.hw.lift(); return
        hw = s.hw = tk.Toplevel(s.root, bg="#0f1113")
        hw.title("Historial — Piano Overlay")
        hw.geometry("780x560")
        hw.attributes("-topmost", True)
        bar = tk.Frame(hw, bg="#0f1113")
        bar.pack(fill="x", padx=12, pady=8)
        tk.Label(bar, text="Historial", fg="#f2f6fa", bg="#0f1113", font=("Segoe UI Semibold", 14)).pack(side="left")
        s.b_filter = tk.Button(bar, text="Ver solo ★", command=s.toggle_filter, relief="flat",
                               bg="#1f2429", fg="#dfe7ee", activebackground="#2a3238", padx=10)
        s.b_filter.pack(side="right")
        tk.Label(bar, text="clic en un acorde = marcar/desmarcar ★", fg="#6c7a85", bg="#0f1113",
                 font=("Segoe UI", 8)).pack(side="right", padx=10)
        sb = tk.Scrollbar(hw)
        sb.pack(side="right", fill="y")
        s.hc = tk.Canvas(hw, bg="#0f1113", highlightthickness=0, yscrollcommand=sb.set)
        s.hc.pack(fill="both", expand=True, padx=(12, 0))
        sb.config(command=s.hc.yview)
        hw.bind("<MouseWheel>", lambda e: s.hc.yview_scroll(-e.delta // 120, "units"))
        s.render_history()

    def toggle_filter(s):
        s.solo_star = not s.solo_star
        s.b_filter.config(text="Ver todo" if s.solo_star else "Ver solo ★")
        s.render_history()

    def render_history(s):
        if not (s.hw and s.hw.winfo_exists()):
            return
        c = s.hc
        c.delete("all")
        y, cw, chh, per = 8, 118, 104, 6
        for si in range(len(s.hist["sessions"]) - 1, -1, -1):
            ses = s.hist["sessions"][si]
            evs = [(ei, e) for ei, e in enumerate(ses["events"]) if e.get("star") or not s.solo_star]
            if not evs:
                continue
            d = datetime.fromisoformat(ses["start"])
            nstar = sum(1 for e in ses["events"] if e.get("star"))
            c.create_text(4, y, anchor="nw", fill="#cfd8df", font=("Segoe UI Semibold", 10),
                          text=f"{d:%d/%m/%Y  %H:%M}   ·   {len(ses['events'])} acordes   ·   {nstar} ★")
            y += 26
            for k, (ei, e) in enumerate(evs):
                x, yy = 4 + (k % per) * (cw + 8), y + (k // per) * (chh + 8)
                tag = f"card_{si}_{ei}"
                round_rect(c, x, yy, x + cw, yy + chh, 10, fill="#1a1d21",
                           outline=GOLD if e.get("star") else "#262b30", tags=tag)
                lo = min(e["notes"]) // 12 * 12
                hi = max(max(e["notes"]) // 12 * 12 + 11, lo + 23)
                keys, _, _ = draw_keyboard(c, x + 7, yy + 8, cw - 14, 48, lo, hi, tags=tag)
                for n in e["notes"]:
                    c.itemconfig(keys[n], fill=key_fill(n, 100))
                c.create_text(x + cw / 2, yy + 72, text=e["name"], fill="#f2f6fa",
                              font=("Segoe UI Semibold", 12), tags=tag)
                c.create_text(x + 8, yy + chh - 10, anchor="w", text=e["t"], fill="#6c7a85",
                              font=("Segoe UI", 7), tags=tag)
                if e.get("star"):
                    c.create_text(x + cw - 10, yy + chh - 11, text="★", fill=GOLD, font=("Segoe UI", 9), tags=tag)
                c.tag_bind(tag, "<Button-1>", lambda ev, a=si, b=ei: s.toggle_star(a, b))
            y += ((len(evs) - 1) // per + 1) * (chh + 8) + 14
        if y == 8:
            c.create_text(8, 8, anchor="nw", fill="#6c7a85", font=("Segoe UI", 10),
                          text="Aún no hay nada. Mantén un acorde ~0,4 s y aparece aquí.")
        c.config(scrollregion=(0, 0, 760, y + 10))

    def toggle_star(s, si, ei):
        e = s.hist["sessions"][si]["events"][ei]
        e["star"] = not e.get("star")
        save_history(s.hist)
        s.render_history()

    # ---- demo sin piano
    def demo(s):
        prog = [[45, 57, 60, 64, 67], [41, 57, 60, 64, 69], [40, 55, 60, 64, 72], [43, 59, 62, 64, 67]]
        while True:
            for ch in prog:
                s.q.put((0xB0, 64, 127))
                for n in ch:
                    s.q.put((0x90, n, 70 + n % 40)); time.sleep(0.03)
                time.sleep(1.6)
                for n in ch:
                    s.q.put((0x80, n, 0))
                s.q.put((0xB0, 64, 0))
                time.sleep(0.15)


if __name__ == "__main__":
    if "--test" in sys.argv:
        self_test()
    else:
        if "--demo" in sys.argv:  # el demo no ensucia tu historial real
            HISTORY = os.path.join(HERE, "history-demo.json")
        App(demo="--demo" in sys.argv).root.mainloop()

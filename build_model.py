"""Modela el Thomann DP-28 Plus y renderiza las capas del overlay.
  blender -b -P build_model.py
Salida en assets/: base.png, keys/lit_<midi>.png, keys/sus_<midi>.png, layout.json, dp28.blend
Medidas reales de piano: tecla blanca 23,5 x 150 mm, negra 12,5 x 95 mm.
"""
import bpy, bmesh, json, math, os
import numpy as np
from mathutils import Vector
from bpy_extras.object_utils import world_to_camera_view

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "assets")
os.makedirs(os.path.join(OUT, "keys"), exist_ok=True)
RES_X, RES_Y = 1500, 640

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene


def is_black(m):
    return m % 12 in (1, 3, 6, 8, 10)


def mat(name, color, rough=0.4, emit=None, strength=0.0, coat=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Coat Weight"].default_value = coat
    if name == "body":
        p.inputs["Specular IOR Level"].default_value = 0.18  # negro de verdad, sin velo gris
    if emit:
        p.inputs["Emission Color"].default_value = (*emit, 1)
        p.inputs["Emission Strength"].default_value = strength
    return m


def box(name, x0, x1, y0, y1, z0, z1, material, bevel=0.0, seg=2):
    me = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector(((x0 + x1) / 2 + v.co.x * (x1 - x0), (y0 + y1) / 2 + v.co.y * (y1 - y0),
                       (z0 + z1) / 2 + v.co.z * (z1 - z0)))
    bm.to_mesh(me); bm.free()
    ob = bpy.data.objects.new(name, me)
    sc.collection.objects.link(ob)
    me.materials.append(material)
    if bevel:
        b = ob.modifiers.new("bevel", "BEVEL"); b.width = bevel; b.segments = seg
    for poly in me.polygons:
        poly.use_smooth = True
    return ob


M = {
    "body": mat("body", (0.006, 0.006, 0.007), 0.42, coat=0.08),
    "white": mat("white", (0.70, 0.67, 0.60), 0.38, coat=0.15),
    "black": mat("black", (0.008, 0.008, 0.008), 0.22, coat=0.5),
    "ring": mat("ring", (0.9, 0.95, 1.0), 0.3, emit=(0.80, 0.90, 1.0), strength=6.0),
    "disc": mat("disc", (0.02, 0.02, 0.022), 0.3),
    "logo": mat("logo", (0.55, 0.55, 0.55), 0.5),
    "felt": mat("felt", (0.004, 0.004, 0.004), 0.9),
    "white_dn": mat("white_dn", (0.30, 0.29, 0.27), 0.45),
    "black_dn": mat("black_dn", (0.001, 0.001, 0.001), 0.5),
    "white_sus": mat("white_sus", (0.50, 0.48, 0.44), 0.4),
    "black_sus": mat("black_sus", (0.004, 0.004, 0.004), 0.35),
}

# ---- teclas A0..C8
P = 0.0235
X0 = -52 * P / 2
keys, i = {}, 0
for m in range(21, 109):
    if not is_black(m):
        keys[m] = box(f"key_{m}", X0 + i * P + 0.0006, X0 + (i + 1) * P - 0.0006, -0.150, 0.0, -0.020, 0.0,
                      M["white"], bevel=0.0012)
        i += 1
    else:
        cx = X0 + i * P
        keys[m] = box(f"key_{m}", cx - 0.00625, cx + 0.00625, -0.095, 0.0, -0.004, 0.012, M["black"], bevel=0.0018, seg=3)

# ---- cuerpo
W2 = 52 * P / 2 + 0.045
box("base", -W2, W2, -0.168, 0.080, -0.085, -0.022, M["body"], bevel=0.008, seg=4)
box("panel", -W2, W2, 0.0, 0.080, -0.085, 0.036, M["body"], bevel=0.008, seg=4)
for s in (-1, 1):
    box(f"cheek{s}", min(s * W2, s * (W2 - 0.045)), max(s * W2, s * (W2 - 0.045)),
        -0.168, 0.01, -0.085, 0.024, M["body"], bevel=0.008, seg=4)
box("felt", -W2 + 0.045, W2 - 0.045, -0.004, 0.003, -0.004, 0.016, M["felt"])

# ---- botonera (posiciones medidas en la foto, x en metros desde el centro)
TOP = 0.036
buttons = {}


def ring(name, x, y, r, knob=False):
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=0.003, location=(x, y, TOP + 0.0015), vertices=48)
    d = bpy.context.object; d.data.materials.append(M["disc"])
    bpy.ops.mesh.primitive_torus_add(major_radius=r, minor_radius=r * (0.16 if knob else 0.11),
                                     location=(x, y, TOP + 0.003), major_segments=64, minor_segments=12)
    t = bpy.context.object; t.data.materials.append(M["ring"])
    if knob:  # media luna de luz como VOLUME / BRILLIANCE
        t.scale = (1, 1, 1); bpy.ops.mesh.primitive_cylinder_add(radius=r * 0.75, depth=0.004,
                                                                  location=(x + r * 0.28, y + r * 0.15, TOP + 0.003))
        bpy.context.object.data.materials.append(M["disc"])
        bpy.ops.mesh.primitive_cylinder_add(radius=r * 0.95, depth=0.0035, location=(x, y, TOP + 0.0025))
        bpy.context.object.data.materials.append(M["ring"])
    buttons[name] = (x, y, r)


BY = 0.040
ring("power", -0.624, BY, 0.0060)
ring("alpha", -0.581, BY, 0.0085, knob=True)
ring("names", -0.544, BY, 0.0085, knob=True)
for k, px in zip(("star", "hist", "pin", "pedal"), (-0.480, -0.458, -0.431, -0.408)):
    ring(k, px, BY, 0.0068)
for k, px in zip(("v1", "v2", "v3", "v4", "v5"), (-0.362, -0.339, -0.316, -0.293, -0.270)):
    ring(k, px, BY, 0.0068)


def text(body, x, y, size, bold=False):
    bpy.ops.object.text_add(location=(x, y, TOP + 0.0004))
    t = bpy.context.object
    t.data.body = body; t.data.size = size; t.data.extrude = 0.0002
    t.data.align_x = "LEFT"; t.data.align_y = "CENTER"
    if bold:
        t.data.offset = 0; t.data.space_character = 0.95
    t.data.materials.append(M["logo"])
    return t


text("thomann", 0.475, BY, 0.021, bold=True)
text("DP-28", 0.565, BY, 0.016)
box("plus", 0.611, 0.629, BY - 0.0035, BY + 0.0035, TOP, TOP + 0.0006, M["logo"])

# ---- luz, mundo, cámara
w = bpy.data.worlds.new("w"); sc.world = w; w.use_nodes = True
w.node_tree.nodes["Background"].inputs[0].default_value = (0.03, 0.035, 0.04, 1)
for name, loc, energy, size in (("key", (0, -0.15, 1.4), 85, 4.5), ("fill", (0, 0.7, 1.1), 45, 4.0), ("rim", (0, 1.2, 0.5), 15, 3.0)):
    L = bpy.data.lights.new(name, "AREA"); L.energy = energy; L.size = size
    o = bpy.data.objects.new(name, L); sc.collection.objects.link(o); o.location = loc
    o.rotation_euler = (Vector((0, 0, 0)) - Vector(loc)).to_track_quat("-Z", "Y").to_euler()

cd = bpy.data.cameras.new("cam"); cd.lens = 70
cam = bpy.data.objects.new("cam", cd); sc.collection.objects.link(cam); sc.camera = cam
cam.rotation_euler = (math.radians(24), 0, 0)  # casi cenital, como la foto del piano
sc.render.resolution_x, sc.render.resolution_y = RES_X, RES_Y
dg = bpy.context.evaluated_depsgraph_get()
corners = [Vector((x, y, z)) for x in (-W2, W2) for y in (-0.17, 0.085) for z in (-0.085, 0.04)]
loc, _ = cam.camera_fit_coords(dg, [c for v in corners for c in v])
cam.location = loc + (cam.location - loc) * 0  # sin margen extra: recorto luego por alfa
cam.location = loc + cam.matrix_world.to_quaternion() @ Vector((0, 0, 0.06))

sc.render.film_transparent = True
sc.render.image_settings.file_format = "PNG"
sc.render.image_settings.color_mode = "RGBA"
sc.view_settings.view_transform = "Standard"
sc.view_settings.exposure = 0.0
sc.render.dither_intensity = 0


def render(path):
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(path)
    a = np.empty(img.size[0] * img.size[1] * 4, np.float32)
    img.pixels.foreach_get(a)
    a = a.reshape(img.size[1], img.size[0], 4)[::-1]  # fila 0 = arriba
    bpy.data.images.remove(img)
    return a


def save(arr, path):
    h, w = arr.shape[:2]
    img = bpy.data.images.new("tmp", w, h, alpha=True)
    img.pixels.foreach_set(np.ascontiguousarray(arr[::-1]).ravel())
    img.filepath_raw = path; img.file_format = "PNG"; img.save()
    bpy.data.images.remove(img)


def set_eevee():
    for e in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT"):
        try:
            sc.render.engine = e; break
        except TypeError:
            pass
    sc.eevee.taa_render_samples = 64


tmp = os.path.join(OUT, "_tmp.png")
set_eevee()
base = render(tmp)


def swap(kind):
    for m, ob in keys.items():
        ob.data.materials[0] = M[("black" if is_black(m) else "white") + kind]


def press(on):  # la tecla gira sobre su borde trasero: el frente baja ~9 mm
    for ob in keys.values():
        ob.rotation_euler.x = math.radians(3.5) if on else 0.0


swap("_sus"); sus = render(tmp)
swap("_dn"); press(True); dn = render(tmp)
swap(""); press(False)

# ID de cada tecla con Workbench plano sin antialias (R = 2*(k+1), G = 200)
sc.render.engine = "BLENDER_WORKBENCH"
sc.view_settings.exposure = 0  # el ID debe salir con los valores exactos
sh = sc.display.shading
sh.light = "FLAT"; sh.color_type = "OBJECT"
sh.show_shadows = sh.show_cavity = sh.show_specular_highlight = sh.show_object_outline = False
sc.display.render_aa = "OFF"


def lin(c):
    c /= 255
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


order = sorted(keys)
for ob in sc.objects:
    ob.color = (0, 0, 0, 1)
for k, m in enumerate(order):
    keys[m].color = (lin(2 * (k + 1)), lin(200), 0, 1)


def keyids():
    ids = render(tmp)
    r8, g8 = np.rint(ids[..., 0] * 255).astype(int), np.rint(ids[..., 1] * 255).astype(int)
    return np.where((g8 > 150) & (r8 % 2 == 0), r8 // 2 - 1, -1)


keyid = keyids()
press(True); keyid_dn = keyids(); press(False)
os.remove(tmp)

# recorte por alfa
ys, xs = np.nonzero(base[..., 3] > 0.01)
Y0, Y1, X0p, X1p = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
save(base[Y0:Y1, X0p:X1p], os.path.join(OUT, "base.png"))


def px(co):
    v = world_to_camera_view(sc, cam, Vector(co))
    return [round(v.x * RES_X - X0p, 1), round((1 - v.y) * RES_Y - Y0, 1)]


layout = {"size": [int(X1p - X0p), int(Y1 - Y0)], "keys": {}, "buttons": {}}
for k, m in enumerate(order):
    up, down = keyid == k, keyid_dn == k
    yy, xx = np.nonzero(up | down)
    y0, y1, x0, x1 = yy.min(), yy.max() + 1, xx.min(), xx.max() + 1
    S = np.s_[y0:y1, x0:x1]
    crop = sus[S].copy()
    crop[..., 3] *= up[S]
    save(crop, os.path.join(OUT, "keys", f"sus_{m}.png"))
    # pulsada: la tecla hundida + lo que deja ver al bajar (cuerpo, no las vecinas pulsadas)
    crop = dn[S].copy()
    freed = up[S] & ~down[S] & (keyid_dn[S] >= 0)
    crop[freed] = base[S][freed]
    crop[..., 3] *= (up | down)[S]
    save(crop, os.path.join(OUT, "keys", f"dn_{m}.png"))
    ob = keys[m]
    cx = sum((ob.matrix_world @ v.co).x for v in ob.data.vertices) / len(ob.data.vertices)
    label = px((cx, -0.125, 0.0) if not is_black(m) else (cx, -0.075, 0.012))
    layout["keys"][m] = {"pos": [int(x0 - X0p), int(y0 - Y0)], "label": label}
for name, (x, y, r) in buttons.items():
    c, e = px((x, y, TOP)), px((x + r, y, TOP))
    layout["buttons"][name] = [c[0], c[1], round(abs(e[0] - c[0]) + 6, 1)]
layout["chord"] = px((0.10, BY, TOP))  # hueco entre botonera y logo
layout["status"] = px((0.462, BY, TOP))  # a la izquierda del logo, misma línea
with open(os.path.join(OUT, "layout.json"), "w") as f:
    json.dump(layout, f, indent=1)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, "dp28.blend"))
print("OK", layout["size"])

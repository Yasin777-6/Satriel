"""Concept renders of the modesty glasses and the parts they need.

Everything is modelled here in millimetres (lights are scaled to match). Run with Blender 4.2+:

    blender -b --factory-startup -P render_glasses.py -- <view> <out.png> [samples] [width]

view:
  hero      glasses with the camera on the bridge and a darkened patch on the LCD, cable to the belt pack
  exploded  the glasses pulled apart front to back
  parts     every part laid out flat (flat lay), including the Jetson, battery and driver board

Set ORDANA_BLEND=<file.blend> to also save the scene for the Blender window
(add ORDANA_NO_RENDER=1 to only save it). Open it with:
    blender satriel_hero.blend -P ../../hardware/render/open_in_blender.py

Next to <out.png> it writes <out>.labels.json with the screen position of each labelled part.
compose_labels.py turns that into the final picture with the product name and labels.
"""

import json
import math
import os
import sys

import bmesh
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else ["hero", "/tmp/hero.png"]
VIEW, OUT = args[0], os.path.abspath(args[1])
SAMPLES = int(args[2]) if len(args) > 2 else 96
WIDTH = int(args[3]) if len(args) > 3 else 1920
HEIGHT = round(WIDTH * 9 / 16)

PRODUCT = os.environ.get("ORDANA_PRODUCT", "SATRIEL")
FONT_BOLD = "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
coll = scene.collection

# ----------------------------------------------------------------------------- materials


def mat(name, rgb, rough=0.5, metal=0.0, transmission=0.0, ior=1.5, emit=None, coat=0.0, alpha=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Transmission Weight"].default_value = transmission
    b.inputs["IOR"].default_value = ior
    b.inputs["Coat Weight"].default_value = coat
    b.inputs["Alpha"].default_value = alpha
    if emit:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = 6.0
    m.diffuse_color = (*rgb, 1)
    return m


FRAME = mat("frame", (0.018, 0.019, 0.022), 0.32, coat=0.4)
TEMPLE = mat("temple", (0.022, 0.023, 0.026), 0.4)
ACCENT = mat("accent", (0.90, 0.42, 0.08), 0.35)
METAL = mat("metal", (0.75, 0.75, 0.77), 0.25, metal=1.0)
DARK_METAL = mat("dark_metal", (0.12, 0.12, 0.13), 0.35, metal=1.0)
LENS = mat("lens", (0.005, 0.006, 0.01), 0.03, coat=1.0)
LED = mat("led", (0.2, 1.0, 0.4), 0.3, emit=(0.2, 1.0, 0.4))
PAD = mat("nose_pad", (0.9, 0.9, 0.9), 0.15, transmission=0.9)
UV_FILM = mat("uv_film", (0.98, 0.92, 0.78), 0.05, transmission=1.0, ior=1.45)
POLARIZER = mat("polarizer", (0.45, 0.47, 0.5), 0.05, transmission=1.0, ior=1.45)
FLEX = mat("flex", (0.85, 0.45, 0.1), 0.35)
PCB_GREEN = mat("pcb_green", (0.02, 0.16, 0.08), 0.45)
PCB_BLUE = mat("pcb_blue", (0.02, 0.06, 0.20), 0.45)
PCB_BLACK = mat("pcb_black", (0.02, 0.025, 0.03), 0.45)
CHIP = mat("chip", (0.015, 0.015, 0.017), 0.4)
GOLD = mat("gold", (0.9, 0.65, 0.25), 0.3, metal=1.0)
CASE = mat("case", (0.08, 0.085, 0.095), 0.45)
BATTERY = mat("battery", (0.16, 0.165, 0.18), 0.5)
CABLE = mat("cable", (0.02, 0.02, 0.022), 0.45)
FAN = mat("fan", (0.03, 0.03, 0.035), 0.5)
WHITE_TEXT = mat("white_text", (0.85, 0.85, 0.85), 0.4)
FLOOR = mat("floor", (0.90, 0.905, 0.91), 0.85)


def lcd_material():
    """Clear glass with one soft dark patch: what the LCD does over exposed skin."""
    m = bpy.data.materials.new("lcd")
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Roughness"].default_value = 0.02
    b.inputs["Transmission Weight"].default_value = 1.0
    b.inputs["IOR"].default_value = 1.5
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1 / 15, 0, 1 / 11)
    mp.inputs["Location"].default_value = (24 / 15, 0, -2 / 11)
    gr = nt.nodes.new("ShaderNodeTexGradient")
    gr.gradient_type = "SPHERICAL"
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.0
    ramp.color_ramp.elements[0].color = (0.90, 0.92, 0.95, 1)
    ramp.color_ramp.elements[1].position = 0.32
    ramp.color_ramp.elements[1].color = (0.035, 0.035, 0.04, 1)
    nt.links.new(tc.outputs["Object"], mp.inputs["Vector"])
    nt.links.new(mp.outputs["Vector"], gr.inputs["Vector"])
    nt.links.new(gr.outputs["Fac"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], b.inputs["Base Color"])
    m.diffuse_color = (0.8, 0.85, 0.9, 1)
    return m


LCD = lcd_material()


def clear_shadow(m):
    """Thin films: let shadow rays pass (Cycles has caustics off, so glass would cast a full shadow)."""
    nt = m.node_tree
    out = nt.nodes["Material Output"]
    bsdf = nt.nodes["Principled BSDF"]
    lp = nt.nodes.new("ShaderNodeLightPath")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(lp.outputs["Is Shadow Ray"], mix.inputs["Fac"])
    nt.links.new(bsdf.outputs["BSDF"], mix.inputs[1])
    nt.links.new(tr.outputs["BSDF"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])


for _m in (UV_FILM, POLARIZER, LCD, PAD):
    clear_shadow(_m)

# ----------------------------------------------------------------------------- mesh helpers


def link(o, m=None, parent=None):
    if o.name not in coll.objects:
        coll.objects.link(o)
    if m is not None:
        o.data.materials.clear()
        o.data.materials.append(m)
    if parent is not None:
        o.parent = parent
    return o


def from_bmesh(name, bm, m=None, smooth=False, parent=None):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    return link(bpy.data.objects.new(name, me), m, parent)


def rrect_outline(w, h, r, segs=10):
    """Rounded rectangle outline in the XZ plane, counter-clockwise seen from -Y."""
    r = min(r, w / 2 - 0.01, h / 2 - 0.01)
    pts = []
    for cx, cz, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90),
                       (-w / 2 + r, -h / 2 + r, 180), (w / 2 - r, -h / 2 + r, 270)):
        for i in range(segs + 1):
            a = math.radians(a0 + 90 * i / segs)
            pts.append((cx + r * math.cos(a), cz + r * math.sin(a)))
    return pts


def prism(name, outline, depth, m=None, loc=(0, 0, 0), bevel=0.0, parent=None):
    """Extrude an XZ outline along +Y, centred on y = 0."""
    bm = bmesh.new()
    verts = [bm.verts.new((x, -depth / 2, z)) for x, z in outline]
    face = bm.faces.new(verts)
    if face.normal.y > 0:
        face.normal_flip()
    ext = bmesh.ops.extrude_face_region(bm, geom=[face])
    for v in ext["geom"]:
        if isinstance(v, bmesh.types.BMVert):
            v.co.y += depth
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    o = from_bmesh(name, bm, m, parent=parent)
    o.location = loc
    if bevel:
        add_bevel(o, bevel)
    return o


def box(name, size, m=None, loc=(0, 0, 0), bevel=0.0, segs=3, parent=None):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * size[0], v.co.y * size[1], v.co.z * size[2]))
    o = from_bmesh(name, bm, m, parent=parent)
    o.location = loc
    if bevel:
        add_bevel(o, bevel, segs)
    return o


def cyl(name, r, h, m=None, loc=(0, 0, 0), axis="Z", segs=48, parent=None, bevel=0.0):
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=segs, radius1=r, radius2=r, depth=h)
    rot = {"Z": Matrix.Identity(4), "Y": Matrix.Rotation(math.pi / 2, 4, "X"),
           "X": Matrix.Rotation(math.pi / 2, 4, "Y")}[axis]
    bmesh.ops.transform(bm, matrix=rot, verts=bm.verts)
    o = from_bmesh(name, bm, m, smooth=True, parent=parent)
    o.location = loc
    if bevel:
        add_bevel(o, bevel, 2)
    return o


def sphere(name, r, m=None, loc=(0, 0, 0), scale=(1, 1, 1), parent=None):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=r)
    for v in bm.verts:
        v.co = Vector((v.co.x * scale[0], v.co.y * scale[1], v.co.z * scale[2]))
    o = from_bmesh(name, bm, m, smooth=True, parent=parent)
    o.location = loc
    return o


def add_bevel(o, width, segs=3):
    b = o.modifiers.new("bevel", "BEVEL")
    b.width = width
    b.segments = segs
    b.limit_method = "ANGLE"
    b.angle_limit = math.radians(40)
    b.harden_normals = True
    for p in o.data.polygons:
        p.use_smooth = True
    return b


def subtract(target, cutter):
    """Boolean cut. Call before add_bevel so the cut edges get rounded too."""
    mod = target.modifiers.new("cut_" + cutter.name, "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.solver = "EXACT"
    mod.object = cutter
    cutter.parent = target  # so the cut moves with the part
    cutter.hide_render = True
    cutter.hide_viewport = True


def text(body, size, m, matrix, extrude=0.25, parent=None, align="CENTER"):
    cu = bpy.data.curves.new("txt_" + body, "FONT")
    cu.body = body
    if os.path.exists(FONT_BOLD):
        cu.font = bpy.data.fonts.load(FONT_BOLD, check_existing=True)
    cu.size = size
    cu.extrude = extrude
    cu.space_character = 1.15
    cu.align_x = align
    cu.align_y = "CENTER"
    o = bpy.data.objects.new("txt_" + body, cu)
    link(o, None, parent)
    cu.materials.append(m)
    o.matrix_basis = matrix
    return o


def catmull(points, n):
    pts = [Vector(p) for p in points]
    pts = [pts[0] * 2 - pts[1]] + pts + [pts[-1] * 2 - pts[-2]]
    out = []
    for i in range(1, len(pts) - 2):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
        for k in range(n):
            t = k / n
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                              + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    out.append(pts[-2])
    return out


def tube(name, points, r, m, parent=None, n=12):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = r
    cu.bevel_resolution = 4
    cu.use_fill_caps = True
    pts = catmull(points, n)
    sp = cu.splines.new("POLY")
    sp.points.add(len(pts) - 1)
    for p, c in zip(sp.points, pts):
        p.co = (*c, 1)
    o = bpy.data.objects.new(name, cu)
    link(o, None, parent)
    cu.materials.append(m)
    return o


def empty(name, loc=(0, 0, 0), rot=(0, 0, 0), parent=None):
    e = bpy.data.objects.new(name, None)
    link(e, None, parent)
    e.location = loc
    e.rotation_euler = rot
    return e


# ----------------------------------------------------------------------------- the glasses
# Glasses face -Y (the wearer looks toward -Y). Z is up. Frame centre at the origin.

FW, FH, FD = 148.0, 52.0, 7.0          # frame width, height, depth
WIN_W, WIN_H, WIN_Z = 128.0, 30.0, 6.0  # visor window (the LCD sits in it)
HINGE_X, HINGE_Z = FW / 2 - 3.5, 13.0


def frame_front(parent):
    root = empty("front_frame", parent=parent)
    f = prism("frame", rrect_outline(FW, FH, 13), FD, FRAME, parent=root)
    win = prism("win_cut", rrect_outline(WIN_W + 1, WIN_H + 1, 5), 40, loc=(0, 0, WIN_Z))
    nose = cyl("nose_cut", 12, 40, axis="Y", loc=(0, 0, -FH / 2 - 1))
    for c in (win, nose):
        subtract(f, c)
    add_bevel(f, 1.4, 3)
    # side lugs that carry the hinges
    for s in (-1, 1):
        lug = box(f"lug{s}", (6, 9, 11), FRAME, (s * HINGE_X, FD / 2 + 4, HINGE_Z), 1.5, parent=root)
        cyl(f"hinge{s}", 1.6, 12, DARK_METAL, (s * HINGE_X, FD / 2 + 8.5, HINGE_Z), parent=root)
    # thin orange line under the window: the brand accent
    box("accent_line", (40, 0.6, 1.2), ACCENT, (0, -FD / 2 - 0.15, WIN_Z - WIN_H / 2 - 4.5), parent=root)
    # nose pads
    for s in (-1, 1):
        tube(f"pad_arm{s}", [(s * 9, 1, -12), (s * 10, 5, -16), (s * 11, 8, -19)], 0.5, METAL, root, 8)
        p = sphere(f"pad{s}", 5, PAD, (s * 11.5, 8.5, -20), (0.45, 0.9, 1.2), parent=root)
        p.rotation_euler = (0, s * math.radians(-25), 0)
    return root


def camera_module(parent, loc=(0, -FD / 2 - 3.2, FH / 2 - 7.5)):
    root = empty("camera", loc, parent=parent)
    box("cam_body", (18, 7, 10), FRAME, (0, 0, 0), 2.0, parent=root)
    cyl("cam_ring", 3.8, 1.2, ACCENT, (0, -3.7, 0), axis="Y", parent=root)
    cyl("cam_lens", 2.9, 1.6, LENS, (0, -4.0, 0), axis="Y", parent=root)
    sphere("cam_led", 0.6, LED, (6.5, -3.5, 0), parent=root)  # shows the camera is on
    return root


def visor_layer(name, w, h, t, m, parent, loc, flex=False):
    root = empty(name, loc, parent=parent)
    prism(name + "_sheet", rrect_outline(w, h, 4.5), t, m, parent=root)
    if flex:  # the LCD's flex tail, which plugs into the driver board
        box(name + "_flex", (26, 0.3, 14), FLEX, (WIN_W / 2 - 22, 0, -h / 2 - 7), parent=root)
        box(name + "_flex_pins", (20, 0.35, 2.5), GOLD, (WIN_W / 2 - 22, 0, -h / 2 - 13), parent=root)
    return root


def temple(name, side, parent, loc=None):
    """Swept temple arm. side = +1 or -1 (world x)."""
    root = empty(name, loc or (side * HINGE_X, FD / 2 + 9, HINGE_Z), parent=parent)
    path = catmull([(0, 0, 0), (0, 60, -1), (0, 112, -3), (0, 128, -9), (0, 138, -20), (0, 142, -32)], 10)
    bm = bmesh.new()
    rings = []
    for i, p in enumerate(path):
        t = i / (len(path) - 1)
        nxt = path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]
        nxt.normalize()
        up = Vector((0, -nxt.z, nxt.y))  # in-plane normal
        h = 11 - 5 * t
        th = 4.6 - 1.2 * t
        ring = [bm.verts.new(p + Vector((sx * th / 2, 0, 0)) + up * (sz * h / 2))
                for sx, sz in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
        rings.append(ring)
    for a, b in zip(rings, rings[1:]):
        for k in range(4):
            bm.faces.new((a[k], a[(k + 1) % 4], b[(k + 1) % 4], b[k]))
    bm.faces.new(rings[0][::-1])
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    arm = from_bmesh(name + "_arm", bm, TEMPLE, smooth=True, parent=root)
    sub = arm.modifiers.new("smooth", "SUBSURF")
    sub.levels = sub.render_levels = 2
    # housing near the hinge: holds the camera cable and the LCD flex
    pod = box(name + "_pod", (7.5, 46, 13.5), TEMPLE, (side * 1.2, 30, -0.5), 3.0, 4, parent=root)
    if side > 0:
        text("ORDANA", 4.2, WHITE_TEXT,
             Matrix(((0, 0, 1, 1.2 + 3.75 + 0.02), (1, 0, 0, 30), (0, 1, 0, -0.5), (0, 0, 0, 1))),
             extrude=0.12, parent=root)
        box(name + "_stripe", (0.3, 10, 1.4), ACCENT, (1.2 + 3.8, 51, -0.5), parent=root)
    return root


def glasses(parent, explode=0.0):
    """explode = 0 assembled, 1 fully exploded."""
    e = explode
    root = empty("glasses", parent=parent)
    frame_front(root)
    camera_module(root, (0, -FD / 2 - 3.2 - 22 * e, FH / 2 - 7.5 + 22 * e))
    layers = (("uv400_film", 0.3, UV_FILM, -2.4, -95), ("polarizer", 0.4, POLARIZER, -1.6, -68),
              ("lcd", 1.8, LCD, 0.2, -40))
    for name, t, m, y, ey in layers:
        visor_layer(name, WIN_W - 0.6, WIN_H - 0.6, t, m, root, (0, y + ey * e, WIN_Z), flex=(name == "lcd" and e > 0))
    for s in (-1, 1):
        temple(f"temple{s}", s, root, (s * (HINGE_X + 30 * e), FD / 2 + 9 + 25 * e, HINGE_Z))
    return root


# ----------------------------------------------------------------------------- the other parts


def pcb(name, w, d, m, parent, loc=(0, 0, 0)):
    root = empty(name, loc, parent=parent)
    box(name + "_board", (w, d, 1.6), m, (0, 0, 0.8), 0.6, 2, parent=root)
    for sx in (-1, 1):  # mounting holes
        for sy in (-1, 1):
            cyl(name + f"_hole{sx}{sy}", 1.6, 1.7, GOLD, (sx * (w / 2 - 3.5), sy * (d / 2 - 3.5), 0.8), parent=root)
    return root


def camera_board(parent, loc):
    root = pcb("camera_board", 25, 24, PCB_BLACK, parent, loc)
    cyl("cb_holder", 7, 6, CHIP, (0, 0, 4.6), parent=root)
    cyl("cb_barrel", 5.2, 7, CHIP, (0, 0, 10), parent=root, bevel=0.4)
    cyl("cb_ring", 5.4, 1, ACCENT, (0, 0, 12.6), parent=root)
    cyl("cb_glass", 3.6, 0.4, LENS, (0, 0, 13.6), parent=root)
    box("cb_flex", (8, 22, 0.3), FLEX, (0, -23, 0.3), parent=root)
    return root


def driver_board(parent, loc):
    root = pcb("driver_board", 66, 46, PCB_BLUE, parent, loc)
    box("db_hdmi", (15, 11.5, 6), METAL, (-22, -17.5, 4.6), 0.4, parent=root)
    box("db_ffc", (30, 5, 2.5), CHIP, (10, 19, 2.9), 0.3, parent=root)
    box("db_chip", (14, 14, 1.4), CHIP, (2, -2, 2.3), 0.3, parent=root)
    box("db_chip2", (7, 7, 1.2), CHIP, (20, -8, 2.2), 0.2, parent=root)
    box("db_usb", (9, 7.5, 3.2), METAL, (24, -19, 3.2), 0.4, parent=root)
    return root


def jetson(parent, loc):
    """Stylised Jetson Orin Nano developer kit: carrier board, module, heatsink and fan."""
    root = pcb("jetson", 100, 79, PCB_GREEN, parent, loc)
    box("j_module", (70, 45, 2), PCB_BLACK, (0, 10, 4.5), 0.4, parent=root)
    box("j_sink_base", (68, 44, 3), DARK_METAL, (0, 10, 7), 0.5, parent=root)
    for i in range(15):
        box(f"j_fin{i}", (1.2, 44, 12), DARK_METAL, (-31.5 + i * 4.5, 10, 14.5), parent=root)
    cyl("j_fan_frame", 19, 2.5, FAN, (0, 10, 21.5), parent=root)
    cyl("j_fan_hub", 6.5, 3.2, CHIP, (0, 10, 22), parent=root)
    for i in range(7):
        b = box(f"j_blade{i}", (12, 4, 0.8), FAN, (0, 0, 0), parent=root)
        a = 2 * math.pi * i / 7
        b.location = (12 * math.cos(a), 10 + 12 * math.sin(a), 22.4)
        b.rotation_euler = (math.radians(20), 0, a)
    # ports along the front edge
    box("j_usb_stack", (14, 17, 15), METAL, (-30, -32, 9), 0.5, parent=root)
    box("j_usb_stack2", (14, 17, 15), METAL, (-12, -32, 9), 0.5, parent=root)
    box("j_eth", (16, 21, 13.5), METAL, (8, -30, 8.4), 0.5, parent=root)
    box("j_dp", (19, 9, 6), CHIP, (30, -35, 4.6), 0.4, parent=root)
    cyl("j_dc", 4.5, 11, CHIP, (43, -33, 7), axis="Y", parent=root)
    return root


def battery(parent, loc, label=True):
    root = empty("battery", loc, parent=parent)
    box("bat_body", (100, 66, 22), BATTERY, (0, 0, 11), 7, 5, parent=root)
    box("bat_usbc", (9, 3, 3.2), DARK_METAL, (-30, -33.2, 11), 1.2, parent=root)
    for i in range(4):
        sphere(f"bat_led{i}", 1.1, LED, (20 + i * 5, -33, 11), parent=root)
    if label:
        text("USB-C PD", 6, WHITE_TEXT, Matrix.Translation((0, 0, 22.05)), 0.1, root)
    return root


def belt_pack(parent, loc, rot=0.0):
    root = empty("belt_pack", loc, (0, 0, rot), parent=parent)
    box("bp_body", (128, 92, 58), CASE, (0, 0, 29), 8, 5, parent=root)
    for i in range(9):
        box(f"bp_vent{i}", (3, 50, 1.2), CHIP, (-24 + i * 6, 6, 58.2), 0.5, parent=root)
    box("bp_stripe", (128.4, 4, 3), ACCENT, (0, 0, 12), 0.5, parent=root)
    text("ORDANA", 9, WHITE_TEXT, Matrix.Translation((0, -31, 58.1)), 0.15, root)
    box("bp_port", (12, 3, 5), DARK_METAL, (-42, -46.2, 34), 1.5, parent=root)
    return root


def cable_coil(parent, loc):
    root = empty("cable", loc, parent=parent)
    pts = []
    for i in range(70):
        a = 2 * math.pi * i / 22
        r = 26 + 1.15 * i / 22 * 4.2
        pts.append((r * math.cos(a), r * math.sin(a), 2.2 + 0.0 * i))
    tube("cable_coil", pts, 2.0, CABLE, root, 4)
    for j, (x, y) in enumerate((pts[0][:2], pts[-1][:2])):
        c = box(f"plug{j}", (8.5, 22, 4.5), DARK_METAL, (x, y - 11 * (1 if j == 0 else -1), 2.4), 1.8, parent=root)
    return root


# ----------------------------------------------------------------------------- scene setup


def setup_render(samples):
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = samples
    scene.cycles.use_denoising = True
    scene.cycles.max_bounces = 16
    scene.cycles.transmission_bounces = 16
    scene.cycles.transparent_max_bounces = 16
    scene.cycles.glossy_bounces = 6
    scene.cycles.caustics_reflective = False
    scene.cycles.caustics_refractive = False
    scene.render.resolution_x = WIDTH
    scene.render.resolution_y = HEIGHT
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.render.image_settings.file_format = "PNG"
    world = bpy.data.worlds.new("world")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (0.86, 0.87, 0.88, 1)
    bg.inputs["Strength"].default_value = 0.35
    scene.world = world


def floor(z, size=6000):
    o = box("floor", (size, size, 2), FLOOR, (0, 0, z - 1))
    return o


def area(name, loc, target, size, power, color=(1, 1, 1)):
    li = bpy.data.lights.new(name, "AREA")
    li.size = size
    li.energy = power
    li.color = color
    o = bpy.data.objects.new(name, li)
    coll.objects.link(o)
    o.location = loc
    look_at(o, target)
    return o


def look_at(o, target):
    d = Vector(target) - o.location
    o.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def camera(loc, target, lens=85, ortho=None, dof=None):
    cd = bpy.data.cameras.new("cam")
    cd.lens = lens
    cd.clip_start = 5
    cd.clip_end = 20000
    cd.sensor_width = 36
    if ortho:
        cd.type = "ORTHO"
        cd.ortho_scale = ortho
    if dof:
        cd.dof.use_dof = True
        cd.dof.focus_distance = (Vector(target) - Vector(loc)).length
        cd.dof.aperture_fstop = dof
    o = bpy.data.objects.new("cam", cd)
    coll.objects.link(o)
    o.location = loc
    look_at(o, target)
    scene.camera = o
    return o


# Lights live in a millimetre world, so their power is scaled up to match (tuned by eye).
W = 5e4


def studio(center, dist=900):
    c = Vector(center)
    area("key", c + Vector((-0.55, -0.75, 0.75)) * dist, c, 600, 520 * W)
    area("fill", c + Vector((0.9, -0.35, 0.25)) * dist, c, 900, 160 * W, (0.92, 0.95, 1.0))
    area("rim", c + Vector((0.2, 0.9, 0.6)) * dist, c, 500, 360 * W)
    area("top", c + Vector((0, 0, 1.0)) * dist, c, 1200, 160 * W)


# ----------------------------------------------------------------------------- labels

LABELS = []


def objects_under(root):
    out = []
    for o in root.children_recursive:
        if o.type in ("MESH", "CURVE", "FONT") and not o.hide_render:
            out.append(o)
    return out


def screen_box(root):
    bpy.context.view_layer.update()
    cam = scene.camera
    xs, ys = [], []
    for o in objects_under(root):
        for c in o.bound_box:
            p = world_to_camera_view(scene, cam, o.matrix_world @ Vector(c))
            xs.append(p.x * WIDTH)
            ys.append((1 - p.y) * HEIGHT)
    return min(xs), min(ys), max(xs), max(ys)


def label(root, title, price="", side="below"):
    x0, y0, x1, y1 = screen_box(root)
    LABELS.append({"title": title, "price": price, "side": side,
                   "box": [round(x0), round(y0), round(x1), round(y1)]})


# ----------------------------------------------------------------------------- views

setup_render(SAMPLES)
world_root = empty("world_root")

if VIEW == "hero":
    g = glasses(world_root)
    g.rotation_euler = (math.radians(-4), 0, math.radians(-8))
    # cable from the left temple tip down to the belt pack
    bpy.context.view_layer.update()
    tip = g.matrix_world @ Vector((HINGE_X, FD / 2 + 9 + 141, HINGE_Z - 31))
    tube("cable_run", [tuple(tip), tuple(tip + Vector((3, 20, -40))), tuple(tip + Vector((20, 45, -88))),
                       (150, 250, -115), (178, 275, -108), (192, 300, -96)], 1.7, CABLE, world_root, 10)
    belt_pack(world_root, (265, 345, -118), math.radians(-28))
    floor(-118)
    studio((0, 40, -10))
    camera((250, -360, 80), (-25, 50, -30), lens=46, dof=5.6)

elif VIEW == "exploded":
    g = glasses(world_root, explode=1.0)
    floor(-90)
    studio((0, 0, 0))
    camera((360, -560, 260), (0, 10, -4), lens=55)
    names = {o.name: o for o in g.children_recursive}
    label(names["uv400_film"], "UV400 film", side="left")
    label(names["polarizer"], "Polarizer", side="left")
    label(names["lcd"], "Transparent mono LCD", side="left")
    label(names["camera"], "Wide-angle camera", side="left")
    label(names["front_frame"], "Front frame (3D printed)", side="right")
    label(names["temple1"], "Temple with cable housing", side="above")
    label(names["temple-1"], "Temple", side="above")

elif VIEW == "parts":
    floor(0)
    # glasses parts, laid flat (front faces up)
    flat = Matrix.Rotation(math.radians(90), 4, "X")
    fr = frame_front(world_root)
    fr.matrix_basis = Matrix.Translation((-255, 128, 6)) @ flat
    temples_root = empty("temples_root", parent=world_root)
    for s, x in ((-1, -103), (1, -86)):
        t = temple(f"temple{s}", s, temples_root, (0, 0, 0))
        t.matrix_basis = Matrix.Translation((x, 28, 5.2)) @ Matrix.Rotation(math.radians(-90 * s), 4, "Y")
    layers = (("uv400_film", 0.3, UV_FILM, (-255, 58, 1)), ("polarizer", 0.4, POLARIZER, (-255, -16, 1)),
              ("lcd", 1.8, LCD, (-255, -98, 2)))
    lay = {}
    for name, t, m, pos in layers:
        lay[name] = visor_layer(name, WIN_W - 0.6, WIN_H - 0.6, t, m, world_root, (0, 0, 0), flex=(name == "lcd"))
        lay[name].matrix_basis = Matrix.Translation(pos) @ flat
    cam_mod = camera_board(world_root, (-112, -22, 0))
    drv = driver_board(world_root, (-112, -128, 0))
    jet = jetson(world_root, (45, 100, 0))
    bat = battery(world_root, (45, -45, 0))
    case = belt_pack(world_root, (232, 100, 0))
    cab = cable_coil(world_root, (232, -50, 0))
    studio((0, 0, 0), 1100)
    camera((0, -60, 1500), (0, 8, 0), lens=50, ortho=770)
    label(fr, "Front frame (3D printed)", "$25 with the case")
    label(temples_root, "Temples x2", "")
    label(lay["uv400_film"], "UV400 film", "$15 with polarizer")
    label(lay["polarizer"], "Polarizer", "")
    label(lay["lcd"], "Transparent mono LCD", "$65 with driver")
    label(cam_mod, "Wide-angle camera", "$30")
    label(drv, "LCD driver board (HDMI)", "with the LCD")
    label(jet, "NVIDIA Jetson Orin Nano", "$249")
    label(bat, "Battery pack (USB-C PD)", "$40")
    label(case, "Belt pack case (3D printed)", "")
    label(cab, "Cable to the glasses", "$25 cables, misc")

else:
    raise SystemExit(f"unknown view {VIEW}")

scene.render.filepath = OUT
if os.environ.get("ORDANA_BLEND"):
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(os.environ["ORDANA_BLEND"]))
    if os.environ.get("ORDANA_NO_RENDER"):
        raise SystemExit(0)
bpy.ops.render.render(write_still=True)
with open(os.path.splitext(OUT)[0] + ".labels.json", "w") as f:
    json.dump({"view": VIEW, "width": WIDTH, "height": HEIGHT, "product": PRODUCT, "labels": LABELS}, f, indent=1)
print("wrote", OUT)

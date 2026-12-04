# Basin Exploded, step 3: render the five floating sheets in Blender, headless on the mini.
# blender -b --python render.py -- <work_dir> <out.png> <pixels_per_mile> <samples>
# Reads scene.json and the per-sheet meshes and textures written by prep.py. Orthographic camera from the
# south-southwest, 25 degrees above the horizon; transparent background; Standard view transform.
# The surfaces are matte: each sheet's colour is multiplied by a diffuse light computed in the material
# (key, fill and ambient from settings.json, ambient with occlusion from the sheet itself),
# so no sheet shades another and nothing casts a shadow.
import bpy, sys, os, json, math
import numpy as np
from mathutils import Matrix, Vector
argv = sys.argv[sys.argv.index('--') + 1:]
WORK, OUT, PPM, SAMPLES = argv[0], argv[1], float(argv[2]), int(argv[3])
scene = json.load(open(os.path.join(WORK, 'scene.json')))
SET = {s['key']: s['value'] for s in json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'settings.json')))['settings']}
AZ, EL = math.radians(scene['camera']['azimuth']), math.radians(scene['camera']['elevation'])   # the camera prep.py laid the scene out for
R = Vector((math.cos(AZ), -math.sin(AZ), 0)); U = Vector((math.sin(AZ) * math.sin(EL), math.cos(AZ) * math.sin(EL), math.cos(EL)))
D = Vector((math.sin(AZ) * math.cos(EL), math.cos(AZ) * math.cos(EL), -math.sin(EL)))
def toward(az_deg, el_deg):   # unit vector pointing at a light, from compass azimuth and elevation
    a, e = math.radians(az_deg), math.radians(el_deg)
    return (math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e))
KEY, FILL = toward(SET['light.key.azimuth'], SET['light.key.elevation']), toward(SET['light.fill.azimuth'], SET['light.fill.elevation'])
AMBIENT, KEY_S, FILL_S = SET['light.ambient'], SET['light.key.strength'], SET['light.fill.strength']
AO_DIST = 14.0
INK = (0.0156, 0.0212, 0.0241)   # #22282B in linear light
TAN = (0.462, 0.347, 0.238)      # #B59F86 in linear light

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene

def lit_material(name, image=None, colour=None):
    m = bpy.data.materials.new(name); m.use_nodes = True; nt = m.node_tree; nt.nodes.clear()
    N = nt.nodes.new; L = nt.links.new
    out = N('ShaderNodeOutputMaterial'); em = N('ShaderNodeEmission'); geo = N('ShaderNodeNewGeometry')
    def lambert(vec, strength):
        dot = N('ShaderNodeVectorMath'); dot.operation = 'DOT_PRODUCT'; dot.inputs[1].default_value = vec
        L(geo.outputs['Normal'], dot.inputs[0])
        mx = N('ShaderNodeMath'); mx.operation = 'MAXIMUM'; mx.inputs[1].default_value = 0.0; L(dot.outputs['Value'], mx.inputs[0])
        mu = N('ShaderNodeMath'); mu.operation = 'MULTIPLY'; mu.inputs[1].default_value = strength; L(mx.outputs[0], mu.inputs[0])
        return mu
    ao = N('ShaderNodeAmbientOcclusion'); ao.only_local = True; ao.samples = 16; ao.inputs['Distance'].default_value = AO_DIST
    amb = N('ShaderNodeMath'); amb.operation = 'MULTIPLY'; amb.inputs[1].default_value = AMBIENT; L(ao.outputs['AO'], amb.inputs[0])
    s1 = N('ShaderNodeMath'); s1.operation = 'ADD'; L(amb.outputs[0], s1.inputs[0]); L(lambert(KEY, KEY_S).outputs[0], s1.inputs[1])
    s2 = N('ShaderNodeMath'); s2.operation = 'ADD'; L(s1.outputs[0], s2.inputs[0]); L(lambert(FILL, FILL_S).outputs[0], s2.inputs[1])
    mul = N('ShaderNodeVectorMath'); mul.operation = 'SCALE'; L(s2.outputs[0], mul.inputs['Scale'])
    if image:
        tex = N('ShaderNodeTexImage'); tex.image = bpy.data.images.load(image); tex.interpolation = 'Cubic'; tex.extension = 'EXTEND'
        L(tex.outputs['Color'], mul.inputs[0])
    else:
        rgbn = N('ShaderNodeRGB'); c = [v ** 2.2 for v in colour]; rgbn.outputs[0].default_value = (c[0], c[1], c[2], 1)
        L(rgbn.outputs[0], mul.inputs[0])
    L(mul.outputs[0], em.inputs['Color']); L(em.outputs[0], out.inputs['Surface'])
    return m

for s in scene['sheets']:
    d = np.load(os.path.join(WORK, s['key'] + '.npz'))
    verts, quads, mat, uv, ntop = d['verts'], d['quads'], d['mat'], d['uv'], int(d['ntop'])
    me = bpy.data.meshes.new(s['key'])
    me.vertices.add(len(verts)); me.vertices.foreach_set('co', verts.ravel())
    me.loops.add(quads.size); me.loops.foreach_set('vertex_index', quads.ravel())
    me.polygons.add(len(quads)); me.polygons.foreach_set('loop_start', np.arange(0, quads.size, 4, dtype=np.int32))
    me.polygons.foreach_set('loop_total', np.full(len(quads), 4, dtype=np.int32))
    me.polygons.foreach_set('material_index', mat)
    me.polygons.foreach_set('use_smooth', mat == 0)       # the top is smooth, the cut edge flat
    uvl = me.uv_layers.new(name='uv'); uvl.data.foreach_set('uv', uv[quads.ravel()].ravel())
    me.update(calc_edges=True); me.validate()
    me.materials.append(lit_material(s['key'], image=os.path.join(WORK, s['key'] + '.png')))
    me.materials.append(lit_material(s['key'] + '_edge', colour=s['wall_colour']))
    ob = bpy.data.objects.new(s['key'], me); sc.collection.objects.link(ob)
    print('mesh', s['key'], len(verts), flush=True)

# The plumb line under Watford City: a thin rod from the ground to the basement, ink, and light tan where it
# passes in front of the dark Bakken sheet
def emit(name, c):
    m = bpy.data.materials.new(name); m.use_nodes = True; m.node_tree.nodes.clear()
    e = m.node_tree.nodes.new('ShaderNodeEmission'); e.inputs['Color'].default_value = (*c, 1)
    o = m.node_tree.nodes.new('ShaderNodeOutputMaterial'); m.node_tree.links.new(e.outputs[0], o.inputs['Surface'])
    return m
ink, tan = emit('ink', INK), emit('tan', TAN)
wx, wy, ztop = scene['sheets'][0]['watford_xyz']; zbot = scene['sheets'][-1]['watford_xyz'][2]
za, zb = scene['plumb_light_z']
radius = 0.6 / 72 * scene['page_mi_per_in'] / 2          # 0.6 pt on the page
for z0, z1, m in ((zbot, za, ink), (za, zb, tan), (zb, ztop, ink)):
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=radius, depth=z1 - z0, location=(wx, wy, (z0 + z1) / 2))
    bpy.context.active_object.data.materials.append(m)

x0, y0, x1, y1 = scene['screen_bbox']
pad = 3.0; x0 -= pad; y0 -= pad; x1 += pad; y1 += pad
w, h = x1 - x0, y1 - y0
cam = bpy.data.cameras.new('cam'); cam.type = 'ORTHO'; cam.ortho_scale = max(w, h); cam.clip_start = 1; cam.clip_end = 5000
co = bpy.data.objects.new('cam', cam)
m = Matrix((R, U, -D)).transposed().to_4x4()
m.translation = R * ((x0 + x1) / 2) + U * ((y0 + y1) / 2) - D * 2000
co.matrix_world = m; sc.collection.objects.link(co); sc.camera = co

sc.render.engine = 'CYCLES'
prefs = bpy.context.preferences.addons['cycles'].preferences
prefs.compute_device_type = 'METAL'; prefs.get_devices()
for dv in prefs.devices: dv.use = True
sc.cycles.device = 'GPU'; sc.cycles.samples = SAMPLES; sc.cycles.use_denoising = False
sc.cycles.use_adaptive_sampling = False; sc.cycles.max_bounces = 0
sc.cycles.pixel_filter_type = 'BLACKMAN_HARRIS'; sc.cycles.filter_width = 1.5
sc.render.film_transparent = True
sc.render.resolution_x, sc.render.resolution_y = round(w * PPM), round(h * PPM); sc.render.resolution_percentage = 100
sc.view_settings.view_transform = 'Standard'; sc.view_settings.look = 'None'
sc.render.image_settings.file_format = 'PNG'; sc.render.image_settings.color_mode = 'RGBA'; sc.render.image_settings.color_depth = '8'
sc.render.filepath = OUT
json.dump({'frame': [x0, y0, x1, y1], 'px': [sc.render.resolution_x, sc.render.resolution_y]}, open(os.path.splitext(OUT)[0] + '.json', 'w'))
bpy.ops.render.render(write_still=True)

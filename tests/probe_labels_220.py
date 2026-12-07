from array import array
import bpy,blf,gpu
from mathutils import Matrix
print('font docs',blf.size.__doc__,blf.position.__doc__,blf.dimensions.__doc__,blf.color.__doc__)
print('gpu class',gpu.types.GPUOffScreen.__doc__,gpu.types.GPUFrameBuffer.read_color.__doc__,gpu.types.Buffer.__doc__)
print('gpu state', [(name,hasattr(gpu.state,name)) for name in ('blend_get','blend_set','viewport_get','viewport_set','active_framebuffer_get')])
print('image',bpy.data.images.load.__doc__,[(name, hasattr(bpy.types.Image,name) or name in bpy.types.Image.bl_rna.properties) for name in ('pixels','save','filepath_raw','alpha_mode','colorspace_settings','update')])
def run():
    try:
        area=next(a for a in bpy.context.window.screen.areas if a.type=="VIEW_3D")
        region=next(r for r in area.regions if r.type=="WINDOW")
        with bpy.context.temp_override(area=area,region=region):
            surface=gpu.types.GPUOffScreen(128,64)
            with surface.bind():
                frame=gpu.state.active_framebuffer_get()
                frame.clear(color=(0,0,0,0))
                with gpu.matrix.push_pop():
                    gpu.matrix.load_matrix(Matrix.Identity(4))
                    gpu.matrix.load_projection_matrix(Matrix(((2/128,0,0,-1),(0,2/64,0,-1),(0,0,-1,0),(0,0,0,1))))
                    gpu.state.blend_set('ALPHA')
                    blf.size(0, 17)
                    blf.color(0,1,.2,.5,1)
                    blf.position(0,5,8,0)
                    blf.draw(0,'Cube.001 café')
                    read=frame.read_color(0,0,128,64,4,0,'UBYTE')
                    read.dimensions=128*64*4
                    data=bytearray(read.to_list())
                    print('alpha',sum(x>0 for x in data[3::4]),max(data[3::4]),flush=True)
                    gpu.state.blend_set('NONE')
            surface.free()
    finally:
        bpy.ops.wm.quit_blender()
bpy.app.timers.register(run,first_interval=.6)

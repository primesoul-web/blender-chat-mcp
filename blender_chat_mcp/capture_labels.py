"""Draw legible object names in a PNG using Blender's in-process font renderer."""
from array import array

import bpy
from mathutils import Matrix


def annotate(path, positions, candidates):
    """Return an annotated path and drawn labels, or raise for the data-only fallback."""
    import blf
    import gpu

    wanted = [(name, positions[name]["xy"]) for name in candidates
              if name in positions and positions[name]["in_view"]]
    if not wanted:
        return path, []
    if not hasattr(gpu.types, "GPUOffScreen") or not hasattr(gpu.matrix, "push_pop_projection"):
        raise ValueError("Capture labels need Blender's offscreen font renderer.")
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        width, height = image.size
        if width < 48 or height < 26:
            return path, []
        surface = gpu.types.GPUOffScreen(width, height)
        try:
            layer = _rasterize(surface, blf, gpu, wanted, width, height)
        finally:
            surface.free()
        if not layer:
            return path, []
        pixels = array("f", [0]) * (width * height * 4)
        image.pixels.foreach_get(pixels)
        for _, (left, bottom, cols, rows), overlay in layer:
            for y in range(rows):
                dst = ((bottom + y) * width + left) * 4
                src = y * cols * 4
                for x in range(cols):
                    alpha = overlay[src + 3] / 255
                    if alpha:
                        for rgb in range(3):
                            pixels[dst + rgb] = overlay[src + rgb] / 255 + pixels[dst + rgb] * (1 - alpha)
                    dst += 4
                    src += 4
        image.pixels.foreach_set(pixels)
        image.update()
        output = path.with_name("labeled.png")
        image.filepath_raw = str(output)
        image.file_format = "PNG"
        image.save()
        if not output.is_file():
            raise ValueError("Could not save the annotated viewport.")
        return output, [name for name, _, _ in layer]
    finally:
        bpy.data.images.remove(image)


def _rasterize(surface, blf, gpu, wanted, width, height):
    font = 0
    font_size = min(23, max(12, round(width / 55)))
    try:
        blf.size(font, font_size)
    except TypeError:
        blf.size(font, font_size, 72)
    projection = Matrix(((2 / width, 0, 0, -1), (0, 2 / height, 0, -1),
                         (0, 0, -1, 0), (0, 0, 0, 1)))
    placed, drawn = [], []
    with surface.bind(), gpu.matrix.push_pop(), gpu.matrix.push_pop_projection():
        framebuffer = gpu.state.active_framebuffer_get()
        framebuffer.clear(color=(0, 0, 0, 0))
        gpu.matrix.load_matrix(Matrix.Identity(4))
        gpu.matrix.load_projection_matrix(projection)
        blend = gpu.state.blend_get() if hasattr(gpu.state, "blend_get") else "NONE"
        gpu.state.blend_set("ALPHA")
        try:
            for name, xy in wanted:
                label = "".join(char if ord(char) >= 32 else " " for char in name)
                label_width, _ = blf.dimensions(font, label)
                if label_width + 8 > width:
                    continue
                x = max(3, min(round(xy[0] * width) + 6, width - int(label_width) - 4))
                row = font_size + 7
                anchor = round(xy[1] * height) + 6
                for shift in (0, row, -row, row * 2, -row * 2, row * 3, -row * 3):
                    y = max(6, min(anchor + shift, height - font_size - 4))
                    box = (x - 2, y - 5, min(width - x + 2, int(label_width) + 6),
                           min(height - y + 5, row + 3))
                    if not any(_overlap(box, other) for other in placed):
                        break
                else:
                    continue
                placed.append(box)
                blf.color(font, 0.025, 0.025, 0.025, 1)
                for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    blf.position(font, x + dx, y + dy, 0)
                    blf.draw(font, label)
                blf.color(font, 1, 1, 1, 1)
                blf.position(font, x, y, 0)
                blf.draw(font, label)
                buffer = framebuffer.read_color(*box, 4, 0, "UBYTE")
                buffer.dimensions = box[2] * box[3] * 4
                drawn.append((name, box, bytearray(buffer.to_list())))
        finally:
            gpu.state.blend_set(blend)
    return drawn


def _overlap(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah

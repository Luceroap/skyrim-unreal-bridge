"""How big an upscaled texture is allowed to get.

The live editor keeps a CPU copy of every resident mip. Upscaling a 1024 map to 2048
quadruples that copy, and most Skyrim textures are already 2K or 4K. This helper is
the cap used by tools/upscale_textures.py. No image libraries, so tests can import it.
"""


def output_size(width, height, scale, max_out):
    """Return (width, height) to write, or None to leave the file alone.

    None means the source is already at the cap, or a scaled image would not end up
    larger than the source. When the scaled image would pass max_out, the result is
    shrunk so its longest side is max_out (aspect kept). max_out 0 disables the cap.
    """
    width, height = int(width), int(height)
    if width < 1 or height < 1 or scale < 1:
        return None
    if max_out and max(width, height) >= int(max_out):
        return None
    ow = int(width * scale)
    oh = int(height * scale)
    if max_out and max(ow, oh) > int(max_out):
        s = float(max_out) / float(max(ow, oh))
        ow = max(1, int(round(ow * s)))
        oh = max(1, int(round(oh * s)))
    if max(ow, oh) <= max(width, height):
        return None
    return ow, oh

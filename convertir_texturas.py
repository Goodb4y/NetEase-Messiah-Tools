# Convert Blood Strike textures (.6) to PNG.  Needs: py -m pip install lz4 pillow texture2ddecoder
import os, sys, struct
import lz4.block, texture2ddecoder
from PIL import Image

def largest_level(d):
    """Return (width, height, BC7 blocks) of the biggest mip level, or None."""
    if d[:5] != b'\x02\x02\x02\x01\x01':
        return None
    best, pos = None, 40
    while pos + 20 <= len(d):
        rec, w, h, _, size = struct.unpack_from('<IHHII', d, pos)
        tag = d[pos + 16 : pos + 20]
        if rec < 20 or tag not in (b'NNNN', b'ZZZ4'):
            break
        if size == ((w + 3) // 4) * ((h + 3) // 4) * 16 and (not best or w * h > best[0] * best[1]):
            best = (w, h, tag, d[pos + 20 : pos + rec], size)
        pos += rec
    if not best:
        return None
    w, h, tag, data, size = best
    if tag == b'ZZZ4':
        data = lz4.block.decompress(data[4:], uncompressed_size=size)
    return w, h, data[:size]

def convert(src, dst):
    with open(src, 'rb') as f:
        level = largest_level(f.read())
    if not level:
        return False
    w, h, blocks = level
    pixels = texture2ddecoder.decode_bc7(blocks, w, h)
    image = Image.frombytes('RGBA', (w, h), pixels, 'raw', 'BGRA')
    image.convert('RGB').save(dst)
    # Alpha usually holds a material mask, so it is saved apart instead of as transparency
    alpha = image.getchannel('A')
    if alpha.getextrema() != (255, 255):
        alpha.save(dst[:-4] + '_alpha.png')
    return True

def main():
    source = input('Folder with the extracted files: ').strip().strip('"')
    target = input('Output folder for PNG (Enter = png): ').strip().strip('"') or 'png'
    if not os.path.isdir(source):
        sys.exit('Folder not found.')
    ok = errors = 0
    for root, _, files in os.walk(source):
        for name in files:
            src = os.path.join(root, name)
            dst = os.path.join(target, os.path.relpath(src, source) + '.png')
            try:
                with open(src, 'rb') as f:
                    if f.read(5) != b'\x02\x02\x02\x01\x01':
                        continue
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                if convert(src, dst):
                    ok += 1
                    print(f'\r -> {ok} textures converted', end='')
            except Exception as e:
                errors += 1
                print(f'\n[ERROR] {src}: {e}')
    print(f'\nDone: {ok} converted, {errors} errors.')

if __name__ == '__main__':
    try:
        main()
    except SystemExit as e:
        print(e)
    finally:
        input('\nPress ENTER to close...')

import os
from PIL import Image, ImageChops, ImageStat
import requests
from io import BytesIO

# Based on https://gist.github.com/BigglesZX/4016539 (but adapted to be a
# generator that yields frames instead of a function that saves out frames)

def analyseImage(im):
    '''
    Pre-process pass over the image to determine the mode (full or additive).
    Necessary as assessing single frames isn't reliable. Need to know the mode
    before processing all frames.
    '''
    results = {
        'size': im.size,
        'mode': 'full',
    }
    try:
        while True:
            if im.tile:
                tile = im.tile[0]
                update_region = tile[1]
                update_region_dimensions = update_region[2:]
                if update_region_dimensions != im.size:
                    results['mode'] = 'partial'
                    break
            im.seek(im.tell() + 1)
    except EOFError:
        pass
    im.seek(0)
    return results


def getFrames(im):
    '''
    Iterate the GIF, extracting each frame.
    '''
    mode = analyseImage(im)['mode']

    last_frame = im.convert('RGBA')

    try:
        while True:
            new_frame = Image.new('RGBA', im.size)

            '''
            Is this file a "partial"-mode GIF where frames update a region of a different size to the entire image?
            If so, we need to construct the new frame by pasting it on top of the preceding frames.
            '''
            if mode == 'partial':
                new_frame.paste(last_frame)

            new_frame.paste(im, (0,0), im.convert('RGBA'))
            yield new_frame

            last_frame = new_frame
            im.seek(im.tell() + 1)
    except EOFError:
        pass


def getDeltas(source):
    # source is either a URL or the already downloaded bytes of a GIF
    data = source if isinstance(source, bytes) else requests.get(source).content
    im = Image.open(BytesIO(data))

    prevFrame = ''
    deltas = []

    for (i, frame) in enumerate(getFrames(im)):
        if prevFrame == '':
            prevFrame = frame
            continue

        assert prevFrame.mode == frame.mode, "Different kinds of images."
        assert prevFrame.size == frame.size, "Different sizes."

        # total difference over all pixels and channels, done inside Pillow for speed
        dif = sum(ImageStat.Stat(ImageChops.difference(prevFrame, frame)).sum)

        ncomponents = prevFrame.size[0] * prevFrame.size[1] * 3
        deltas.append((dif / 255.0 * 100) / ncomponents)

        prevFrame = frame

    return deltas

'''
Look for rapid flashing in any sizeable part of a GIF, however small each
change is when averaged over the whole picture.

Loosely based on the WCAG "three flashes" guideline. It is not a certified
photosensitivity test.
'''
from io import BytesIO

from PIL import Image

import config
from extract import getFrames


def getDurations(data):
    im = Image.open(BytesIO(data))
    durations = []
    for i in range(getattr(im, 'n_frames', 1)):
        im.seek(i)
        im.load()
        duration = im.info.get('duration', 0)
        # viewers play frames with (almost) no delay at 100 ms
        durations.append(duration if duration > 10 else 100)
    return durations


def brightness(pixel):
    r, g, b = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
               for c in (value / 255.0 for value in pixel)]
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def getChanges(series):
    '''Indexes where brightness has swung up or down by a noticeable amount.'''
    changes = []
    reference = series[0]
    direction = 0
    for i, value in enumerate(series):
        swung = abs(value - reference) >= config.brightness_change and min(value, reference) < 0.8
        rising = value > reference
        if swung and direction != (1 if rising else -1):
            changes.append(i)
            direction = 1 if rising else -1
            reference = value
        elif (direction == 1 and rising) or (direction == -1 and value < reference):
            reference = value
    return changes


def isFlashing(data, changes_per_second=config.changes_per_second,
               flashing_cells=config.flashing_cells):
    durations = getDurations(data)
    if len(durations) < 2:
        return False

    # shrink each frame to a grid, so each cell is one section of the picture
    frames = [[brightness(p) for p in frame.convert('RGB').resize((8, 8), Image.BOX).getdata()]
              for frame in getFrames(Image.open(BytesIO(data)))]

    # GIFs loop, so a short one keeps flashing for as long as it is on screen
    repeats = 1 + int(2000 // sum(durations))
    frames = frames * repeats
    durations = durations * repeats
    starts = [sum(durations[:i]) for i in range(len(durations))]

    flashing = 0
    for cell in zip(*frames):
        times = [starts[i] for i in getChanges(cell)]
        first = 0
        for last, time in enumerate(times):
            while time - times[first] >= 1000:
                first += 1
            if last - first + 1 > changes_per_second:
                flashing += 1
                break

    return flashing >= flashing_cells

"""Optional image processing, based on what the official app does before printing.

Each effect takes a print sized RGB image and returns a new one. Pass one as the
process argument of Ivy2Printer.print() or image.prepare_image().
"""

import math

from PIL import Image, ImageChops, ImageFilter

from .image import (
    PRINT_FINAL_HEIGHT,
    PRINT_FINAL_WIDTH,
    PRINT_START_HEIGHT,
    PRINT_START_WIDTH
)

# a higher size is more accurate but slower
TONE_TABLE_SIZE = 33
# the range of contrast that gets adjusted, see tone()
TONE_MIN_KEY = 0.014
TONE_MAX_KEY = 0.1

SHARPEN_AMOUNT = 8
SHARPEN_LIMIT = 42.5

# the channel values that dithering can use
DITHER_RED_MIN = 96
DITHER_RED_LEVELS = [0, *range(DITHER_RED_MIN, 256)]
DITHER_BLUE_LEVELS = [0, 64, 128, 192, 255]


def canon_mini(image):
    """Applies every effect in the same order as the official app."""

    return dither(sharpen(tone(image)))


def tone(image):
    """Adjusts the brightness curve to suit the image, keeping the hues.

    Images that look like graphics, or that wouldn't benefit, are returned unchanged.
    """

    pixel_count = image.width * image.height
    colors = image.getcolors(pixel_count)

    if _is_graphic(colors):
        return image

    # combine the linear brightness of every pixel
    linear = [_to_linear(value / 255) for value in range(256)]
    log_total = 0
    darkest = 1
    brightest = 0

    for count, (r, g, b) in colors:
        luminance = _get_luminance(linear[r], linear[g], linear[b])
        # the tiny offset avoids log(0) for black pixels
        log_total += count * math.log(luminance + 1.4e-45)
        darkest = min(darkest, luminance)
        brightest = max(brightest, luminance)

    # a single brightness has no contrast to adjust
    if darkest == brightest:
        return image

    log_average = log_total / pixel_count
    log_brightest = math.log(brightest)
    # how far the average is below the brightest; 87.34 is -log() of the smallest float
    key = (log_brightest - log_average) / (log_brightest + 87.34)

    if not TONE_MIN_KEY <= key <= TONE_MAX_KEY:
        return image

    average = math.exp(log_average)
    contrast = 0.3 + 0.7 * key ** 1.4

    def compress(luminance):
        adaptation = 0.1 * luminance + 0.9 * average
        return luminance / (luminance + (math.exp(6) * adaptation) ** contrast)

    low = compress(darkest)
    high = compress(brightest)

    def adjust(r, g, b):
        r, g, b = _to_linear(r), _to_linear(g), _to_linear(b)
        luminance = _get_luminance(r, g, b)

        if luminance == 0:
            return 0, 0, 0

        # stretch the result to the full range, then scale the channels to match
        target = (compress(luminance) - low) / (high - low)
        scale = target / luminance

        return _from_linear(r * scale), _from_linear(g * scale), _from_linear(b * scale)

    # calculating every pixel is slow, so let Pillow interpolate from a small table
    return image.filter(ImageFilter.Color3DLUT.generate(TONE_TABLE_SIZE, adjust))


def sharpen(image):
    """Sharpens the brightness, leaving the colors alone."""

    # the final image is stretched vertically, so its rows are closer together on
    # paper than its columns
    row_step = (PRINT_FINAL_WIDTH / PRINT_START_WIDTH) / (PRINT_FINAL_HEIGHT / PRINT_START_HEIGHT)

    weights = [
        math.exp(-(x ** 2 + (y * row_step) ** 2) / 2)
        for y in (-1, 0, 1)
        for x in (-1, 0, 1)
    ]
    total = sum(weights)
    blur_kernel = [weight / total for weight in weights]

    # blur + (original - blur) * amount, combined into one kernel to avoid rounding
    # the small differences before they are amplified
    sharp_kernel = [(1 - SHARPEN_AMOUNT) * weight for weight in blur_kernel]
    sharp_kernel[4] += SHARPEN_AMOUNT

    _, cb, cr = image.convert("YCbCr").split()
    # the Y from the conversion above is not rounded correctly, which would be amplified
    y = image.convert("L")

    blurred = y.filter(ImageFilter.Kernel((3, 3), blur_kernel, scale=1))
    sharpened = y.filter(ImageFilter.Kernel((3, 3), sharp_kernel, scale=1))

    # limit the change so that strong edges don't get halos
    lowest = blurred.point([max(0, round(i - SHARPEN_LIMIT)) for i in range(256)])
    highest = blurred.point([min(255, round(i + SHARPEN_LIMIT)) for i in range(256)])
    sharpened = ImageChops.lighter(lowest, ImageChops.darker(highest, sharpened))

    return Image.merge("YCbCr", (sharpened, cb, cr)).convert("RGB")


def dither(image):
    """Limits red and blue to certain levels, using patterns of dots for those in between."""

    red, green, blue = image.split()

    # Pillow's color matching is too coarse for the brighter reds, which don't need
    # dithering anyway
    keep_red = red.point([255 if value >= DITHER_RED_MIN else 0 for value in range(256)])
    red = Image.composite(red, _dither_channel(red, DITHER_RED_LEVELS), keep_red)
    blue = _dither_channel(blue, DITHER_BLUE_LEVELS)

    return Image.merge("RGB", (red, green, blue))


def _dither_channel(channel, levels):
    # Pillow can only dither to a palette, so use one with a grey for each level
    palette = Image.new("P", (1, 1))
    # fill the unused entries, as they would otherwise add black as a level
    padded_levels = levels + levels[-1:] * (256 - len(levels))
    palette.putpalette([level for level in padded_levels for _ in range(3)])

    grey = Image.merge("RGB", (channel, channel, channel))
    dithered = grey.quantize(palette=palette, dither=Image.Dither.FLOYDSTEINBERG)

    return dithered.convert("RGB").getchannel("R")


def _is_graphic(colors):
    """Graphics have a few brightness levels that are far more common than those around them."""

    histogram = [1] * 766
    for count, color in colors:
        histogram[sum(color)] += count

    peaks = sum(
        histogram[i] > 50 * max(histogram[i - 1], histogram[i + 1])
        for i in range(10, 757)
    )

    return 1 <= peaks <= 10


def _get_luminance(r, g, b):
    return 0.2126729 * r + 0.7151522 * g + 0.072175 * b


def _to_linear(value):
    """Converts an sRGB channel (0 to 1) to linear light."""

    if value <= 0.04045:
        return value / 12.92
    return ((value + 0.055) / 1.055) ** 2.4


def _from_linear(value):
    """Converts linear light to an sRGB channel, limited to between 0 and 1."""

    value = min(1, max(0, value))

    if value <= 0.0031308:
        return value * 12.92
    return 1.055 * value ** (1 / 2.4) - 0.055

import math
from io import BytesIO

from PIL import Image, ImageChops, ImageFilter

PRINT_START_WIDTH = 1280
PRINT_START_HEIGHT = 1920

PRINT_FINAL_WIDTH = 640
PRINT_FINAL_HEIGHT = 1616

SHARPEN_AMOUNT = 8
SHARPEN_LIMIT = 42.5


def prepare_image(path, auto_crop=True, quality=90, preview=False, sharpen=False):
    image = Image.open(path, "r")
    width, height = image.size

    # determine the scale needed to reach the target dimensions
    if auto_crop:
        scale_factor = max(PRINT_START_WIDTH / width, PRINT_START_HEIGHT / height)
    else:
        scale_factor = min(PRINT_START_WIDTH / width, PRINT_START_HEIGHT / height)

    scaled_width = int(width * scale_factor)
    scaled_height = int(height * scale_factor)

    if scaled_width != width or scaled_height != height:
        image = image.resize(
            (scaled_width, scaled_height), Image.Resampling.LANCZOS
        )

    offset = (
        (PRINT_START_WIDTH - scaled_width) // 2,
        (PRINT_START_HEIGHT - scaled_height) // 2
    )

    out_image = Image.new("RGB", (PRINT_START_WIDTH, PRINT_START_HEIGHT))
    out_image.paste(image, offset)

    # skip the final transformation for preview mode
    if not preview:
        out_image = out_image.resize(
            (PRINT_FINAL_WIDTH, PRINT_FINAL_HEIGHT), 
            Image.Resampling.LANCZOS
        )

        if sharpen:
            out_image = sharpen_image(out_image)

        out_image = out_image.rotate(180.0)

    with BytesIO() as out_stream:
        # subsampling 0 (4:4:4) keeps the full color resolution
        out_image.save(out_stream, format="JPEG", quality=quality, subsampling=0)
        return out_stream.getvalue()


def sharpen_image(image):
    """Sharpens the brightness of a print sized image, leaving the colors alone."""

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

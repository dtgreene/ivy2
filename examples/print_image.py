from pathlib import Path

from ivy2 import Ivy2Printer, image

PRINTER_MAC = "XX:XX:XX:XX:XX:XX"
TEST_IMAGE = Path(__file__).parent.parent / "assets" / "test_image.jpg"


def print_shrek():
    printer = Ivy2Printer()
    printer.connect(PRINTER_MAC)

    try:
        printer.print(str(TEST_IMAGE))
    finally:
        printer.disconnect()


def preview_image(image_path, output_path="preview_image.jpeg"):
    """Get a preview of what the printed image will look like."""

    image_data = image.prepare_image(image_path, True, 100, True)

    with open(output_path, "wb") as file:
        file.write(image_data)


if __name__ == '__main__':
    print_shrek()


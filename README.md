# Ivy 2

![20230516_133925](https://github.com/dtgreene/ivy2/assets/24302976/1e9d4931-caf8-4aab-a176-1239dbba6856)


A Python API to control the [Canon Ivy 2 mini photo printer](https://www.usa.canon.com/shop/p/ivy-2-mini-photo-printer).

### Installation steps (Raspberry PI)

1. Install deb packages
```
sudo apt install bluetooth bluez
```

2. Install the package (you may need to create a [virtual environment](https://docs.python.org/3/library/venv.html) first)
```
pip install -e .
```

3. Disable legacy pairing

This will need to be done each time the computer reboots.  Otherwise you may get an "Invalid exchange" error when trying to connect with the printer.

```
sudo hciconfig 0 sspmode 0
```

4. Pair with the printer

This only needs to be done the first time.  

Start the BlueZ CLI 
```
bluetoothctl
```

If this is your first time messing with Bluetooth on the PI, first register an agent:
- `agent on`
- `default-agent`

Turn on the printer and wait about 30 seconds. Then enable scanning:
- `scan on`

You should start to see local Bluetooth devices popping up.  Most of the devices will just show a mac address but the printer should have the name listed as well making it easy to spot.  You should see something like this:

```
[NEW] Device 04:7F:0E:B7:46:0B Canon (46:0B) Mini Printer
             ^ mac address
```

Once you've located the printer, take note of the mac address and attempt to pair:
- `pair <mac-addr>`
- `trust <mac-addr>`

You can now disable scanning and exit the BlueZ CLI:
- `scan off`
- `exit`

### Installation steps (Windows)

1. Install the package (you may need to create a [virtual environment](https://docs.python.org/3/library/venv.html) first)
```
pip install -e .
```

2. Pair with the printer

Turn on the printer, then add it from the Windows Bluetooth settings.

3. Find the mac address

Run this in PowerShell.  The mac address is the 12 characters after `DEV_`; add a colon between each pair when using it (e.g. `04:7F:0E:B7:46:0B`).
```
Get-PnpDevice -Class Bluetooth -FriendlyName "*Mini Printer*" | Select-Object FriendlyName, InstanceId
```

### Usage

See [print_image.py](examples/print_image.py) for basic usage.  Set `PRINTER_MAC` to your printer's mac address, then run:
```
python examples/print_image.py
```

Images are only cropped, resized and converted to the JPEG format the printer expects.  To process the image as well, pass a function that takes and returns a Pillow image.  [effects.py](ivy2/effects.py) has tone adjustment, sharpening and dithering similar to the official app:
```python
from ivy2 import effects

# all of them, in the same order as the official app
printer.print("photo.jpg", process=effects.canon_mini)

# or a single effect: tone, sharpen or dither
printer.print("photo.jpg", process=effects.sharpen)
```

If you pass `bytes` instead of a path, they are sent to the printer as they are and `process` is not used.

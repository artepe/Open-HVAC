# Ouflex integrated display: firmware and start image

Observed on one Ouflex EK1 bench unit (device 2.3.3, platform 1.8.6, application EK1 1.1.2,
integrated display firmware 2.3.2) on 2026-12-14. Other models and versions may differ.

## Result

A custom start image was installed on the physical integrated display with the
manufacturer's display update procedure. The display accepted the transfer, the controller
restarted normally, device and application versions were unchanged, and the operator saw the
new image at start-up, also after a power cycle.

The [31 December follow-up](../research/DISPLAY-2026-12-31.md) shows how
the same image can appear inside a menu in emulation. It also documents
the LCD data format and the limits of the live controller checks.

## Where the start image lives

The start image is not a separate resource. It is part of the display firmware.

* The integrated display is its own microcontroller (ARM7, raw firmware image, version marker
  `VER_2.3.2_END`). Ouflex Tool ships it as `swversions/Binaries/UI.bin` (311,724 bytes).
* The firmware contains one full-screen image: an uncompressed 240 x 64, 4-bit, bottom-up BMP
  of 7,798 bytes at file offset 25164. In UI 2.3.2 it shows the text `STARTING`. It is not a
  manufacturer logo. The other 41 embedded BMPs are icons (16 x 16 and smaller) and one 56 x 34
  house symbol. A raw 1-bit render of the whole image showed no other full-screen picture.
* No checksum covering the image was found. The ARM vector checksum word (offset 0x14) is
  `0xFFFFFFFF` in the vendor file. The controller side does not inspect the file.
* `ExtHMIFirm*.bin` files (2.5.4, 2.10.2, 3.0.1, 4.0.92) belong to external displays, not to the
  integrated one.

A compatible package is the vendor UI 2.3.2 file with only that 7,798-byte slot replaced by a
BMP with the same header and the same 16-colour palette. In the installed package 7,382 bytes
changed, all inside the slot.

## Manufacturer update path

Reconstructed from Ouflex Tool 2.13.6 (`DeviceConnectionTool` menu "Update UI",
`CDeviceConnection.UpdateUI`, `DeviceFileTransferWrapper.dll` `RPC_Flash`) and from the
controller's own file server and update helper. The tool shows these operator instructions:
put the display into programming mode by holding OK and ESC for a few seconds; the update takes
about two minutes and the display flashes meanwhile.

| Step | Call | Effect |
|---|---|---|
| 1 | DEVICE `0x20000004` proc 6 `runcommand("platform_shutdown.sh")` | Stops the platform and its watchdog supervision. Control stops. |
| 2 | Operator holds OK + ESC on the display | Display bootloader waits for a transfer |
| 3 | DEVICE proc 4 `uploadfile` with operation `UI` | The file server checks a fixed service code sent by Ouflex Tool, stores the file in RAM and runs `/bin/updateui <file>`. It sends the file over `/dev/ttyS1` with XModem-CRC. The reply is `0` when `updateui` succeeds. |
| 4 | DEVICE proc 6 `runcommand("platform.sh")` | Restarts the platform |

DEVICE program procedures (file server dispatch): 0 null, 1 uploadfilepackage,
2 downloadfilepackage, 3 removedevicefolder, 4 uploadfile, 5 downloadfile, 6 runcommand,
7 setflashenv, 8 getflashenv, 9 getdirdata.

`uploadfile` argument (XDR): `string op; union filetype { int kind (1|2); string name };
string; string; string code; opaque data<>`. Ouflex Tool sends `"UI"` for op, union name and
both following strings. Leaving out the union string gives RPC accept status 4 (GARBAGE_ARGS)
before any action.

The same helper binary is installed as `updatekernel`, `updateuboot`, `updateioboard` and
`updateui`. Kernel and U-Boot go to the dataflash, and the I/O board goes over `/dev/ttyS4` with XModem.
Only the UI path was used.

Measured on the bench: transfer 113 s, platform back on new RPC ports about 20 s later.

## Recovery

The display flash cannot be read back over this interface. The recovery image is the vendor
UI 2.3.2 file, sent with the same four steps. If a step is interrupted, run step 4 to restart
the platform. A first attempt that failed at argument decoding left both the display and the
controller unchanged. The platform restarted automatically.

## Not established

* The display bootloader's own checks, if any.
* Behaviour on other display firmware versions or hardware revisions.
* Whether a manufacturer logo shown at another stage exists elsewhere (not in UI 2.3.2).

Vendor binaries and the service code are not included in this repository.

# NIBE F1355-28 AA4-XF4 USB service-port research

Field observation on 2026-12-08 with firmware 9445 and macOS on Apple Silicon. One passive 180-second capture produced 534 bytes in 19 host reads. The port carried ASCII USB host-stack diagnostics. The capture yielded zero verified heat-pump measurements.

## USB enumeration

The device enumerated as **NIBE EMMY COM**, with manufacturer string NIBE, VID:PID **03eb:6119**, USB 2.00, device release 0x0001 and a 12 Mbit/s full-speed link. macOS attached AppleUSBACMControl and AppleUSBACMData and exposed one callout TTY. The heat-pump firmware was identified in the earlier accessory-bus study.

One 67-byte configuration exposes control interface 0 (02/02/01) and data interface 1 (0a/00/00). The CDC functional descriptors report CDC 1.10, call management capabilities 0x01 with data interface 1, ACM capabilities 0x07, and a union from interface 0 to 1.

| Endpoint | Type | Maximum packet | Interval |
| --- | --- | ---: | --- |
| 0x83 | Interrupt IN | 64 bytes | 16 ms |
| 0x01 | Bulk OUT | 64 bytes | 0 |
| 0x82 | Bulk IN | 64 bytes | 0 |

EP0 uses an 8-byte maximum packet. Standard GET_DESCRIPTOR after capture retrieved the device descriptor and public string descriptors. Device qualifier, other-speed and BOS requests returned STALL. Device release 0x0001 is the USB descriptor value.

## Passive capture and RS485 comparison

The TTY reported 9600 8N1 with host input translations and echo disabled. The successful capture used a read-only file descriptor and sent zero application bytes. Driver-level CDC control traffic during open or close was outside the capture. In an initial attempt the TTY returned ENXIO. It was still enumerated and a second attempt completed without a termios-setting call.

The capture contained OHCI, root-hub, connect, disconnect and suspend text, with no verified periodic telemetry. Host read timestamps describe application delivery and can include buffered data. There were no 0x5C / 0xC0 NIBE accessory-frame starts or 0x06 / 0x15 acknowledgements. The previous RS485 framer returned zero frames on these bytes. The sample contained no credible Modbus RTU reads or exceptions. [The separate RS485 study](https://github.com/artepe/Open-HVACBridge-homeassistant/pull/42) observed 773 XOR-checked accessory-bus frames and 11 registers. Its address 11 announcement and register definitions have no verified USB mapping.

The observed text is consistent with a diagnostics console or forwarding channel. The internal implementation and any additional operating mode remain unknown. The legacy Atmel CDC product ID provides USB transport context. It does not identify a NIBE command set. [Microchip AT91 USB CDC implementation](https://ww1.microchip.com/downloads/en/Appnotes/doc6269.pdf)

NIBE documents AA4-XF4 as a service outlet with no specified function. The USB-memory logging menu and the RS485 MODBUS 40 attachment are separately documented. The available documentation did not establish an AA4-XF4 register-read protocol for F1355 firmware 9445. No active register requests or application-level acknowledgements were sent. [F1355 installer manual](https://installer.nibe.eu/download/18.7a0d4d117d0b32b7fde08/1637152118300/F1355%20Installer%20Manual.pdf#page=12) · [F1355 USB-memory menu](https://www.manualslib.com/manual/1811645/Nibe-F1355.html?page=50) · [NIBE MODBUS 40 installer manual](https://www.nibe.eu/assets/documents/21149/031725-9.pdf#page=9)

## Reproduction on macOS

Run the receive-only probe with Python 3.9 or later and use a fresh output directory for each capture.

```sh
python3 tools/nibe_usb_probe.py
python3 tools/nibe_usb_probe.py --capture /path/to/new-capture --seconds 180
```

The first invocation only checks IORegistry. The second requires a single matching device and saves unmodified TTY payload plus timestamped HEX/ASCII. Stop the capture if the appliance reports a fault. Keep capture files local.

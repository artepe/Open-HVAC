# Ouflex Linux console and mini-USB connector

Status 2026-12-22: static analysis, one USB connection test, a read-only look at the live operating
system over the network, and a check of Ouman's own manuals. No boot log was captured for this page. **The mini-USB connector has not enumerated as a USB device. What it carries is unknown.**

Sources:

- **P**: legacy vendor update packages 2.1.9 to 2.3.2 (kernels, file system, scripts)
- **D**: scripts and object files read earlier from the EK1 bench unit (device 2.3.3, platform 1.8.6)
- **A**: Ouflex A 2.13.9 root file system
- **L**: summary of a boot log from another Ouflex. The log itself was not available

## Evidence

| Finding | Source |
|---|---|
| Legacy kernels are 2.6.27 (2013) and 2.6.38 (2014), with the machine name `Atmel AT91RM9200-EK` | P |
| Both contain the default command line `mem=32M console=ttyS0,115200 initrd=0x20410000,3145728 root=/dev/ram0 rw`. U-Boot can override it | P |
| A commented line in the 2.2.5 `rcS` sets `root=/dev/mtdblock0 rootfstype=jffs2 rootflags=noatime console=ttyS0,115200 mem=64M` | P |
| Legacy kernels contain JFFS2 and DataFlash drivers (including AT45DB321) but no UBI or UBIFS | P |
| The updater writes U-Boot to `/dev/mtd4` and the kernel to `/dev/mtd5`; the `rcS` above writes the JFFS2 root to `/dev/mtd0` | D, P |
| Ouflex A has kernel 2.6.38.8, UBIFS on NAND, a DataFlash driver and `console=ttyS0,115200`, with a getty on the console | A |
| The kernels have the AT91 USB device controller driver (`at91_udc`) but no gadget function such as `g_serial`, built in or as a listed module | P, A |
| The kernels also have a USB host driver with PL2303 and FTDI support. A hotplug script restarts the platform when a PL2303 is added or removed | P, A, D |
| `ouflex_usbdev.ko` exposes one GPIO input and one GPIO output through a character device. It is not a serial driver | P, A |
| The boot log shows U-Boot 1.1.6, Linux 2.6.38.8, ARM920T, AT91RM9200, AT45DB321, ttyS0 at 115200 and UBIFS | L |

See the [31 December flash map](../research/FLASH-2026-12-31.md) for the
partition sizes found in both legacy kernels and the limits of identifying
a physical chip from a driver.

### USB connection test

The bench unit's mini-USB connector was cabled to a Mac (macOS 27.2) through a USB hub on 2026-12-22.

- No USB device or serial port appeared, and the kernel log had no connection or failed enumeration.
  All four hub ports reported status 0.
- The same was true during a 5 minute watch in which the operator power-cycled the controller.
- The operator reports that the cable has worked as a data cable with other Ouman controllers. An FT232R
  had worked on two ports of the same hub earlier that day.
- After that watch the Mac logged 38 failed attempts to address a device, between 16:13:47 and 16:24:26
  local time. In four controller restarts the last failure came 26 to 29 s before the start line in the
  watchdog log, whose times were converted with the measured clock offset. None was logged in the
  following 70 minutes, while the application ran. The cable was not checked during that time.

No working USB device has been seen. The timing suggests that the failures came from the Ouflex: early in
boot the connector looks like a connected device, but nothing answers the host. That fits a processor USB
port without a gadget driver. A UART line idling at 3.3 V on a data pin could look the same, so the pins
still need to be measured.

### Serial ports on the bench unit

From the controller's own configuration objects (D):

| Device | Use | Speed |
|---|---|---|
| `ttyS0` | not configured by the application | |
| `ttyS1` | integrated display | 115200 |
| `ttyS2` | serial port 2 (A1, B1) | 9600 |
| `ttyS3` | serial port 3 (A2, B2) | 9600 |
| `ttyS4` | serial port 1 (RJ45), also used for the I/O board update | 19200 |
| `ttyUSB0` | USB serial port for an SMS modem | 9600 |

## Ouman's documented USB connection

Ouman's manuals do not describe the mini-USB as a serial console. In the newer Ouflex AX manual the PC
connects over the USB-C port with the **Ouflex BA Tool** or **Flexiot device scanner**, with DHCP enabled
on the PC and no separate network settings: the USB appears as a network link, not a COM port. The other
USB connector on that device is a host port for a GSM modem. The older Ouflex A manual documents no USB
port, driver or console at all; the device is programmed with the Ouflex BA Tool, and a service code
(*huoltokoodi*) gates backups and manual mode.

So the supported way to connect a PC is the BA Tool over a network link, Ethernet or IP-over-USB, reaching
the same object and property layer this project already uses over Ethernet. It is not an operating-system
shell, and no telnet or SSH is documented. Sources: Ouman Ouflex AX user manual YM0079 and Ouflex A user
manual YM0007A.

## Inferences

- **The boot log is from an Ouflex A, not the legacy generation.** Kernel 2.6.38.8 and UBIFS match A,
  and no examined legacy package has either. Do not apply its memory layout to the EK1 bench unit.
- **The bench unit also has its Linux console on ttyS0 at 115200.** The packages say so and the
  application leaves that port free. Its actual U-Boot environment has not been read.
- **ttyS0 is probably the AT91RM9200 debug unit (DBGU).** This is the usual mapping for the chip.
  The Ouflex board code was not traced. DBGU has only RX and TX.
- **If the mini-USB connector goes straight to the processor's USB device port, no serial port will
  appear**, because no gadget function was found. A serial port would point to a USB-serial bridge
  chip in the controller, identifiable from its vendor and product ID.

The mini-USB ports of C203, S203 and Ouflex M BA are a different platform with a text service
protocol. Their behaviour does not predict this one.

## Unknown

- mini-USB pinout, signal levels, and whether it is a USB device port, USB host port or UART
- U-Boot version, environment and boot delay on the bench unit
- live process detail, open files and sockets: the `/proc` directory lists the process IDs, but the file
  server returns the virtual `/proc` file contents empty, so names, sockets and modules need the console
- the login credentials for the `ttyS0` console

## Measuring the connector

Disconnect loads and field wiring. Do not connect the port to a computer or adapter until step 3.

1. Power off. Check continuity from each pin to ground and to nearby chips. Photograph the board
   and read the chip markings near the connector.
2. Power on with nothing connected. Measure pins 1 (VBUS), 2 (D−), 3 (D+) and 4 (ID) against pin 5 (GND).

   | Idle reading | Likely meaning | Next step |
   |---|---|---|
   | about 5 V on pin 1 | the port supplies power: USB host | do not connect it to a computer |
   | all pins near 0 V | USB device port waiting for VBUS, or unused | `detect` through a powered hub |
   | steady 3.3 V on a data pin | UART TX at 3.3 V, or a USB pull-up | view the pin on a scope during boot |
   | steady 5 V on a data pin | 5 V logic | level shifter; the FT232 at 3.3 V, Pico and ESP32-S3 are not suitable directly |
   | −3 V to −12 V on a data pin | RS-232 | RS-232 adapter only, never a TTL adapter |

3. For USB, run `detect` and plug in a known data cable.
4. For a UART, connect only GND and the controller's TX to the adapter's RX. Leave the controller's RX
   and all supply pins unconnected. Start `listen`, then power on the controller.

A Pico H or ESP32-S3 can serve as a 3.3 V receive-only UART adapter, but the FT232 is simpler.
Do not use either one on RS-232 or 5 V signals.

## Operating system and services, read-only over the network

The RPC device service (file download, directory list) serves the whole root filesystem read-only, not
only `/root/Device`. This was confirmed by reading `/etc/inittab` and the `/etc/init.d` scripts. Virtual
`/proc` files come back empty, because the file server returns a file's declared size and procfs reports
zero; a `/proc` directory listing still enumerates the live process IDs.

- **A login runs on the console.** The live `/etc/inittab` has `2:235:respawn:/sbin/getty 115200 ttyS0 linux`
  active; the `tty1`-`tty6` and `ttyUSB0` getty lines are commented out. So reaching `ttyS0` gives a login
  prompt, and then a credential is needed.
- **No network shell.** `/etc/inetd.conf` offers only FTP. There is no telnet or SSH.
- **Boot services** (from `/etc/rcS.d` and the init scripts):

  | Order | Script | What it starts |
  |---|---|---|
  | S31 | `portmap` | the RPC portmapper on port 111 |
  | S32 | `toolconnection_file` | mounts a ramdisk, then `/root/server` (the RPC file and tool server) and `startftpd.sh` |
  | S33 | `wdserver.sh` | `/root/wdserver`, the watchdog server |
  | S34 | `startapplication` | `platform.sh`, the control platform |
  | S35 | `startweb` | `httpd -h /www/`, a BusyBox web server (port 80 was closed to the scan) |
  | S36 | `startftp` | `tcpsvd 0.0.0.0 21 ftpd /ftp`, FTP chrooted to `/ftp` |

  FTP is chrooted to `/ftp`, which is why it exposes far less than the RPC file server. Credential files
  were not read.

This answers the service and network part of the investigation read-only. Live process, socket and memory
detail still needs the `ttyS0` console.

## How controller objects reach the operating system

Known from RPC and Modbus work on the bench unit and from its init scripts, read over the network (see the section above):

| Operating system part | Ouflex side |
|---|---|
| `/root/server`, started by `toolconnection_file` | file server, separate from the platform process |
| `/root/Device/bin/platform`, started by `platform.sh` | objects, control blocks, alarms, and RPC property read and write |
| portmapper, port 111 | finds the RPC programs `0x2000000B` (platform) and `0x20000004` (device). Their ports change on restart |
| `/root/Device/lib/default` and `runtime` | on the platform's library path |
| `/root/Device/objects/...` | one text file per object. A setting write updates its file at once |
| `/root/Device/configurations/mbslave/mbs_tcp.txt` | maps object and property to Modbus register, port 502 |
| serial port objects 537722880 to 537722884 | property 525 holds the device path, 526 the speed |
| `/etc/network/*.sh`, `startftpd.sh`, `stopftpd.sh` | referenced by the platform binary for network and FTP control |
| `/dev/ouflexwd` | referenced by the platform binary; a stalled I/O bus has led to a reboot |

`inspect` would confirm this from the Linux side by matching processes to open serial ports and sockets.

## Compared with Open-HVAC

| Need | Existing access | What a console could add |
|---|---|---|
| Values and settings | Modbus TCP 502, RPC | nothing; keep using these |
| Object and project files | RPC download | files that RPC returns empty, but not in this phase |
| Boot failures, watchdog resets, flash errors | none; the network is not up yet | the main benefit |
| Service list and boot order | confirmed read-only from `/etc` | — |
| Live process detail, sockets, memory | process IDs only; `/proc` contents come back empty | the main runtime benefit |

The console is therefore a diagnostic addition, not a new Home Assistant transport.

# Loading an application onto a legacy Ouflex — without the BA Tool

On the legacy Ouflex platform (1.8.x, the `device.dev`/EK1 generation) the manufacturer's
Block Application Tool was the only documented way to put a compiled application onto the
controller. The BA Tool is Windows-only and licensed. This note describes loading a complete
application over the ordinary RJ45 network connection instead, using the controller's **own**
file server — the same path the BA Tool drives — so the controller runs the application on its
own after the Mac is unplugged and after a reboot.

`tools/service_pro/service/ouflex_loader.py` implements it. It transports an application tree
that you supply; it does not compile one. Reproducing the project compiler (`.dev` → object
tree) is a separate problem and is out of scope here.

> This writes to the controller's flash and restarts it. Use it only on a controller you are
> authorized to reprogram — a test bench, not a controller that is heating a building. Keep
> site files, message text and credentials out of the repository.

## The method

The controller runs a small RPC file server (program `0x20000004`, resolved through the
portmapper on port 111). Four of its calls are enough:

| proc | call | use |
|---|---|---|
| 4 | `uploadfile`, op `File`, service code `1324` | write a file to the controller |
| 5 | `downloadfile` | read a file back |
| 9 | `getdirdata` | list a directory |
| (6 | `runcommand` | the manufacturer's platform scripts) |

Loading is three steps plus a check:

1. **Upload** the application zip to `/root/ftproot/new_application/`. A file-update thread on
   the controller polls that directory about every ten seconds.
2. **Swap.** When it finds the zip, the controller stops the platform, moves the current
   application aside, unpacks the new one to `/root/Device/`, and restores the old one only if
   the unpack itself fails.
3. **Reboot.** A swap on its own leaves a *partial* restart: the object database answers over
   RPC, but the control engine, the Modbus slave and the I/O base card do not start. A full
   reboot is required. Write a file named `reboot` into `/root/ftproot/commands/` and the
   controller reboots cleanly.
4. **Verify.** After the reboot the controller answers again, `applications.xml` matches what
   was sent, and the platform service is registered with the portmapper.

`/root` is persistent flash, so the loaded application survives the reboot and later power
cycles.

## Making a loadable package

`build_package()` zips a `Device/` tree. A valid tree holds:

- `configurations/` — `applications.xml` and its `mbslave/ modbus/ modbus2/ ioextensionbus`
  sub-directories;
- `objects/` — the object files, grouped per application named in `applications.xml`, plus
  `basicobjects/` and `deviceobject/`;
- `primitivetypes/` — one `.so` for every block type the applications use.

Two details make the difference between an application that initializes and one that does not:

- **Every object-category sub-directory must exist, even when it is empty.** On start the
  platform opens `objects/<app>/{objects,alarmobjects,shadowobjects/realobjects}/` for *every*
  application in `applications.xml` — including objectless logic-glue applications — and
  `basicobjects/` additionally uses `configurationobjects[/first]/ fileobjects/ processobjects/
  programobjects/`. A missing directory aborts initialization
  (`Cannot open objects dir …` → `System initialization failed! ERROR CODE 1`). Many zip
  libraries drop empty directories; `build_package()` adds the required ones back.
- **The device keeps its own address.** The `EthernetPort` object carries the controller's IP,
  gateway and DHCP setting. `build_package(..., keep_ethernet=...)` writes the controller's
  current `EthernetPort` into the package so the address does not change and the controller
  stays reachable after the reboot.

## Backup

The controller's own backup during a swap lives in RAM and is removed after a successful swap,
so it protects only a failed unpack within the same boot — not a bad-but-valid application and
not a power loss. Capture a persistent backup first. `deploy` downloads the whole current
`Device/` tree to disk before it uploads anything.

## Use

From `tools/service_pro/service/` (or with it on `PYTHONPATH`):

```
python -m ouflex_loader identify <controller-ip>          # read the current application
python -m ouflex_loader preview  <device-dir>             # what the package would contain (no device)
python -m ouflex_loader deploy   <controller-ip> <device-dir> --yes
```

`deploy` runs the whole sequence — identify, keep the address, back up, build, swap, reboot,
verify — and prints a JSON report. It refuses to write without `--yes`. Pass `--new-address` to
use the package's own network settings instead of keeping the controller's.

In OpenHVAC Service Pro the same code is offered from the Ouflex editor as **Lähetä säätimeen**
("Send to controller"), behind a confirmation that shows the current application, the package
and the backup. That editor is a local build overlay — it depends on a project decoder that is
not part of this repository — so the button is not in the public build; the loader module and
this command line are.

## Proven on hardware

On a legacy bench controller (device 2.3.3, platform 1.8.6) the full sequence has been run
end to end: the current application was backed up, a multi-application package was built with
the controller's address kept, uploaded, swapped and rebooted; afterwards the controller ran
the sent application, the platform service was up and the unit was reachable at the same
address — about three minutes in all, no BA Tool and no Windows.

## Scope

This is the legacy `device.dev`/EK1 platform (1.8.x). It is not the Ouflex A line that current
BA Tool versions target; an A application will not run on a 1.8.x controller.

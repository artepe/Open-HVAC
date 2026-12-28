# Sending an application to a legacy Ouflex

`tools/service_pro/service/ouflex_loader.py` sends a finished application to a legacy Ouflex over
the network. Legacy means platform 1.8.x, the generation that is programmed with the
manufacturer's Ouflex Tool. The loader is experimental and has been tried on one test controller.

> It replaces the application in the controller's flash memory. Control stops while the
> applications are exchanged, and the new application decides what happens after that. Use it only
> on a test controller with no loads connected, never on one that is heating a building.

The project's [write rules](../../../../CONTRIBUTING.md#rules-for-write-paths) forbid file commands.
They make an exception for this tool and list its limits.

It does not:

- create or compile applications. You need a compiled `Device/` folder, such as a backup made with
  this tool. OpenHVAC Studio cannot make one.
- check that the control logic does what it should.
- support the Ouflex A, which is another generation and is programmed with the Ouflex BA Tool.

## Use

Run it from the root of the repository with Python 3.10 or newer. It has no other requirements.

```
PYTHONPATH=tools python3 tools/service_pro/service/ouflex_loader.py identify 192.0.2.10
PYTHONPATH=tools python3 tools/service_pro/service/ouflex_loader.py preview path/to/Device
PYTHONPATH=tools python3 tools/service_pro/service/ouflex_loader.py deploy 192.0.2.10 path/to/Device --yes
```

`identify` shows the controller's application and versions. `preview` shows what would be sent,
without a connection. `deploy` takes about two minutes and does this:

1. Copies the controller's application to `backup-<address>-<time>/` next to your folder.
2. Packs your folder. The controller's own network settings replace the ones in the folder, so its
   address does not change.
3. Sends the package.
4. Waits until the controller's own log says that the control program has started again.
5. Compares the controller's application list with the one that was sent.

It ends with a JSON report and exit code 0 only if every step succeeded. If one fails, it stops and
says what to check. It never sends anything twice.

### Going back

The backup has the layout of a `Device/` folder, so `deploy` also restores it:

```
PYTHONPATH=tools python3 tools/service_pro/service/ouflex_loader.py deploy 192.0.2.10 path/to/backup-192.0.2.10-<time> --yes
```

This should also work when a new application does not start, because the controller's file server is
a separate program.

Keep backups private and out of the repository. They can hold passwords, phone numbers and network
settings.

## How the controller takes a new application

The controller has a small file server, RPC program `0x20000004`. Its port comes from the portmapper
on port 111. The loader uses three calls:

| Procedure | Use |
| --- | --- |
| 4 | Write a file. The loader writes only `/root/ftproot/new_application/app.zip`. |
| 5 | Read a file. |
| 9 | List a folder. A missing folder looks like an empty one. |

A thread in the file server looks for a zip in `new_application` about every ten seconds. When it
finds one, it:

1. stops the control program
2. moves the application folders of `/root/Device` to a RAM disk
3. waits until the size of the zip no longer changes
4. unpacks the zip to `/root/` and deletes the old folders, or moves them back if the zip does not
   unpack
5. starts the control program.

`/root/ftproot/lastupdate.txt` tells how far it got.

**A power cut during the exchange loses the application**, because the old folders are only in memory
at that time. The loader cannot repair that: it sends nothing before it has backed up the
controller's application.

The control program begins a new `/root/errordebug.txt` at every start. The loader waits for
`MASTER INIT SUCCEEDED` or `System initialization failed` in it. On the test controller that took from
half a minute to a minute.

**Do not restart the controller during or right after an exchange.** No restart is needed, and one at
the wrong moment does harm. If the control program is saving at that time, it leaves an unfinished
file. At the next start it deletes the file and restarts the controller once more.

## What the package must contain

The zip has one top-level folder, `Device/`, with `configurations`, `objects`, `primitivetypes` and
`logs`. `primitivetypes` needs one `.so` file for every block type in use. The loader leaves out
everything else, because the controller would unpack it over the platform's own files.

**Empty folders matter.** At start the control program opens these for every application in
`applications.xml`, and it gives up at the first one that is missing (`Cannot open objects dir`):

- `objects/<application>/objects`, `alarmobjects` and `shadowobjects/realobjects`
- under `objects/basicobjects` also `configurationobjects/first`, `fileobjects`, `processobjects` and
  `programobjects`

Many zip tools drop empty folders. The loader adds the missing ones.

**The address is an object.** `Object562888704` under `objects/basicobjects/configurationobjects` is
the Ethernet port with its address, gateway and DHCP setting. An application from another controller
would bring that controller's address with it.

## Tested

On 2026-12-28 with one controller (device 2.3.3, platform 1.8.6, firmware 1.0.10) that has no sensors
or loads connected. Three loads in a row, each from a backup made by the loader:

| Sent | Files | Time | Modbus unit before and after |
| --- | --- | --- | --- |
| EK1 application | 252 | 109 s | 1 → 9 |
| Factory application | 114 | 113 s | 9 → 1 |
| EK1 application | 252 | 128 s | 1 → 9 |

After each load the start-up log reported success, Modbus answered with the unit number of the new
application, and the control program followed a simulated outdoor sensor. The controller kept its
address and did not restart. In two earlier loads the folder had no address object, and the loader
added the controller's own. An application loaded this way was still there after a restart.

Not tested: a power cut during the exchange, a package that does not unpack, other platform versions,
and real inputs and outputs.

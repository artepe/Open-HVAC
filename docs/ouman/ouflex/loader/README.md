# Sending an application to a legacy Ouflex

`tools/service_pro/service/ouflex_loader.py` sends a finished application to a legacy Ouflex over
the network. Legacy means platform 1.8.x, the generation that is programmed with the
manufacturer's Ouflex Tool. The loader is experimental and has been tried on one test controller.

> It replaces the application in the controller's flash memory. Control stops while the
> applications are exchanged, and the new application decides what happens after that. Use it only
> on a test controller with no loads connected, never on one that is heating a building.

The project's [write rules](../../../../CONTRIBUTING.md#rules-for-write-paths) forbid file commands.
They make an exception for this tool and list its limits.

The loader accepts the observed 2.3.3 device, 1.8.6 platform and 1.0.10 firmware
combination. Other versions stop before transfer. The [bench compiler](../compiler/README.md)
can now produce an internal arithmetic application in Studio. The previous
[manual EK1 edits](../research/STATUS-2026-12-28.md#own-changes-to-ek1) are
a different workflow. Neither the file checks nor a successful initialization
establishes that a control program is correct. Ouflex A is outside this profile.

## Use

Run from the root of the repository with Python 3.10 or newer. Keep all plans
and backups private. They can contain credentials, phone numbers and network
settings. Use only a trusted local application tree.

```sh
umask 077
export PYTHONPATH=tools
loader=tools/service_pro/service/ouflex_loader.py
python3 "$loader" preview path/to/Device
python3 "$loader" identify 192.0.2.10
python3 "$loader" preflight 192.0.2.10 path/to/Device
```

`preview` builds and verifies the local archive. `identify` and `preflight` only
read the controller. Preflight checks both graphs, required objects, referenced
libraries, program names, board rows, register references and device versions.
It saves the application in a new private folder, reads it back and rehearses
reconstructing the recovery archive. It preserves EthernetPort, compares both
Modbus maps and saves a sibling `.plan.json` with SHA-256 for every file,
the planned ZIP hash and a recovery procedure. A preparation error blocks sending.

Review the reported plan, especially unit ID, removed and added rows, target and
package hash. Use the actual plan path for this transfer. Only after explicit
approval for that controller and application, run once on the isolated bench.

```sh
python3 "$loader" deploy 192.0.2.10 path/to/Device --plan path/to/backup.plan.json --yes
```

Deployment repeats preflight with a fresh backup and checks the approved target,
existing application XML, board, maps and exact outgoing ZIP. It sends once and
waits for a fresh successful start without continuing I/O board errors. It then
reads all application files back. Changed logs are listed. Every start changes two properties
of the device object, and one of them [counts the starts](../compiler/BENCH.md#a-start-counter-in-the-stored-files).
The loader accepts exactly that change and reports the number of starts. Any other difference
causes a failure for review, even if the application has started. If the controller is saving an
object while it is read, the copy begins again. Inspect the
controller before any further action. A missing reply does not authorize a retry.

### Going back

Retain the backup and plan together. Verify the saved recovery package offline.

```sh
python3 "$loader" verify-backup path/to/backup.plan.json
```

Keep power connected and check application startup, controller identity, the saved
map and the physical isolation of the bench. Select the verified backup directory
as the input to a **new preflight**. Compare the reverse map change and obtain
separate approval for the restore before deploying with the **new** plan. Recovery
never runs automatically. If the running tree is unreadable, startup is not clean
or the file service is unavailable, the guarded loader stops. A successful local
rehearsal does not guarantee recovery from a damaged installation.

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
half a minute to a minute. If `IO board configure failed` follows, the program runs but its inputs and
outputs do not work, and the loader reports a failure.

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

**All files must come from the same application.** `configurations/ioextensionbus` lists the I/O points
and their channels. If it names a point that the application does not have, the control program starts
but cannot set up the I/O board. The loader refuses such a folder. It does not check the Modbus map in
`configurations/mbslave`, which belongs to the application in the same way.

**The address is an object.** `Object562888704` under `objects/basicobjects/configurationobjects` is
the Ethernet port with its address, gateway and DHCP setting. An application from another controller
would bring that controller's address with it.

## Tested

On 2026-12-28 with one controller (device 2.3.3, platform 1.8.6, firmware 1.0.10) that has no sensors
or loads connected. Four loads in a row with the present code:

| Sent | Files | Time | Modbus unit before and after | I/O board |
| --- | --- | --- | --- | --- |
| EK1 application | 250 | 161 s | 9 → 9 | works |
| Factory application | 114 | 111 s | 9 → 1 | works |
| EK1 application | 250 | 220 s | 1 → 9 | works |
| EK1 with [own changes](../research/STATUS-2026-12-28.md#own-changes-to-ek1) | 250 | 148 s | 9 → 9 | works |

After each load:

- the start-up log reported success, and the alarm of the I/O board was off
- Modbus answered with the unit number and the map of the new application
- the control program followed a simulated outdoor sensor.

With EK1 the command to output AO 5 was also in the I/O board's own register, and with the changed EK1
those to AO 3–5. The controller kept its address.

In the third load the controller restarted by itself once, in the middle of the start, and the second
start succeeded. Its logs do not tell why. The loader waited for the second start, so this load took
longer.

Earlier loads on the same day used an EK1 folder with two files of the factory application. EK1 started,
but the I/O board did not work, and the loader still reported a success. That is why it now
[checks both](../research/STATUS-2026-12-28.md#the-ek1-folder). An application loaded on that day was still there
after a restart. In two of the loads the folder had no address object, and the loader added the
controller's own.

On 29 December an [OmaKierto transfer](../research/OMAKIERTO-2026-12-29.md#results-on-this-bench)
showed that a successful upload and a message saying the old application was restored
can leave a package in the queue. Check the update log, queue, running version and program
XML before concluding that a transfer has finished. The controller eventually installed
the queued package without a second upload.

Still untested are power loss during the exchange, other platform versions, real sensors
and output voltages.

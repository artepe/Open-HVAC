# EH-800B PID and valve warning

These are notes from one EH-800B installation. The cause and the affected firmware versions have not been established.

## What happened

- Changing the L1 PID properties **56 (P band), 57 (I time) and 58 (D time)** during testing coincided with abnormal valve operation.
- Restoring the previously read values for that controller brought the L1 heating curve back to normal.
- There has been no controlled reproduction, no root-cause isolation and no comparison between firmware versions.
- Property **92** sets the manual valve position. It is not a PID parameter, but it moves the real valve.

## What this means for the integration

The `ouman_eh800` number platform exposes properties 56, 57, 58 and 92 as writable entities. Do not change them on a heating system in use. There is no automatic rollback.

Before changing any setting, write down its current value from the controller panel so you can set it back. Stop immediately if the valve movement or water temperature does not behave as expected.

## Unreleased v0.2.2

An experimental 0.2.2 version of the USB integration was installed on the same EH-800B and failed there: outdoor temperature, supply water and several other entities stayed `unavailable` in Developer Tools → States, although old Lovelace graphs still showed history. The cause was not found. That version is not in this repository.

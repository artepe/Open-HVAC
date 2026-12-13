# Ouflex connection exports and display versions

Use [summarize.py](summarize.py) to check a connection export before comparing it with the program tree in OpenHVAC Service Pro. It reads a local file and prints counts only. No controller connection or third-party packages are required.

## Check the export

Run from this directory with Python 3. Keep the export outside the repository.

```sh
python3 summarize.py /path/to/connections.csv
```

The input is a comma-separated UTF-8 file with a header. Column order matters. Header language is ignored. Check the order manually because the script checks only the width of the header.

```csv
application,period_ms,block,port,type,object,property,index,name
Example,1000,Sensor,Value,1,100,85,0,Sensor.Value
Example,1000,Monitor,Input,0,100,85,0,
```

These synthetic rows describe two connections sharing one reference. The second has no name. Counting only named rows would lose that connection.

## Interpret the export

The analyzer reports application, block, connection and reference counts for the supplied local file. Results are specific to the installed application. A reference can occur on several ports; preserve the application, block and port when tracing a signal. Counts do not establish a Modbus register map or write permissions.

## Compare with Service Pro 0.8.0

1. Open the Ouflex program tree and load the program from the controller. Select the application and block from the export.
2. Match the port and compare the object, property and index. Check the menu context if several entries match.
3. Read a single value first. The monitoring view samples every three seconds. The period column describes the application cycle in milliseconds, so short changes can fall between samples.
4. Stop monitoring when finished. If a structured value appears as raw XDR, leave it unchanged until its field layout is known.

## Identify the display separately

Check the device package, platform and physical panel version independently before choosing an image format.

The offline emulator was used to check a local bitmap sample. Display dimensions and pixel formats vary by version. A bitmap preview is not an installable panel update.

The physical panel version was reported by the operator. No panel dump was available for comparison. Installation and recovery were not verified on hardware.

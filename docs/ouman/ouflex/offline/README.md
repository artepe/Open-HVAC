# Ouflex connection exports

`summarize.py` counts applications, blocks, connections and distinct object/property/index references in a connection export. It only reads the local file and prints counts, not names.

```sh
python3 summarize.py /path/to/connections.csv
```

The file is UTF-8 CSV with a header row and nine columns in this order (the header text itself is ignored):

```csv
application,period_ms,block,port,type,object,property,index,name
Example,1000,Sensor,Value,1,100,85,0,Sensor.Value
Example,1000,Monitor,Input,0,100,85,0,
```

These two rows are two connections to the same reference. The second has no name, which is common, so count rows rather than names.

When tracing a signal, match the application, block and port as well as the object, property and index: the same reference often shows up on several ports. The export doesn't tell you Modbus addresses or which values are writable.

## Display

A bitmap preview is not an installable panel update. On the EK1 bench unit the start image is embedded in the integrated display firmware (UI 2.3.2) and was installed with the manufacturer's procedure. See [the display notes](../display/README.md).

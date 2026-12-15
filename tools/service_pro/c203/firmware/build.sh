#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
arduino-cli compile --fqbn "esp32:esp32:esp32s3:USBMode=hwcdc,CDCOnBoot=cdc,FlashMode=dio,FlashSize=16M,PartitionScheme=app3M_fat9M_16MB,PSRAM=opi" --output-dir "$PWD/build" "$PWD/ouflex_rtu"

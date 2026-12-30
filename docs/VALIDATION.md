# Verify Open-HVAC locally

Start with a Git checkout and Python 3.10 or later. These exercises use synthetic records and temporary files. They require no credentials, controller or running Home Assistant instance.

## Try both service workflows

```sh
python3 -m tools.service_desk --demo --out Service-Desk.html
python3 -m tools.service_desk --example --out Recorded-Visit.html
```

Open the files in a browser. The commands refuse to overwrite existing files.

| File | Exercise | Expected result |
| --- | --- | --- |
| Service-Desk.html | Save a new baseline, select Airfi Model 60, review and simulate a change to fan level 4. Open **Changed readings**. | The Airfi row leads to the changed setting. The next reading matches. Reloading resets the demo. |
| Recorded-Visit.html | Open Daikin alarm history, then the service report. | Two alarms appear and clear during five scans. A different alarm is active at the end. The report retains the counts. |
| Recorded-Visit.html | Open **Points needing attention** and choose Thermia. | The missing reading is unavailable. The comparison excludes it. |
| Recorded-Visit.html | Inspect Fidelix totals. Save the report as text. | One active alarm and one pending acknowledgement are separate counts. Point identifiers, individual measurements and event times stay out of the report. |

The [walkthrough](SERVICE_DESK.md#replay-a-three-brand-visit) explains the synthetic inputs. The [Tests workflow](https://github.com/artepe/Open-HVAC/actions/workflows/tests.yml) also produces both files in the **open-hvac-service-desk** artifact on successful builds of `main`.

## What the automated checks cover

| Area | Evidence | Limits |
| --- | --- | --- |
| Home Assistant | [Integration tests](../tests/test_open_hvac.py) and [packaged integration check](../tools/release/check_ha.py) cover profiles, setup, permissions, preview expiry, disconnects, readback and unloading. | Simulated transports and a pinned Home Assistant release. Actual controller firmware and wiring need separate verification. |
| Browser | [Panel tests](../tests/desk_browser.cjs) exercise mobile and desktop, both sample visits, reports, connection loss and session replacement. [Website tests](../tests/website_browser.cjs) check both languages and both embedded demos offline. | Chrome at two viewport sizes. This does not cover every browser or assistive device. |
| Recorded data | [Adapter tests](../tests/test_service_desk.py) cover bad input, relative times, repeated alarm events, missing readings, bounded history and the extracted ZIP. | The operator must establish which unit and visit a recording belongs to. |
| Distribution | [Release tests](../tests/test_release_licenses.py) build each ZIP twice, compare bytes and verify licenses, links and file hashes. [Installation tests](../tests/test_check_package.py) cover missing, changed, linked and extra code. | An included checksum manifest cannot authenticate its own origin. |
| Privacy | [Repository checks](../tests/test_repository.py) look for common identifiers and broken guide links. Browser tests inspect both report formats. | Review screenshots and exports before sharing. A page generated from real inputs still contains readings. |

For hardware evidence, use the model and firmware in the [controller comparison](CONTROL_COMPARISON.md) and linked bench reports. The [EH-203 2.16 evidence](ouman/eh203/README.md#write-status-by-block) applies to that firmware and test configuration. A confirmed setting readback alone cannot demonstrate physical operation.

## Reproduce the checks

Follow the [developer setup](../README.md#developer-quick-start). Run the following in a fresh checkout, using the virtual environment created there. The optional browser checks need Chrome, Node.js and npm.

```sh
.venv/bin/python -m pytest -q
.venv/bin/python tools/release/build_releases.py
.venv/bin/python -S -m website.build
.venv/bin/python -S -m tools.daikin --demo --csv dist/demo.ewye.csv
.venv/bin/python -S -m tools.service_desk --daikin dist/demo.ewye.csv --out dist/record.html
npm install --prefix .venv/browser --no-save --ignore-scripts playwright-core@1.66.1
export NODE_PATH="$PWD/.venv/browser/node_modules"
node tests/desk_browser.cjs dist/website/Service-Desk.html dist/record.html dist/website/Recorded-Visit.html
node tests/website_browser.cjs dist/website
```

The [workflow](../.github/workflows/tests.yml) also assembles the visits from an extracted package with Python site packages disabled, then compares them byte for byte with the website copies. See [Contributing](../CONTRIBUTING.md#check-the-home-assistant-packages) for the separate Home Assistant and macOS checks.

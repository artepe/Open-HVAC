# Open-HVAC contributors

## Lämpöässä 203GT hardware testing

[@kimmokantojarvi-recordly](https://github.com/kimmokantojarvi-recordly) found out why the EH-203 reader rejected the 203GT. The controller reports its model as `203T` with version byte 47. They shared a working patch and checked the tank temperatures, compressor hot gas temperature and both run-hour counters against the controller display.

Their [hardware report in #115](https://github.com/artepe/Open-HVAC/issues/115) confirmed that both heating circuits were in use and flagged the electric heater signal as uncertain. The [read-only profile in #140](https://github.com/artepe/Open-HVAC/pull/140) keeps both circuits and leaves the heater indicator disabled by default.

## NIBE service USB research

[@tumik](https://github.com/tumik) built the [nibe-service-usb gateway](https://github.com/tumik/nibe-service-usb) and its [Home Assistant integration](https://github.com/tumik/ha-nibe-service-usb) for the NIBE F1226.

Their [pump interface notes](https://github.com/tumik/nibe-service-usb/blob/a765946e674d2de81912886e28041ab9ef203855/docs/pump-interface.md) describe how the F1226-6 R starts and ends a USB session. We used those observations as a reference when studying the [F1345 service console](tools/service_pro/nibe/README.md) and [F1355 USB interface](modules/development/nibe-direct-usb/README.md).

## Code contributions

See [GitHub’s list of commit authors](https://github.com/artepe/Open-HVAC/graphs/contributors). To share your own controller results, follow the [reporting guide](CONTRIBUTING.md#reporting-a-controller).

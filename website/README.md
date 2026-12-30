# Open-HVAC website

The English and Finnish pages share a template. Both include the [Service Desk demo](../docs/SERVICE_DESK.md#try-it-in-a-minute) with four simulated controllers and a recorded visit across three brands. The separate 20-second Airfi example illustrates a later reading that differs from the request.

## Preview

From the repository root, use Python 3.10 or later.

```sh
python3 -m website.build
python3 -m http.server 8080 --bind 127.0.0.1 --directory dist/website
```

Open [the English homepage](http://127.0.0.1:8080/) or choose **FI** for [Finnish](http://127.0.0.1:8080/fi.html). Existing links to `en.html` still work. You can also open `index.html` directly from disk. For static hosting, copy the contents of `dist/website` to an empty web root. No server-side code, telemetry, account or controller is required.

## Update

- Edit [the template](index.html.in) using `{{Finnish|English}}` for translatable text. Keep the profile counts, preview version and download links in sync with [the release notes](../CHANGELOG.md).
- Use [site.css](assets/site.css) for layout and [site.js](assets/site.js) for the navigation, dialogs and simulated follow-up.
- The [builder](build.py) reuses the release assembler and the [synthetic example](../tools/service_desk/example.py). It copies the [product screenshot](../docs/service-desk.png) and selected assets from this checkout. Build into a fresh directory when preparing a release.
- Run `python3 -m pytest tests/test_website.py` to check the static output. Then try the demo, the seven brand links and the language switch at mobile and desktop widths.

## Images and fonts

The controller, technician and plant room are AI-generated illustrations for this project. They do not identify a real installation. The Service Desk screenshot uses simulated data.

The Latin variable fonts come from Fontsource 6.0.2. The SIL Open Font License texts for [Oswald](assets/oswald-license.txt) and [Montserrat](assets/montserrat-license.txt) are included with the fonts.

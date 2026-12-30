"""Assemble the same panel and offline data adapter into one local HTML file."""
import json


def page(read, devices=None):
    template = read("tools/service_desk/index.html").decode("utf-8")
    panel = read("custom_components/open_hvac/desk/desk.js").decode("utf-8")
    if devices is None:
        adapter = read("tools/service_desk/demo.js").decode("utf-8")
    else:
        template = template.replace('mode="demo"', 'mode="saved"')
        data = json.dumps(devices, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
        adapter = ('document.querySelector("open-hvac-desk").hass={async callWS(msg){'
                   'if(msg.type!=="open_hvac/desk") throw Error();return ' + data + ';}};')
    return (template.replace('<script src="../../custom_components/open_hvac/desk/desk.js"></script>',
                             f"<script>{panel}</script>")
            .replace('<script src="demo.js"></script>', f"<script>{adapter}</script>")).encode("utf-8")

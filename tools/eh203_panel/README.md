# OpenHVAC EH-203 · Varanäyttö 0.3.0

Voit käyttää paneelia tietokoneella tai jakaa sen puhelimeen. Näyttö muodostetaan EH-203:n
sarjaportista luetuista tiedoista. Säädin tarvitsee toimivan RS-232-yhteyden.
Jos pelkkä LCD on pimeä ja säädin vastaa, voit käyttää valikkoja tietokoneella.
Yhdessä aiemmassa kokeessa ilman näyttöosaa ollut säädin ei vastannut.
Syytä ei saatu selville.

## Kokeile ilman säädintä

Tarvitset Pythonin (3.10 tai uudempi) ja pyserialin. Aja komennot puretun
paketin tai lähdekoodin juurihakemistossa.

```sh
python -m pip install pyserial==3.5
python -m tools.eh203_panel --demo --open
```

Harjoitustila on erillinen simulaattori. Se ei avaa USB-porttia. Muutokset
säilyvät ohjelman sulkemiseen asti. Simulaattori jäljittelee tiedonsiirtoa
ja asetusten tallennusta. Se ei laske lämmitysverkon toimintaa. Lopeta
palvelin näppäinyhdistelmällä Ctrl+C ennen yhteystavan vaihtamista.

## Oikea säädin

Käytä oikeaa RS-232-liitäntää ja valmistajan PC-kaapelia. Tarkista kytkentä
[EH-203-ohjeesta](https://ouman.fi/documentbank/EH-203__manual__fi.pdf).
Sulje muut saman portin lukijat. Korvaa esimerkkiportti oman sovittimen nimellä,
esimerkiksi Windowsissa COM3. Paikallinen osoite on <http://127.0.0.1:8723/>.

```sh
python -m serial.tools.list_ports
python -m tools.eh203_panel --port /dev/cu.usbserial-ESIMERKKI --paused --open
```

Valitse **Yhdistä**. Ensimmäinen täysi lukukierros kestää noin 25 sekuntia.
Vanha tieto merkitään yhteyden katketessa ja sen muokkaaminen estetään.
**Lue nyt** pyytää uutta täyttä lukua. **Tauko** lopettaa kyselyn käynnissä
olevan pyynnön jälkeen. Pysäytä myös mahdollinen Studio-yhteys ennen toisen
lukijan käynnistämistä.

## Puhelinyhteys

Säädin kytketään tietokoneeseen. Liitä iPhone tai muu puhelin samaan
luotettuun lähiverkkoon. Avaa Safari tai muu selain. Macilla voit kokeilla
ensin harjoitustilaa tai käyttää oikeaa säädintä. Käynnistä yksi komento
kerrallaan. Vaihda esimerkkiportti oman sovittimen nimeen.

```sh
python -m tools.eh203_panel --demo --wifi --open
```

```sh
python -m tools.eh203_panel --port /dev/cu.usbserial-ESIMERKKI --paused --wifi --open
```

Lue QR-koodi puhelimella tai avaa tietokoneen ilmoittama osoite. Jos Macilla
ei ole Swift-työkaluja, käytä osoitetta. Paina **Yhdistä** oikealla laitteella.

**Jako on avoin tunnin ajan ilman salasanaa ja salausta.** Kaikki samaan
aliverkkoon kuuluvat laitteet voivat käyttää samoja toimintoja, myös
kirjoituksia. Käytä vain luotetussa verkossa. Lisää `--read-only`, kun
haluat sallia pelkän seurannan. Tietokoneella voit lopettaa jaon
**Sulje Wi-Fi-jako** -painikkeella. Paikallinen varanäyttö jää toimintaan.
Tietokoneen täytyy olla käynnissä ja hereillä. Puhelin ei tarvitse USB-ajuria.

## Phone access

Sharing is off by default. On a Mac, `--wifi` uses the private IPv4 address
and mask of en0. If that is not your Wi-Fi interface or you use another OS,
pass `--wifi IP/PREFIX` with your computer's actual interface address and
subnet prefix. For instance, on a Raspberry Pi with the correct USB adapter,
use `python -m tools.eh203_panel --port /dev/ttyUSB0 --read-only --wifi IP/PREFIX`
after replacing both placeholders. There is one serial reader for both views.

Only use a trusted network. **Everyone on the selected subnet has the
same access**, including live writes unless you supplied `--read-only`.
Transport is plain HTTP without a password. Do not expose it to the internet.
The link expires in one hour. Return to `http://127.0.0.1:8723/wifi` on the
computer (adjust the port if necessary) to end sharing early. Closing the
browser alone does not stop the share. If the network changes, stop and
restart the panel. Wi-Fi clients must be able to reach each other.

## Käyttö

- **Varanäyttö** näyttää neljä riviä kerrallaan. G tai talopainike vaihtaa
  piiriä. OK avaa valikon ja muokkauksen. Selaa nuolinäppäimillä ja muuta
  arvoa miinus- ja pluspainikkeilla. ESC peruu. Toinen OK avaa tarkistuksen.
- **Mittaukset** erottaa anturiviat, puuttuvat arvot ja väyläarvot.
  Tallennettu väyläarvo voi olla vanha. Menovesi-info näyttää 2.16-koonnilla
  Sep 16 10 säätimen laskeman tavoitteen ja tunnetut korjaukset. Korjaus
  voi muuttua useita minuutteja ennen tavoitetta. Vie trendit CSV-muotoon
  ennen sulkemista. Ohjelma säilyttää viimeiset 1 440 mittauskierrosta.
- **Asetukset** suodattaa nimen, piirin, ryhmän tai lohkon numeron mukaan.
  Tallenna nykyiset arvot CSV-tiedostoon ennen muutoksia. CSV on vertailua varten.
- **Säätökäyrät** näyttää käytössä olevat pisteet. Kolmen pisteen käyrän
  keskikohta on aina 0 °C. Muuta tasaisessa käyrässä ensin tarvittavaa
  reunapistettä. Käyrätyypin vaihto koskee molempia piirejä. Säädin voi
  laskea välipisteet myöhemmin uudelleen. Tarkista molemmat käyrät.
- **Ohjaukset** näyttää ohjaustavat ja releiden tilabitit. Käsiajo tai
  pakko-ohjaus voi keskeyttää automaattisen käytön. Varmista kytkennät ja
  todellinen toiminta. Palauta automaattitila tarpeen mukaan.
- **Kello ja ohjelmat** synkronoi pyynnöstä tietokoneen paikallisen ajan.
  Viikonpäivä asetetaan tarvittaessa ensin. Vertaa aikaa ja viikonpäivää
  uudelleen seuraavan minuutinvaihdon jälkeen. Viikkokello voi käynnistää
  viimeisimmän ohjelmoidun tapahtuman välittömästi. Molemmille lämmityspiireille
  voi asettaa yhden alku- ja lopputapahtuman parin samaan ohjelmalohkoon.
  Yön yli jatkuva pudotus päättyy seuraavana päivänä. Muuta olemassa olevan
  ohjelman aikoja ja päiviä erikseen.
- **Muutosloki** näyttää istunnon 20 viimeisintä muutosta. Yksittäisen
  varmennetun asetusmuutoksen voi palauttaa, jos nykyinen arvo vastaa edelleen
  kirjoitettua. Palautus voi palauttaa myös alkuperäisen poikkeavan arvon.
  Ohjelmat ja kellonaika muokataan omasta näkymästään. Loki tallentuu
  oikean laitteen osalta tiedostoon `~/.openhvac/eh203-writes.jsonl`.
- **Yhteys** näyttää viimeisimmän lukukierroksen ja luetut lohkot.

## Connect a controller

Use `python -m serial.tools.list_ports` to identify a local serial device.
Run `python -m tools.eh203_panel --port /dev/ttyUSB0 --paused --open` with
your actual device name, then select **Yhdistä**. The English UI is under
**English panel**. Add `--read-only` for monitoring only.

## Changing settings

The Finnish emergency display is the default at `/`. The original English
panel is at `/en`. To try the app without hardware, run
`python -m tools.eh203_panel --demo --open`. For live operation, supply
`--port /dev/ttyUSB0` or the actual serial path and use a single reader.
Without `--wifi` the service binds only to 127.0.0.1. Use `--http` to change the port and
`--idle 150` to exit after 150 seconds without browser polling.

Guarded live writes are enabled by default. Use `--read-only` for monitoring.
Review the old and new values and explicitly confirm. No automatic adjustment
is made at startup. Other 2.x versions retain the 21 supported basic setpoints
where their blocks are present. Firmware 1.x is read-only.

On 2.16, the emergency page offers all 88 mapped settings, L1/L2/DHW modes,
two relay overrides (automatic, on, off), one simple night setback pair per
heating circuit and computer clock sync. The supported values have bounds,
steps and enumerated choices. The two relay schedules, DHW boost events and
complex heating schedules are read-only. Alarm acknowledgement, raw writes,
sensor routing, bus input injection, active relay timer changes and direct
valve drive are excluded. This display does not replace alarm monitoring.

Setting changes check identity, read the block twice, check the displayed
bytes, replace only the requested field and send the whole block once. Two
readbacks and identity verification determine the result. A lost
acknowledgement never triggers another write. After a live change, a full
poll refreshes linked settings before the next change. New schedule times
are staged in inactive slots before days and event codes are enabled.
Clock sync and schedule creation can require **two separate block writes**.
A communication loss can leave a partial update. Check the result before
further changes. The seconds can take until the next minute to settle.

Earlier isolated 2.16 trials established individual field acceptance and
readback on one controller. The new user interface was tested with simulated
writes, including undo, and one live read-only panel cycle. Only the L1 room
setpoint has additional 2.18 write evidence. Readback does not establish
physical movement, output state or long-term persistence.

See the [write evidence](../../docs/ouman/eh203/2.16/writes-20261227.md),
[clock and schedules](../../docs/ouman/eh203/2.16/clock-schedules-20261227.md),
[linked bytes](../../docs/ouman/eh203/2.16/linked-bytes.csv) and
[MODBUS-200 reference](https://ouman.fi/documentbank/MODBUS-200__manual__fi.pdf).
The panel itself uses the native RS-232 protocol at 4800 baud, 8N1.
The controller's LCD pixels and physical keys are not accessible over this interface.

## Sources

The read-only driver and offline decoder build on the
[Open-HVAC EH-203 work](https://github.com/artepe/Open-HVAC/pull/83).
The field map includes definitions from the
[EH-203 Manager registry](https://github.com/ollavarma-create/ouman-eh203/blob/6e98af6f923d75d446fed39fa24db09e35cc5ba0/src/ouman_eh203/registry.py)
under the MIT license. The notice is in `docs/ouman/eh203/NOTICE.txt`.
The L2 room setting and measurement addresses use the Ouman Trend mapping.
No vendor files are included.

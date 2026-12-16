# OpenHVAC NIBE F1355

Paikallinen lukija ja kokeellinen asetustyökalu ESP32 + RS485 + NibeGW -yhdistelmälle. Vaatii Python 3.9:n tai uudemman. Ajuri käyttää vakiokirjastoa. Rekisteriprofiili sisältää F1355:n yhteisen lähdetaulukon valikoidut 47 pistettä. Ajuri ja mukana oleva 20 paikan LOG.SET on testattava fyysisellä F1355:llä ennen tuotantokäyttöä.

## Asennus

1. Käytä F1355:n lisävarusteväylään soveltuvaa, erikseen syötettyä ESP32-RS485-yhdyskäytävää. Lähtökohdaksi käy [Waveshare ESP32-S3-RS485-CAN -esimerkki](https://github.com/beolink/Nibe-F-series-ModbusAdapter/tree/01f8f22314367ec8005ea21d12f5b5075e6cbbf0). Pumppukohtainen kaavio on [NIBE MODBUS 40 -asentajan käsikirjan F1355-osuudessa](https://www.nibe.eu/assets/documents/21149/031725-9.pdf). Se osoittaa liittimen AA101-X10:7–10. Esimerkkiprojektin F1145/F1255-liitinnumerot koskevat toisia malleja. Asentaja kytkee virrattoman laitteen ja varmistaa oikean A/B-parin, erotuksen ja väylän päättämisen kaaviosta.
2. Ota käyttöönotolle sovittuna aikana MODBUS 40 käyttöön valikossa 5.2.4 ja varmista, että yhdyskäytävä kuittaa sen sanomat. Toimimaton lisävaruste voi aiheuttaa viestintähälytyksen. Käytä väylällä yhtä MODBUS 40 -vastaajaa.
3. Aseta yhdyskäytävälle staattinen UDP-kohde. Lisää alla oleva `target` olemassa olevan `nibegw.udp`-osion alle. Korvaa vastaanottimen esimerkkiosoite. Rajaa verkkotasolla yhteydet ESP:n UDP-portteihin 9999 ja 10000, myös samassa L2-verkossa. Säilytä ESP:n liikenne vastaanottimen UDP-porttiin 9999. ESPHome-komponentti käyttää lukuportin socketia myös lähetysten lähdeporttina. [Yhdyskäytävän lähdekoodi](https://github.com/elupus/esphome-nibe/blob/7743f16123e92aaf0723b845fb8293146e596680/components/nibegw/NibeGwComponent.cpp)

   ```yaml
   nibegw:
     udp:
       target:
         - ip: 192.0.2.20
           port: 9999
   ```
4. Käytä olemassa olevaa LOG.SET-valintaa tai lataa moduulin `LOG.SET` USB-muistilta hyväksytyssä käyttöönotossa. Kirjaa vanha valinta ennen vaihtoa. NIBEn käsikirja kuvaa USB-valikon 7.2 ja 20 paikan rajan. Mukana oleva valinta painottaa lämpötiloja, molempien kompressorien tiloja, asteminuutteja ja vakavinta hälytystä. Käyntitunnit, käynnistykset, toiset pumppunopeudet, asetukset ja energiamittarit vaativat toisen LOG.SET-valinnan. Yksi 32-bittinen arvo tarvitsee kaksi paikkaa. [LOG.SET-tiedoston formaatti ja käyttöönotto](https://github.com/beolink/Nibe-F-series-ModbusAdapter/blob/01f8f22314367ec8005ea21d12f5b5075e6cbbf0/docs/logset.md)

## Käyttö

Korvaa yhdyskäytävän esimerkkiosoite. `--bind` voi rajata kuuntelun vastaanottimen tiettyyn osoitteeseen.

```bash
python3 nibe_live.py --gateway 192.0.2.10 --once
python3 nibe_live.py --gateway 192.0.2.10 --terminal --csv nibe-readings.csv
python3 nibe_live.py --gateway 192.0.2.10 > samples.jsonl
python3 -m unittest -v
```

Malli tunnistetaan määritetystä yhdyskäytävästä tulevasta tuotetietosanomasta. Jos sanoma puuttuu, käytä `--assume-f1355` vasta tarkistettuasi mallin näytöltä. Oletusaikakatkaisu on 30 sekuntia. Se mittaa aikaa viimeisimmästä käyttökelpoisesta otoksesta. Toisen mallin tuotetieto pysäyttää ohjelman. CRC:n sijaan sanoma käyttää XOR-tarkistussummaa. Ajuri tarkastaa kehyksen ennen pisteiden dekoodausta ja vaatii 32-bittisen arvon molemmat sanat samassa sanomassa.

Ajuri vastaanottaa UDP-paketteja yhdeltä konfiguroidulta lähdeosoitteelta. JSONL-rivi kuvaa yhden vastaanotetun otoksen ja sisältää mallin, tunnistuslähteen, firmware-kentän, aikaleiman ja pisteet. CSV kirjoittaa yhden rivin per piste. Pisteiden `key`, `entity_type`, `device_class`, `state_class`, `unit` ja `status` voi yhdistää Home Assistantin sensorientiteetteihin. Koosta pysyvä `unique_id` asennuskohtaisesta laitetunnisteesta ja pisteen avaimesta. Muunna binääriarvot tiloiksi `on` ja `off` ja aseta `null`-arvot tai vanhentuneet pisteet tilaan `unavailable`. JSON sisältää vastaanottoajan, jota voi käyttää vanhenemisen arviointiin. Tämä moduuli tarjoaa entiteettien metatiedot ja JSONL-lähteen. Home Assistantin sensorien luonti ja kuljetus (esimerkiksi MQTT) kuuluvat sitä käyttävälle sovellukselle.

## Python-SCADA

```bash
python3 nibe_live.py --gateway 192.0.2.10 --scada --timeout 15 --csv nibe-readings.csv
```

Reaaliaikainen valvomo toimii interaktiivisessa terminaalissa. Siinä näkyvät viimeksi vastaanotetut pisteet, arvojen ikä, tietolaatu, mallin tunnistuslähde ja firmware-kenttä. `--timeout` on valvomossa tuoreusraja sekunteina. Katkoksen aikana näkymä merkitsee pisteet vanhentuneiksi ja jää kuuntelemaan UDP:tä. CSV-tallennus on valinnainen. Valvomo tarvitsee jo käyttöönotetun NibeGW:n, joka lähettää F1355:n LOG.SET-taulukot vastaanottimeen.

Valitut 47 pistettä tarkistettiin valmistajan F1355-tietokannan 8238 tunnuksia, tyyppejä, kertoimia ja yksiköitä vasten. Julkinen valmistajan taulukko sisältää 1 556 tunnusta. Ajotesti osoitti valvomon toiminnan synteettisillä UDP-kehyksillä, mukaan lukien katkos ja palautuminen. Fyysisen F1355:n mittaukset odottavat yhdyskäytävää. [NIBEn F1355-tietokanta 8238](https://headless.nibe.eu/download/18.9a97aba184a9b5f272c80/1669796538703/F1355.pdf)

## Asetusten muuttaminen (kokeellinen)

`nibe_write.py` muuttaa yhden sallitun asetuksen NibeGW-yhdyskäytävän kautta. Sallitut rekisterit, raja-arvot ja enum-arvot ovat tiedostossa `writable.json`. Ne on poimittu NIBEn F1355-tietokannan 8238 rekisterivienistä. Enum-arvot on otettu rekisterien kuvauksista silloin, kun viennin min/max puuttuu (esimerkiksi Temporary Lux 48132). Lista sisältää vain 8- ja 16-bittisiä asetuksia. 32-bittisten arvojen sanajärjestys vaihtelee malleittain, joten niitä ei kirjoiteta.

| Rekisteri | Asetus | Sallitut arvot |
|---|---|---|
| 47007 | Lämpökäyrä S1 | 0–15, muutos enintään 1 |
| 47011 / 47010 | Käyrän siirto S1 / S2 | −10…10, muutos enintään 2 |
| 47015 / 47019 | Menoveden min / max S1 | 5–70 / 5–80 °C, muutos enintään 5 °C |
| 47020–47026 | Oma käyrä P7–P1 | 5–80 °C, muutos enintään 3 °C |
| 47398 / 47394 | Huoneen asetusarvo S1 / huoneanturi käytössä | 5–30 °C (muutos enintään 2 °C) / 0–1 |
| 47041 | Käyttövesitila | 0 säästö, 1 normaali, 2 luksus, 4 Smart Control |
| 48132 | Tilapäinen luksus | 0 pois, 1 = 3 h, 2 = 6 h, 3 = 12 h, 4 kertalisäys |
| 47137 | Käyttötila | 0 auto, 1 manuaali, 2 vain lisälämpö |
| 48043 | Lomatila | 0 pois, 10 päällä |
| 47050 / 47051 | Jaksoittainen käyttövesi / väli | 0–1 / 1–90 vrk |

Lämmityksen ja lisälämmön salliminen (47370/47371) sekä viilennys- ja allasasetukset on jätetty pois tarkoituksella.

```bash
python3 nibe_write.py --gateway 192.0.2.10 --list
python3 nibe_write.py --gateway 192.0.2.10 --register 47011 --expect 0 --value -1
python3 nibe_write.py --gateway 192.0.2.10 --register 47011 --expect 0 --value -1 --apply --audit nibe-write.jsonl
```

Työkalun toiminta:
- Oletuksena se vain lukee nykyisen arvon ja näyttää suunnitellun muutoksen.
- `--expect` on näytöltä tarkistettu nykyinen arvo. Jos pumpun arvo poikkeaa siitä, kirjoitusta ei tehdä.
- `--apply` vaatii lisäksi sanan `APPLY` kirjoittamisen. Arvo luetaan uudelleen juuri ennen kirjoitusta.
- Kirjoituksen jälkeen arvo luetaan takaisin, ja työkalu tulostaa palautuskomennon.
- Ristiintarkistukset: menoveden minimin (47015) on oltava maksimia (47019) pienempi, ja oman käyrän pisteet eivät saa nousta järjestyksessä P1 → P7. Työkalu lukee vertailuarvot pumpulta ennen kirjoitusta.
- `--site-min` ja `--site-max` rajaavat numeeriset arvot kohteen hyväksymiin rajoihin.
- Ennen jokaista pyyntöä työkalu hylkää jonossa odottavat vanhat vastaukset. Kirjoituksen kuittauksessa ei ole rekisterinumeroa, joten myöhässä saapunut kuittaus voisi muuten sekoittua uuteen kirjoitukseen.
- Audit-lokiin (`--audit`) kirjataan luku, kirjoitus, takaisinluku ja lopputulos, myös epäonnistumiset.

| Paluukoodi | Merkitys |
|---|---|
| 0 | Esikatselu tai kirjoitus onnistui ja arvo luettiin takaisin oikein |
| 2 | Tarkistus esti kirjoituksen. Mitään ei kirjoitettu. |
| 3 | Kirjoituspyynnön jälkeen ei tullut vastausta. Kirjoitus on voinut tapahtua. Tarkista arvo näytöltä ennen uutta yritystä, sillä työkalu ei yritä uudelleen automaattisesti. |
| 4 | Pumppu hylkäsi kirjoituksen |
| 5 | Takaisinluettu arvo poikkeaa kirjoitetusta |
| 6 | Pumppu ei vastannut lukuun ennen kirjoitusta. Mitään ei kirjoitettu. |
| 7 | Paikallinen UDP-portti on varattu |

Yhdyskäytävä lähettää vastaukset vastaanottimen porttiin 9999, jota myös `nibe_live.py` käyttää. Pysäytä lukija kirjoituksen ajaksi, tai käytä `--listen-port`-valintaa, jos yhdyskäytävä on määritetty vastaamaan toiseen porttiin.

Protokolla toteutettiin julkisen NibeGW-kuvauksen pohjalta: luku `C0 69`, kirjoitus `C0 6B`, vastaukset `0x6A` ja `0x6C`. Pyynnön XOR-tarkistussummaan lasketaan aloitustavu C0, vastauksen tarkistussummaan aloitustavua 5C ei lasketa. Testit (`test_nibe_control.py`) käyttävät julkaistuja tavuvektoreita ja simuloitua pumppua. Fyysisellä F1355:llä on aiemmin vaihdettu lämpökäyrä (47007) 6 → 7 ja palautettu USB-reitin kautta ([NIBE Direct USB](../development/nibe-direct-usb/README.md)). **Tämän NibeGW-työkalun kirjoitusta ei ole kirjattu testatuksi fyysisellä pumpulla.** Pumppu vastaa vasta, kun se pollaa MODBUS 40 -lisävarustetta, joten vastaus voi viipyä sekunteja (oletusaikakatkaisu 10 s). Kun yhdyskäytävä poistetaan, kytke MODBUS 40 pois pumpun valikosta 5.2.4, jotta pumppu ei hälytä puuttuvasta lisävarusteesta.

[NibeGW-protokollan kuvaus](https://github.com/elupus/esphome-nibe) · [Home Assistantin NIBE-integraatio](https://www.home-assistant.io/integrations/nibe_heatpump/) · [NIBE F1355-tietokanta 8238](https://headless.nibe.eu/download/18.9a97aba184a9b5f272c80/1669796538703/F1355.pdf)

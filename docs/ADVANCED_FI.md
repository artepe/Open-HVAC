# Open-HVAC Advanced – asennus suomeksi

[Lataa Advanced 1.2.0](https://github.com/artepe/Open-HVAC/releases/tag/advanced-v1.2.0) · [Englanninkielinen opas ja kaikki komentoesimerkit](https://github.com/artepe/Open-HVAC/blob/main/docs/ADVANCED.md)

Paketissa on kolme osaa. **Ouflex Studio** on tietokoneella toimiva ohjelmaeditori ja simulaattori. **Home Assistant** saa oman integraatiokansion. **Huoltotyökalut** toimivat tietokoneen komentoriviltä. Voit käyttää vain tarvitsemaasi osaa.

Advanced on kokeellinen julkaisu. Uusia ohjauspolkuja on kokeiltu simulaattoreilla. Niitä ei ole varmennettu kaikilla oikeilla laitteilla. Varmista laitteen tyyppi, sovellusversio ja toimintatila paikan päällä. Käytä kytkentätöissä pätevää asentajaa ja oman laiteversion valmistajaohjetta.

## 1. Lataa ja tarkista paketti

USB-tunnistus sisältyy versioon **1.3.0**. Sen voi [koota päähaaran lähdekoodista](HOME_ASSISTANT.md#build-from-source) vaihtamalla viimeisen komennon kohteeksi `advanced`. Jos käytät näin koottua pakettia, pura se uuteen kansioon ja suorita siellä `python3 -I -S check_package.py`. Alla olevat latauskomennot koskevat aiempaa julkaisua.

1. Avaa julkaisun **Assets** ja valitse **open-hvac-advanced-1.2.0.zip**. Automaattinen Source code -ZIP ei sisällä koottuja ajureita. Lataa myös tarkistussummatiedosto.
2. Avaa Macissa Pääte. Siirry latauskansioon komennolla `cd ~/Downloads`. Tarkista tiedosto ennen purkua.

   ```sh
   shasum -a 256 -c open-hvac-advanced-1.2.0.zip.sha256
   ```

3. Odota tulosta `OK`. Pura paketti Finderilla tai käytä seuraavia komentoja puhtaassa kansiossa. Jos olet jo purkanut ZIPin, jätä ensimmäinen komento väliin.

   ```sh
   unzip open-hvac-advanced-1.2.0.zip
   cd open-hvac-advanced-1.2.0
   python3 --version
   python3 -I -S check_package.py
   ```

4. Tarvitset Pythonin version 3.10 tai uudemman. Tarkistimen pitää ilmoittaa, että tiedostot täsmäävät. Jos tarkistus epäonnistuu, älä käynnistä ohjelmaa. Lataa paketti uudelleen ja pura se uuteen kansioon.
5. Jos käytät vain Home Assistantia, siirry kohtaan 3. Muussa tapauksessa asenna sarjaliikenteen kirjasto erilliseen ympäristöön.

   ```sh
   python3 -m venv .venv
   source .venv/bin/activate
   python -m pip install pyserial==3.5
   python advanced.py list
   ```

Windowsissa käytä PowerShellissä `py -3 -m venv .venv` ja korvaa oppaan `python` komennolla `.\.venv\Scripts\python.exe`. Tarkista ladatun ZIPin SHA-256 komennolla `Get-FileHash .\open-hvac-advanced-1.2.0.zip -Algorithm SHA256` ja vertaa arvoa julkaistuun tiedostoon. Macin USB-erikoistyökalut tarvitsevat macOS:n.

## 2. Kokeile Ouflex-ohjelmointia ilman säädintä

Käynnistä pakettikansiosta `python advanced.py studio`. Selain avaa paikallisen editorin. Jos selain ei aukea, avaa päätteeseen tulostunut osoite sellaisenaan. Pidä yhteyslinkki yksityisenä.

1. Valitse **Example**. Näet kahden lämmityspiirin ja käyttövesipiirin simulaation.
2. Hae **Settings**-välilehdeltä `L1Out1`. Muuta esimerkkikäyrän arvoa, valitse ulkolämpötila ja kokeen kesto. Valitse **Run trial**.
3. Tarkista tavoite- ja menolämpötilat, venttiilipyynnöt ja hälytykset. Tallenna käyrät valitsemalla **Export CSV**.
4. **Blocks** näyttää lohkot ja niiden kytkennät. **Registers** näyttää harjoitussovelluksen rekisterit. Älä käytä harjoitusosoitteita oikealla laitteella.
5. **Code** avaa koko JSON-ohjelman, myös aikaohjelmat, hälytykset ja näyttösivut. Muokkaa ohjelmaa ja tarkista se valitsemalla **Run trial**. Tallenna **Save design** -painikkeella. Avaa aiempi työ painikkeella **Open JSON**. Sulje palvelin päätteestä näppäimillä Control+C.

Tarkista myös oma suunnitelmasi komentorivillä. Korvaa `OMA.json` sen tiedostopolulla. Käännä vain yhteensopivilla vanhan Ouflexin yksityisillä lähtötiedostoilla. [Sovelluskääntäjän ohje](ouman/ouflex/compiler/APPLICATION.md) kertoo tarvittavat kansiot.

```sh
python advanced.py ouflex check OMA.json
python advanced.py compiler simulate docs/ouman/ouflex/compiler/internal-sum.json
python advanced.py plant docs/ouman/ouflex/compiler/three-circuits.json --outdoor -10 --minutes 5
```

Kääntäjä ei aktivoi fyysisiä I/O-kanavia. Paketti ei siirrä sovellusta tuotannossa olevaan säätimeen. Ouflex A vaatii malliin sopivan ohjelmointityökalun. Säilytä projektit, kirjastot ja varmuuskopiot paikallisesti.

## 3. Asenna Home Assistantiin

1. Käytä versiota 2026.11 tai uudempaa. Avaa **Settings → System → Backups**, ota täysi varmuuskopio ja lataa se tietokoneelle. Säilytä myös kopio vanhasta `open_hvac`-kansiosta integraatiohakemiston ulkopuolella. Pysäytä asetuksia muuttavat automaatiot.
2. Normaali Marketplace-versio ja Advanced käyttävät samaa tunnusta `open_hvac`. Valitse vain toinen. Jos Marketplace hallitsee nykyistä asennusta, estä sen automaattiset päivitykset ennen käsin vaihtamista. Päivitys voi korvata Advancedin. Säilytä nykyiset laitemääritykset.
3. Avaa Home Assistantin asetuskansio esimerkiksi jo käytössä olevalla Samba-jaolla tai Studio Code Serverillä. Luo `custom_components`, jos sitä ei vielä ole. Korvaa vanha `open_hvac`-kansio kokonaan puretun ZIPin kansiolla `custom_components/open_hvac`. Älä yhdistä eri versioiden tiedostoja.
4. Varmista seuraavat tiedostot. Pelkkä ZIPin kopiointi palvelimelle ei riitä.

   ```text
   /config/custom_components/open_hvac/manifest.json
   /config/custom_components/open_hvac/drivers/serial_controls.py
   /config/custom_components/open_hvac/drivers/ouman_203.py
   ```

5. Käynnistä Home Assistant uudelleen. Käytä päivityksen jälkeen aiempia laitemäärityksiä. Uutta laitetta varten avaa **Asetukset → Laitteet ja palvelut**. Jos USB-laite löytyy automaattisesti, tarkista malli, sovellusversio ja portti. Hyväksy laite seurantaan. Muussa tapauksessa valitse **Lisää integraatio → Open HVAC**.
6. Valitse oikea [säädin ja yhteystapa](HOME_ASSISTANT.md#select-a-connection). ZIPin `guides/Open-HVAC-Installation.pdf` sisältää mallikohtaiset kytkentäohjeet. Anna verkko-osoite ja yksikkötunnus laitteen paneelista. USB-portin on näyttävä Home Assistantin palvelimella. Sama portti saa olla vain yhden työkalun käytössä.
7. **MODBUS-200-kortti** voi kuitata hälytyksiä ja vaimentaa paikallisen hälytyksen myös seurannassa. Varmista erillinen hälytyksensiirto ennen kytkentää. [Valmistajan ohje, sivu 7](https://ouman.fi/documentbank/MODBUS-200__manual__en.pdf#page=7).
8. Aloita pelkällä seurannalla. Uusissa yhteyksissä ohjaukset ovat oletuksena pois. Aiemman asennuksen luvat voivat säilyä. Vertaa kahta peräkkäistä päivitystä säätimen paneeliin.
9. Avaa **Configure**. Tarkista malli, sovellusversio, osoite ja piiri. Valitse sallittu asetus, syötä nykyinen arvo säätimen näytöltä ja vahvista. C203 RTU ei tunnista mallia automaattisesti. Tarkista erityisesti sovellusversio 1.5.4 ja yksikkötunnus.
10. Avaa ylläpitäjänä sivupalkista **Open HVAC**. Valitse **Set baseline**. Kirjaa alkuarvo, esikatsele yksi hyväksytty muutos ja tarkista takaisinluenta sekä seuraava mittaus laitteen omalta näytöltä. Jos tulos on epävarma, älä toista kirjoitusta. Poista ohjauslupa huollon jälkeen.

### USB-tunnistus versiossa 1.3.0

Kytke USB-kaapeli Home Assistantia käyttävään koneeseen ja sulje samaa porttia käyttävät ohjelmat. Virtuaalikoneessa tai kontissa portti pitää välittää Home Assistantille. Varmista, että [USB-tunnistus](https://www.home-assistant.io/integrations/usb/) on käytössä. Jos laite ei ilmesty näkyviin, käynnistä Home Assistant uudelleen kaapeli kytkettynä.

Automaattisesti lisätty EH-800 tai EH-800B tunnistetaan uudessa portissa säätimen oman tunnuksen, mallin ja version perusteella. C203 1.5.4 ja S203 16M 3.0.10 voivat jakaa saman USB-sarjanumeron muiden yksilöiden kanssa. Pidä ne samassa USB-liitännässä ja tarkista ohjausluvat aina laitevaihdon yhteydessä.

## 4. Valitse ohjaustyökalu

Home Assistantin lähdeversiossa on 18 yhteysprofiilia, joista 12 tukee asetusten muuttamista. Versiossa 1.2.0 on 17 profiilia. Eri yhteystavat saman laitteen kanssa voivat tarjota eri toiminnot.

| Laite | Toiminto |
| --- | --- |
| EH-800 / EH-800B | 15 L1-asetusta Mini USB:n kautta. Macilla EH-800B 3.1.3:n lämmitysasetukset näkyvät komennolla `python advanced.py eh800 list --port PORTTI`. Arvot ovat skaalaamattomia kokonaislukuja. |
| A203, C203 ja S203 | Modbus TCP -huoneasetukset. Advancedissa lisäksi C203 1.5.4 USB/RTU ja S203 16M 3.0.10 USB, H1 ja H2 |
| Lämpöässä 203GT | Kokeellinen RS-232-seuranta Home Assistantin lähdeversiossa 1.3.0. Molemmat lämmityspiirit, varaaja, kuumakaasu ja käyntitunnit. Vastuksen käyntitieto on varmentamaton ja oletuksena pois käytöstä. [Ohje](HOME_ASSISTANT.md#lampoassa-203gt). |
| EH-201/V, EH-201/L, EH-203 | MODBUS-200:n kautta mallikohtaiset tavoitteet. EH-201/V:n suora sarja on lukutilassa. EH-203:n erillisen paneelin kokeilu onnistuu komennolla `python advanced.py eh203 --demo --open`. |
| Ouflex | Sovelluskohtaisen kartan sallitut numerot, valinnat ja kytkimet |
| Ouflex A | Home Assistantissa seuranta. `python advanced.py points list KARTTA.json` tarkistaa kartan paikallisesti. Erillinen kokeellinen huoltopolku vaatii tarkastetun kartan, hyväksytyn pisteen, oikean laiteversion ja sovelluksen tunnistusrekisterin. |
| Airfi Model 60 | Home Assistantissa tasot 1–5. Huoltotyökalussa kymmenen puhallinprosenttia vain mittauksiin perustuvaan käyttöönottoon ja varmuuskopion kanssa. |
| NIBE F1345 | EMMY COM ja Mac. `python advanced.py f1345 --help`. Tarvitset erillisen nibe 2.25.0 -tiedoston. |
| NIBE F1355 ja S1255 | `python advanced.py nibe` avaa työpöytänäkymän. `python advanced.py f1355 --list` näyttää NibeGW-asetukset. Home Assistantin NIBE-yhteydet vastaanottavat mittauksia. |
| Thermia Mega | Genesis 12:n kokeelliset asetukset erillisessä työkalussa. Aloita komennolla `python advanced.py thermia --help`. |
| Mango R290 | Edellyttää valmiita Mango Adaptive- tai Tuya Local -entiteettejä. Käytä `python advanced.py mango list HA_OSOITE`. Syötä Home Assistantin käyttöavain vain piilotettuun kyselyyn. Muutettavissa ovat tuetut Adaptive-asetukset ja rajatut käyttäjäryhmän 0 parametrit. Tarkista tulos myös pumpulta. |
| Daikin EWYE-CZ ja Fidelix FX-3000-C | Daikinin lukutallennus ja Fidelixin tallennettujen tietojen vertailu. Näille ei ole varmennettua kirjoitustukea. |

L1-käyrän ja viikko-ohjelman paikallinen editori, C99-malli ja trendivertailu ovat [EH-800B-työkalussa](../tools/eh800/README.md). Samassa ohjeessa on näyttöeditori, joka käsittelee säätimen B2-kuvia, kirjasinta ja kielitiedostoja paikallisesti. Komento `eh800-verify` tarkistaa USB-viennin 33 paikallista tiedostoa tavuittain. Lukukomento `eh800-pi` näyttää venttiilin asennon ja menoveden muutokset. Käsiajon asetuksen 92 kirjoitus voi käynnistää venttiilin liikkeen vielä arvon palauttamisen jälkeen.

Katso ZIPin `README.md` tai [mallikohtaiset komennot](https://github.com/artepe/Open-HVAC/blob/main/docs/ADVANCED.md#controller-guide). C203 vaatii valmistajan kaksi alkuperäistä XML-tiedostoa. S203:n kartta sisältyy pakettiin. Pysäytä muu sarjaliikenne ennen huoltotyökalun käyttöä. Kirjoituskomento voi muuttaa oikean laitteen asetusta heti.

## 5. Palaa normaaliin versioon

Poista ohjausluvat, pysäytä ohjaavat automaatiot ja korvaa Advanced-kansio aiemmalla varmuuskopiolla tai asenna Marketplace-julkaisu uudelleen. Käynnistä Home Assistant uudelleen. Tarkista laitteet, luvat ja automaatiot. Home Assistantin varmuuskopio ei palauta fyysisen säätimen asetusarvoja. Jos arvo on palautettava, varmista ensin todellinen nykyarvo ja käytä kyseisen mallin hyväksyttyä huoltomenettelyä.

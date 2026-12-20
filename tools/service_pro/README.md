# Ouflex Engineering Studio · OpenHVAC Service Pro

Studio on paikallinen macOS-moduuli. Käyttöliittymä on suomeksi. [Tekninen selvitys ja kokeet](../../docs/ouman/ouflex/studio/README.md) kuvaavat myös OuflexToolin Wine-ongelmat.

## Ohjelmointi versiossa 0.9

**Projektit → Lisää pumpun kesäpysäytys** luo uuden sovelluksen nykyiseen projektiin. Avaa **Testaus**, merkitse ulkolämpötilalle testiarvo 13 ja valitse **Askel** neljästi. Ensimmäinen havainto on ajanhetkellä 0. Kolmen sekunnin viiveen jälkeen pyyntö vaihtuu arvoon 1. Kokeile seuraavaksi arvoja 17, 15 ja 13. Ylärajan ylitys pysäyttää pumpun, välialue säilyttää kesätilan ja alaraja käynnistää uuden viiveen. Pysäytys poistaa testiarvot. Viimeiset näytteet jäävät näkyviin, kunnes nollaat ajon, muokkaat kaaviota tai käynnistät uuden ajon.

**Projektit → Lisää PI-säätö ja lämpökäyrä** näyttää esimerkin ulkolämpötilasta menoveden pyyntöön ja venttiilille asti. Esimerkkien luvut on valittu ohjelmistotesteihin. Malli ei kuvaa lämmitysverkoston fyysistä vastetta.

**Kaavio** ja **Ohjelma** käsittelevät samaa sovellusta. Napsauta lähtöporttia oikealla ja sen jälkeen haluttua tuloa vasemmalla. **Järjestä** ryhmittelee lohkot riippuvuuksien mukaan. **Monista** säilyttää tulokytkennät ja jättää I/O-sidonnan pois. **Tarkista** avaa virheluettelon. Napsauta riviä siirtyäksesi kyseiseen lohkoon. Puuttuva tulo tai virheelliset rajat estävät simulaation.

| Toiminto | Näppäimet |
| --- | --- |
| Avaa tekstieditori | ⇧⌘E |
| Tarkista | ⌘B |
| Päivitä kaavio tekstieditorista | ⌘↩ |
| Käynnistä simulaatio | ⌘R |
| Monista lohko | ⌘D |
| Kumoa kaavion muutos / tee uudelleen | ⌥⌘Z / ⇧⌥⌘Z |
| Tallenna versio / vie teksti editorissa | ⌘S |

### Tekstimuotoinen lohko-ohjelma

Avaa tyhjä sovellus ja liitä seuraava esimerkki **Ohjelma**-ikkunaan. Valitse **Päivitä kaavio** ja vahvista muutos. Ensimmäinen laskenta-askel antaa lähtöpyynnöksi 48 %.

```text
sp = CONST(36)  ["Tavoite","°C"]
t = SENSOR(34)  ["Menovesi","°C"]
e = SUB(sp, t)  ["Säätövirhe","K"]
p = GAIN(e, 24)  ["P-säätö","%"]
y = OUT(p)  ["Venttiilipyyntö","%"]
```

Jokainen rivi määrittelee yhden lohkon. Tunnus alkaa pienellä kirjaimella ja voi sisältää merkkejä a–z, numeroita ja alaviivoja. Enimmäispituus on 48 merkkiä. Nimi ja yksikkö ovat valinnainen kahden merkkijonon JSON-taulukko. Käytä desimaalipistettä. Lohkot voivat viitata jäljempänä määriteltyihin tunnuksiin. Kiertävät viittaukset hylätään. Korvaa kirjastosta lisätyt kysymysmerkit lähteiden tunnuksilla.

**Päivitä kaavio** korvaa avoimen sovelluksen lohkot. Sama tunnus säilyttää lohkon tunnisteen ja I/O-sidonnan. Tunnuksen vaihto käsitellään poistona ja lisäyksenä. Tarkista esikatselu ennen hyväksymistä. Uudet lohkot käynnistävät automaattisen järjestelyn. Aiemman tilan voi palauttaa kaavion kumoa-painikkeella. Viimeiset 60 muokkausta ovat käytettävissä projektin vaihdokseen tai sulkemiseen asti.

**Vie teksti** kirjoittaa .ohlogic-tiedoston. Se sisältää ohjelmalogiikan, nimet ja yksiköt. Käytä **Versiot → Vie varmuuskopio** säilyttääksesi myös sijainnit, I/O-määritykset ja CSV-viitteet. CSV-merkintä toimii vain alkuperäisen tuodun lohkon yhteydessä. Studion oma kieli suoritetaan Macilla. Se ei tuota valmistajan .flprj-tiedostoa eikä lataa ohjelmaa säätimeen.

| Lohko | Laskenta |
| --- | --- |
| SENSOR(keskiarvo), CONST(arvo) | Vaihteleva mittaus tai vakio. Testiarvo korvaa kumman tahansa. |
| ADD(a,b), SUB(a,b), MUL(a,b), DIV(a,b) | Summa, erotus, tulo ja osamäärä. Nollalla jako pysäyttää simuloinnin. |
| GAIN(a,kerroin), MIN(a,b), MAX(a,b) | Vahvistus ja kahden tulon minimi tai maksimi. |
| LIMIT(a,ala,ylä), OUT(a) | Rajaus annettuun väliin tai välille 0–100 %. |
| GT(a,b), ALARM(a,raja) | Tiukka suurempi kuin -vertailu. ALARM kirjaa tilanvaihdot. |
| AND(a,b), OR(a,b), NOT(a) | Nolla on epätosi. Tulos on 0 tai 1. |
| SEL(ehto,tosi,epätosi) | Valitsee tulon ehdon mukaan. Kaikki lähdelohkot lasketaan joka askeleella. |
| HYST(a,ala,ylä) | Alkaa pois päältä. Kytkeytyy ylärajalla ja vapautuu alarajalla. |
| TON(a,viive) | Vetohidastus 0–86 400 kokonaista sekuntia. Nollatulo katkaisee pyynnön heti. |
| PI(virhe,Kp,Ki) | Lähtö 0–100 %. Integraali alkaa nollasta. Askel on 1 s. Rajan ylittävää integraalin kasvua samaan suuntaan ei tallenneta. |

### Pistekirjasto ja yhteydet

Valitse täsmälleen oikea malli ja sovellusversio. Haku toimii nimellä, ryhmällä, teknisellä tunnuksella tai nollapohjaisella osoitteella. **Lisää mittaus kaavioon** lisää paikallisen mittauslohkon ja sen lukumäärityksen. Samassa sovelluksessa voi käyttää yhden profiilin kirjastopisteitä. Käsin muutettu lukumääritys irtoaa profiilista. Simulointi käyttää paikallisia arvoja. **I/O ja trendit** lukee vain sidotut pisteet Modbus TCP -yhteydestä. Se ei syötä niitä simulaatioon.

Mukana ovat A203 2.0.2, S203 3.0.10, C203 3.0.10 ja EH-203 1.22–1.x / 2.x -osajoukot. Tähän koontiin lisättiin myös 707 numeerista pistettä C203 1.5.4 -kartasta. Kalenterilohkot ja bittimaskit on jätetty tästä kirjastosta pois. Luetteloidut tilakoodit näytetään lukuarvoina. Tarkista piirin käyttötila ja anturiviat erikseen säätimeltä. C203 1.5.4:n ja 3.0.10:n osoitteet ja sanapituudet eroavat toisistaan. Yhteys edellyttää TCP-päätepistettä tai soveltuvaa yhdyskäytävää. Suora USB-sarjaliikenne kuuluu erilliseen C203-sovellukseen.


## Kokeile ilman säädintä

1. Avaa **OpenHVAC Service Pro Studio**. Studio avaa uusimman projektin tai kuuden lohkon lämmitysesimerkin. Voit avata sen uudelleen valikosta **Projektit → Lämmitysesimerkki**.
2. Valitse **Simuloi**. Katso mittausta ja venttiilipyyntöä kaaviossa. **I/O ja trendit** näyttää valitun pisteen kuvaajan. **Hälytykset** näyttää esimerkin ylärajan ylityksen ja poistumisen.
3. Valitse **Pysäytä**. Muuta Tavoite-lohkon paikallista arvoa, siirrä lohkoa vetämällä ja valitse **Tallenna**. Käynnistä simulaatio uudelleen.
4. **Huolto** avaa tutun huoltoikkunan samassa sovelluksessa. Sen yläpalkista pääsee takaisin Studioon. Huoltoikkuna käyttää vanhan ohjelman omia toimintoja ja datahakemistoa. Se voi sisältää myös kirjoitustoimintoja. Älä käytä alkuperäistä ja tätä kopiota rinnakkain samaan huoltokohteeseen.

### Oma kaavio ja kytkentätiedosto

Luo projekti **Projektit**-valikosta. Lisää sovelluksia sivupalkin pluspainikkeella. Nimeä projekti ja valittu sovellus **Versiot**-näkymässä. Lisää kaavioon lohkoja, valitse vastaanottava lohko ja valitse kullekin tulolle lähde oikealta. Valinta **Vapaa** irrottaa tulon. Takaisinkytkentää ei hyväksytä.

**Tuo kytkentä-CSV** luo erillisen projektin. Käytä Open-HVACin [yhdeksän sarakkeen tiedostoa](../../docs/ouman/ouflex/offline/README.md). Kokeile [synteettistä esimerkkiä](example.csv). Tarkista sarakejärjestys, koska otsikoiden kieli voi vaihdella. Sama objekti-, ominaisuus- ja indeksikolmikko liittää portteja toisiinsa. Katkoviiva merkitsee jaettua viitettä, nuoli itse määriteltyä suuntaa. Nollanumeroinen objekti säilyy porttitiedoissa ilman kytkentää. Portin tiedoista voi siirtyä myös toiseen sovellukseen. Haku toimii nimellä, portilla tai viitteellä.

CSV-lohkossa näkyy lähteen kuvaus. Sen suoritettavaa toimintaa tai Modbus-osoitetta ei päätellä. CSV-tuonti edellyttää UTF-8-koodausta ja pilkkua erottimena. Tiedostoraja on 4 Mt, enintään 15 000 porttia ja 1 500 lohkoa.

### Simulaation rajat

Paikallinen malli laskee kytkennät sekunnin välein riippuvuusjärjestyksessä. Mittaus vaihtelee sinimuotoisesti ±2 yksikköä keskiarvon ympärillä. Asetusarvo on vakio, erotus on A − B ja vahvistus kertoo tulon paikallisella kertoimella. Lähtö rajoittuu välille 0–100 %. Hälytys aktivoituu ylärajan ylittyessä. Puuttuva tulo estää käynnistyksen. Simulaatiossa ei ole laiteyhteyttä, fyysistä toimilaitetta tai valmistajan PID-mallia. CSV-lohkoille ei luoda keksittyjä tuloksia.

![Simuloidun menoveden trendi](../../docs/ouman/ouflex/studio/trend.png)

### Seuranta ja lokit

1. Tarkista kunkin pisteen tiedot kohteen omasta Modbus-kartasta. Valitse kaaviossa **Seuraa I/O-pistettä**, lukufunktio ja **nollapohjainen** osoite. FC01 ja FC02 lukevat bittiä. FC03 ja FC04 lukevat yhden rekisterin tai kaksi peräkkäistä rekisteriä I32/U32-arvolle, ylempi sana ensin. Valitse etumerkki ja jakaja tai kokeellinen EK1-hälytyssana.
2. Syötä IP-osoite, portti ja yksikkötunnus kohtaan **I/O ja trendit**. Käynnistä vain luvallisessa kohteessa ja vahvista lukeminen erikseen. Kohdetta ei tallenneta projektitiedostoon. Aktiivisessa sovelluksessa voi olla 1–64 seurattavaa pistettä.
3. Uusi kierros alkaa kolme sekuntia edellisen päätyttyä. Lukukierroksen aikabudjetti on 2,5 s. Virhe merkitsee pisteen epäonnistuneeksi ja katkaisee sen trendiviivan. Lyhyet muutokset voivat jäädä havaitsematta. Kyseessä on näytteistävä seuranta.
4. **Vie trendi** tallentaa valitun pisteen enintään 300 viimeistä onnistunutta näytettä. CSV sisältää UTC-ajan, lähdetyypin, lohkon tunnisteen, jakson ja arvon. Uusi seuranta tai simulaatio aloittaa uuden sarjan.
5. Ylärajalohkon sidonta vertaa luettua arvoa sen paikalliseen rajaan. EK1-sidonnassa tilan määrää hälytyssanan aktiivisuus, mukana näytetään prioriteetti ja ryhmä. Hälytyshistoria säilyttää projektin 500 uusinta tapahtumaa lähdetietoineen. Ensimmäinen aktiivinen havainto kirjataan. Aika tulee Macilta. **Tuo EK1-viestiloki** näyttää paikallisen `msgdata.dat`-tiedoston erillisenä esikatseluna tallennuspaikkojen järjestyksessä. Kuittausta ei lähetetä.

### Tallennus ja palautus

**Tallenna** (⌘S) luo uuden tilannekuvan. Muuttunut luonnos tallennetaan myös projektia vaihdettaessa ja normaalisti lopetettaessa. **Versiot** vertaa valittua tilannekuvaa luonnokseen. Palautuksessa tallennetaan ensin luonnos ja sitten palautettu tila uutena versiona. Palautus koskee ainoastaan paikallista projektia.

**Vie varmuuskopio** tuottaa yhden version `.ohstudio`-tiedoston (JSON, versio 1, enintään 16 Mt). **Avaa varmuuskopio** antaa sille uuden projektitunnisteen. Kopio sisältää kaavion, portit ja pistemääritykset. Tapahtumaloki, aiemmat versiot ja trendit eivät sisälly siihen. Ensimmäinen käynnistys kopioi aiemman historian uuteen kansioon `~/Library/Application Support/OpenHVAC Service Pro/Engineering Studio 0.9/`. Sen jälkeen 0.8:n ja 0.9:n projektit kehittyvät erikseen. Vanha versio ei osaa avata kaikkia uusia lohkotyyppejä. Suojaa se kuten muutkin kohdekohtaiset tiedot.

### Alkuperäinen OuflexTool

Avaa **OuflexTool** ja valitse tarvittaessa Wine, Wine-ympäristö sekä asennetun ohjelman `ProjectManager.exe`. Tunnistus hakee tavanomaiset Ouman-hakemistot Studion omasta ympäristöstä ja `~/.wine`-kansiosta. Se tarkistaa tiedostojen sijainnin ja mukana olevia tiedostoja. Tarkista itse ohjelman alkuperä ja lisenssi. **Avaa .flprj** pyytää Wineä käyttämään kyseiseen tiedostopäätteeseen liitettyä ohjelmaa. Kumpikin toiminto vaatii käyttäjän vahvistuksen. Käytä vain luotettavia projekteja. OuflexToolin Windows-asennus ei valmistunut testatulla M1-Macilla.

## Paikallinen kokoaminen ja testit

Käytä omaa Service Pro 0.8 -sovellusta, jossa ovat `Service/launch.py`, Ouflex-moduuli, kuvake ja Python 3.12. GitHubin päähaara ei sisällä tätä paikallista ajonaikaista pakettia. Kokoonpano testattiin macOS 27.2:ssa Swift 6.4.4:llä. Tyhjä kohdepolku on pakollinen.

```sh
tools/service_pro/build_studio.sh "$HOME/Desktop/OpenHVAC Service Pro Studio.app" "dist/Studio.app" \
  "$HOME/Desktop/OpenHVAC Service Pro C203.app/Contents/Resources/Service/c203.json"
tools/service_pro/test_studio.sh "dist/Studio.app"
```

Kolmas argumentti on valinnainen. Ilman sitä pistekirjastossa on 42 pistettä. Rakentaja kokoaa uuden paikallisesti allekirjoitetun sovelluksen. Lähteen Service-hakemisto voi sisältää kohdekohtaisia tietoja. Pidä koottu sovellus yksityisenä. Windows-asennusohjelma, Wine, lisenssit ja valmistajan komponenttikirjasto eivät kuulu lähdekoodiin tai rakennusvaiheeseen.

`macos/OpenHVACApp.swift` perustuu Open-HVACin haaraan `feature/service-pro-v05`, muutokseen `2dc239a`. Studio näyttää natiivin SwiftUI-ikkunan. Vanha Python- ja WebKit-palvelu käynnistyy vasta huoltoikkunan avauksesta. Studio käyttää saman Python-ajoympäristön erillisiä lyhytikäisiä prosesseja. Kysely ja vastaus kulkevat JSON-muodossa vakiovirroissa. Studio ei avaa HTTP-palvelinta.

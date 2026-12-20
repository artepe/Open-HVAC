# Ouflex Engineering Studio – yhteensopivuus ja testitulokset

Testipäivä 14.12.2026. [Käyttö ja kokoaminen](../../../../tools/service_pro/README.md) · [EK1-tutkimus](../README.md) · [Kytkentäaineiston sarakkeet](../offline/README.md)

## Tulokset lyhyesti

| Toiminto | Tulos ja rajaus |
|---|---|
| SwiftUI-editori, paikalliset versiot ja palautus | Toimivat M1-Macilla. Testattu myös ikkunasta käsin nimeämällä mittaus, tallentamalla, vertaamalla ja palauttamalla. |
| Kytkentä-CSV ja EK1-loki | Varmennettu synteettisellä aineistolla Open-HVACin tulkinnoilla. EK1-rakenne on kohdekohtainen. |
| Simulaatio, trendit ja hälytykset | Käynnistys, arvot, aktiivinen ja poistunut hälytys näkyivät käyttöliittymässä. Simulaatiomalli on kokeellinen. |
| Modbus TCP | Testattu paikallisella palvelimella. Fyysisen kohteen kartoitus ja toiminta jäivät testaamatta. |
| Wine-tunnistus ja prosessikutsu | Wine löytyi Macilta. Keinotekoinen asennushakemisto ja korvaava käynnistin varmistivat argumentit, työkansion ja ympäristön. |
| OuflexTool 2.13.6 ja .flprj | Asennus epäonnistui kahdella Wine-versiolla. Varsinaisen ohjelman käyttöä, tiedoston avautumista ja lisenssin toimintaa ei saatu varmennettua. |

## Oumanin julkaisu ja riippuvuudet

Oumanin palvelimen juurisivu vastasi tyhjällä sivulla. [Valmistajan hakemistosta](https://ouflextool.ouman.net/downloads/Info/Old%20Ouflex%20Tool/) ladattiin [OuflexTool_2.13.6.exe](https://ouflextool.ouman.net/downloads/Info/Old%20Ouflex%20Tool/OuflexTool_2.13.6.exe). BA Tool on eri tuote. Latauksen koko oli 133 217 696 tavua. Paikallinen SHA-256 oli `06fc2fd208020ea437c950c3674c227c951acb5c7009fd0d2926b9b0f8d87015`. Innoextract 1.9:n tarkistussummatesti onnistui. Tämä on latauksen tunniste. Valmistajan julkaisemaa vertailutiivistettä tai Authenticode-allekirjoitusta ei varmennettu.

| Havainto | Merkitys |
|---|---|
| PE32, Inno Setup 5.5.3 (asennusloki) | Windowsin 32-bittinen asennusohjelma. Innoextract ilmoittaa tietomuodon versioksi 5.5.0. |
| ProjectManager.exe, ApplicationBuilder.exe, ApplicationDebugger.exe | Windows GUI, PE32, CLR-liput 0x3 sisältävät 32BITREQUIRED-lipun. Kaikkien ohjelmien .config ilmoittaa .NET Framework 4.0:n. Projektinhallinnan ja editorin asetuksissa on myös legacy V2 -aktivointikäytäntö. |
| dotNetFx40_Full_x86_x64.exe | Paketti sisältää Microsoftin .NET 4 -asentimen. Wine Mono ei osoittautunut tässä kokeessa toimivaksi korvaajaksi. |
| DeviceFileTransferWrapper.dll, oncrpc.dll, portmap.exe | Natiiveja 32-bittisiä Windows-osia. Näistä ei päätelty tuettua ohjelmistorajapintaa. |
| WinSCP, pakkauskirjastot, kaavio- ja lisensointiosat | Havainto paketin sisällöstä. Kaikkien osien tarvetta yksittäisessä käyttötavassa ei testattu. |

[Oumanin vanhan esitteen sivu 3](https://ouman.fi/wp-content/uploads/2018/08/Ouflex-Tool-Ounet-j%C3%A4rjestelm%C3%A4esite__brochure__fi.pdf#page=3) mainitsee 300 Mt levytilaa, 2 Gt muistia, suositellun 1280 × 1024 -näytön, testit Windows XP:llä, Vistalla ja Windows 7:llä sekä USB-avaimen. Nämä ovat historiallisia tietoja. Version 2.13.6 mukana toimitettu julkaisutieto 14.8.2025 kertoo HASP-ajurin asennuksen poistosta sekä WinSCP:n ja verkkolisenssin päivityksestä. Ajantasaista versiokohtaista Windows-tukimatriisia tai valmistajan macOS- tai Wine-tukea ei löytynyt.

[Oumanin tuotesivu](https://ouman.fi/tuote/ouman-ouflex/ouflex-tool-ohjelmointityokalu/) kuvaa koulutuksen, lisenssin, 14 päivän kokeilun ja rajoitetun Light-käytön. Noudata Oumanin käyttöehtoja. Studio ei aktivoi ohjelmaa eikä muuta sen lisensointia.

## Tiedostot ja rajapinnat

Seuraavat tiedot perustuvat [valmistajan paketissa](https://ouflextool.ouman.net/downloads/Info/Old%20Ouflex%20Tool/OuflexTool_2.13.6.exe) toimitettuihin julkaisuhistorioihin `fi/webpage/release.htm` ja `en-GB/webpage/release.htm`. Ne kertovat alkuperäisen ohjelman toiminnoista. Kaikkia vanhoja ominaisuuksia ei voitu tarkistaa nykyisessä käyttöliittymässä.

| Aineisto | Valmistajan kuvaus | Studio |
|---|---|---|
| .flprj | Versio 2.11 mainitsee projektin avaamisen Resurssienhallinnasta | Kokeellinen avaaminen Wine-ympäristön tiedostokytkennällä. Sisältöä ei tulkita. |
| .dev ja XML | Laitekohtainen tuonti ja kuvaustiedostojen muokkaus, versio 2.4 | Ei automaattista muunnosta |
| Objektieditorin CSV | Vienti 2.9.2, tuonti ilmoitettu tukemattomaksi. Vientikorjaus 2.11 | Eri aineisto kuin Open-HVACin yhdeksän sarakkeen kytkentä-CSV |
| Trendit | CSV-tuonti ja -vienti sekä kuvatallennus 2.10 | Oma aikasarjavienti. Kenttien yhteensopivuutta valmistajan trendien kanssa ei ole osoitettu. |
| Sovellukset | [Tuotesivu](https://ouman.fi/tuote/ouman-ouflex/ouflex-tool-ohjelmointityokalu/) kuvaa tallennuksen tiedostoon tai käyttäjän kirjastoon | Omat .ohstudio-projektit. Ei valmistajan komponentteja tai projektikäännöstä. |

Julkisesta tuotesivusta, esitteestä tai paketin julkaisutiedoista ei löytynyt tuettuja Project Manager -komentorivivalintoja, SDK:ta tai automaattisen projektinmuunnoksen sopimusta. Havainto ei sulje pois kumppaneille toimitettavia muita ohjeita. Project Manager käynnistetään ilman valmistajakohtaisia valintoja. Tiedostokytkennässä käytetään Wine 11.23:n omassa `wine start /?` -ohjeessa kuvattua `start /unix` -toimintoa. Käyttäjä valitsee paikallisen tiedoston ja hyväksyy käynnistyksen. [Winen dokumentoitu käynnistystapa](https://wiki.debian.org/Wine) edellyttää toimivaa Wine-ympäristöä. Kohteena olevan Windows-ohjelman tulee olla rekisteröity tiedostopäätteelle.

## Wine-kokeet

MacBook Air M1, arm64, macOS 27.2 (26B5091g). Rosetta 2 asennettiin käyttäjän luvalla. [WineHQ:n macOS-jakelun](https://github.com/Gcenx/macOS_Wine_builds) x86_64-pakettien SHA-256-tiivisteitä verrattiin julkaisutietoihin. Molemmille luotiin omat Wine-ympäristöt.

| Testi | Havainto |
|---|---|
| [Wine Devel 11.23](https://github.com/Gcenx/macOS_Wine_builds/releases/tag/11.23), Wine Mono 11.3.0 | Wine käynnistyi ja `wine cmd /c ver` vastasi. Asennus päättyi kahdesti koodiin 41 ennen tiedostojen asentamista. Wine kirjasi c0000005- ja c0000029-poikkeukset sekä pinon rajavirheen. |
| [Wine Stable 11.0](https://github.com/Gcenx/macOS_Wine_builds/releases/tag/11.0_1), Wine Mono 10.4.1 | Asennus päättyi koodiin 41 samaan kohtaan. |
| ProjectManager.exe erillisestä paikallisesta testipurusta | 11.23:ssa prosessi käytti yhden ytimen eikä näyttänyt ikkunaa noin minuutissa. Koe pysäytettiin. Myöskään Mono-tulkkikoe ei avannut käyttöliittymää. 11.0:ssa Mono raportoi natiivin kaatumisen ja paluukoodi oli 3. |

Testipurku ei vastaa onnistunutta Windows-asennusta. Havainnot eivät yksilöi juurisyytä. Näillä tuloksilla ei voi luvata toimivaa Wine-käyttöä. Ohjelmaan ei tehty muutoksia. Asennusohjelmaa tai sen sisältöä ei sisällytetty Studioon. Fyysistä säädintä ei käytetty.

## Toistettavat tarkistukset

Aja komennot arkiston juuresta käyttäen yllä kuvatulla tavalla koottua paikallista sovellusta.

```sh
tools/service_pro/test_studio.sh "dist/Studio.app"
runtime="dist/Studio.app/Contents/Resources/Python/bin/python3.12"
"$runtime" -B -m unittest discover -s tests
"$runtime" -B -m unittest discover -s docs/ouman/bench
```

- Ouflex-osakokonaisuuden 49 testiä läpäistiin. Ne sisältyvät koko `tests`-hakemiston 63 onnistuneeseen testiin. Erillisiä penkkitestejä läpäistiin neljä.
- Swift-testit varmistivat graafin, syklien torjunnan, puuttuvat tulot, simuloinnin, version vertailun, varmistuksen, palautuksen, Wine-kutsut testiohjelmalla ja tapahtumien tallennuksen.
- Kokonaiskokeessa Swift kutsui sovellukseen pakattua Pythonia. Paikallinen palvelin vastaanotti yhden FC03-luvun ja palautti −12,3. Siirtyminen simulaatioon ei tuottanut lisäliikennettä. Pythonin erillisissä testeissä kaikkia neljää lukufunktiota kokeiltiin ja väärät funktiot torjuttiin ennen yhteyttä.
- Molemmat macOS-ikkunat tarkastettiin. [Kaaviokuva](graph.png) ja [trendikuva](trend.png) ovat synteettisestä esimerkistä. Sovelluksen paikallinen allekirjoitus läpäisi `codesign --verify --deep --strict` -tarkistuksen. Koonti on paikallinen kehitysversio, jolle ei tehty Applen notarointia.

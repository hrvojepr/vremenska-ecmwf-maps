# Vremenska FIX12: automatske ECMWF karte

## Korak 1: GitHub Pages (javni repozitorij samo za karte)

1. Kreiraj **javni** repozitorij `vremenska-ecmwf-maps` na korisniku `hrvojepr`.
2. Dodaj `.github/workflows/ecmwf-pages.yml` i `scripts/make_maps_auto.py` iz ovog paketa.
3. U Settings > Pages odaberi **Source: GitHub Actions**.
4. U Actions pokreni `Vremenska ECMWF - auto Pages` ručno prvi put.
5. Provjeri da je `manifest.json` dostupan na GitHub Pages adresi repozitorija i da sadrži 85 kadrova.

Workflow je zakazan dvaput dnevno (09:37 i 21:37 UTC). Pokušava posljednji 00/12 UTC ciklus, a zatim prethodni. Objavljuje samo ako svih 85 kadrova uspije. Neuspjela obrada ne mijenja prethodnu objavu.

**GitHub Free:** Pages zahtijeva javni repozitorij. Nemoj mijenjati privatnost Android projekta ni postojećeg TEST1 repozitorija.

## Korak 2: Android

`android/EcmwfMapUpdater.java` je zasebna klasa za preuzimanje kompletnog skupa karata u lokalnu predmemoriju. Ona sama po sebi ne mijenja postojeću aplikaciju. Integraciju s `EcmwfMapTestView.java` napravi tek nakon potvrde javnog URL-a i testa učitavanja, kako ne bismo narušili FIX12 TEST3E.

Po uspješnom preuzimanju treba čitati manifest i WebP kadrove iz `getFilesDir()/ecmwf_online/current`, uz fallback na postojeće ugrađene karte. Korisnički prikaz treba osvježiti nakon promjene ciklusa.

## Sigurnost

- Nema API ključeva.
- Ne objavljuje se izvorni Android kod.
- Svih 85 kadrova validira se prije objave.
- ECMWF Open Data, CC BY 4.0, obavezna atribucija.
- Nema automatske objave dok sam ne uključiš Pages i pokreneš workflow.

# ContiTool, versione personalizzata

[English](README.en.md) · [Русский](README.md) · [Registro delle modifiche](CHANGELOG.md)

ContiTool è un programma per la diagnosi e il backup al banco delle centraline VAG MQB tramite CAN: gateway J533, quadri strumenti FPK_E e Kombi, BCM J519, radar ACC e bloccasterzo ELV. L'autore è **PerkTheFox**: [progetto originale](https://github.com/perkthefox/mqb_contitool).

Questo repository contiene una **versione non ufficiale**, `v2.3.0-rc63-fork.7`, basata sulla `v2.3.0-rc63` ufficiale. Non ci sono ancora pacchetti pronti: va [avviata dal codice sorgente](#avvio-dal-codice-sorgente).

## Differenze rispetto alla versione originale

La fork parte dalla [`v2.3.0-rc63`](https://github.com/perkthefox/mqb_contitool/releases/tag/v2.3.0-rc63) ufficiale e ne conserva tutte le funzioni. Protocolli CAN, somme di controllo e crittografia provengono da lì. I dettagli di ogni versione sono nel [CHANGELOG](CHANGELOG.md).

| Area | Che cosa aggiunge o cambia questa fork |
| :--- | :--- |
| **Lingue** | Interfaccia italiana completa. I testi rimasti in inglese o in russo sono tradotti in tutte e cinque le lingue. I file di lingua si possono importare, esportare e rimuovere dal programma. |
| **Interfaccia** | Impostazioni estese, cartella di lavoro a scelta, finestre adatte a schermi piccoli, registro che segue l'ultima riga, più centraline aperte insieme. |
| **Demo** | Tutte le sezioni si possono esplorare offline con centraline inventate. |
| **Diagnostica in sola lettura** | Stato della protezione componenti con l'ora di lettura (attiva, non attiva, sconosciuta, non aggiornata), KL15 come lo vede il BCM, moduli appresi per la CP, ora di lettura dei codici guasto. |
| **Confronto offline** | Due backup BCM salvati affiancati, senza collegamento e senza mostrare chiavi. |
| **Scritture e backup più sicuri** | I backup BCM hanno una somma SHA-256. Il ripristino BCM scrive solo i dataset di parametrizzazione, su un'unità compatibile, dopo un backup riletto, e controlla ogni blocco. Chiavi, telecomandi e dati CP ne restano sempre fuori. |
| **Privacy** | Le segnalazioni nascondono chiavi, VIN, FAZIT, numeri di serie e dati personali, escludono le tracce grezze e mostrano un'anteprima. |
| **Aggiornamenti** | Controllo proprio, separato da quello ufficiale. |

**Non incluso.** Questa fork non aggiunge modi per ottenere credenziali, aggirare la protezione componenti o trasferire dati antifurto oltre a ciò che la versione ufficiale contiene già. È stato escluso un confronto tra le chiavi di gateway e BCM presente nelle build di prova locali. L'adattamento della protezione componenti va eseguito con la procedura autorizzata del costruttore.

**Limiti.** I test automatici usano dati sintetici. Le modifiche non sono validate del tutto su centraline reali. Prima di segnalare un problema al progetto originale, verificate che si presenti anche con la versione ufficiale.

## Prima di collegarsi

- Usate il programma solo al banco, con centraline smontate e alimentazione stabilizzata a 12,5–13,8 V.
- Salvate e verificate sempre un backup completo prima di scrivere.
- Il programma è fornito senza garanzia. Una scrittura interrotta può rendere inutilizzabile la centralina.

## Avvio dal codice sorgente

Serve Python 3.12 o successivo.

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python3 conti_cp_tool.py         # senza argomenti: interfaccia grafica
python3 conti_cp_tool.py demo    # demo senza hardware
```

Centraline supportate, cablaggio, comandi e domande frequenti sono descritti nel [README inglese](README.en.md#supported-vag-mqb-ecus).

## Licenza

ContiTool © 2026 PerkTheFox, [PolyForm Noncommercial 1.0.0 con termini aggiuntivi](LICENSE). Fa fede solo il file `LICENSE`. La vendita non è consentita, e le versioni modificate devono restare aperte alle stesse condizioni. Altri avvisi: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

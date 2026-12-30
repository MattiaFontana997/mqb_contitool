# Esempi dimostrativi / Demo samples

🇮🇹 [Italiano](#italiano) · 🇬🇧 [English](#english)

## Italiano

Centraline inventate per provare ContiTool senza adattatore e senza auto. Nessun file proviene da un veicolo. Ogni centralina contiene il contrassegno `DEMO-NOT-REAL`, i FAZIT iniziano con `TST-` e qui non c'è alcuna immagine firmware.

### Avviare la demo

```bash
python conti_cp_tool.py demo
python conti_cp_tool.py demo --lang it
ContiTool.exe demo
```

Oppure dal programma: menu **Guida**, voce della modalità demo. Si apre una seconda finestra; la prima conserva adattatore, impostazioni e file.

La barra gialla e il prefisso `[DEMO]` nel titolo sono sempre visibili. Dalla barra si può:

- **aprire un esempio**: una delle sette centraline;
- **scegliere come finisce la prossima operazione**: riesce, errore, timeout o perdita di connessione.

Per uscire basta chiudere la finestra: una demo non può diventare il programma reale.

### Che cosa la demo non può fare

- Non apre adattatori: python-can, porte seriali, J2534, D-PDU e CAN Hacker sono bloccati.
- Non esegue operazioni del motore diagnostico: ognuna è sostituita da una simulazione. Quelle senza simulazione vengono rifiutate.
- Non tocca le impostazioni né i dump reali. I suoi file stanno in `contitool_demo`, accanto al programma.

Il programma reale, a sua volta, rifiuta questi file nelle finestre di apertura e nei comandi che possono raggiungere una centralina.

### Contenuto

| Cartella | Contenuto |
| :--- | :--- |
| `j533` | Gateway: DataFlash, Uflash, EEPROM, OPBT. La CodeFlash viene composta all'avvio da pochi campi (`codeflash_fields.json`) e non è un firmware |
| `fpke`, `kombi` | Quadri strumenti: DataFlash e, per FPK_E, Extra Area |
| `bcm` | Chiavi e copie NvM di due unità (A e B) da confrontare |
| `mrr`, `ars4b` | Radar: DataFlash |
| `elv` | Bloccasterzo: DataFlash da 32 KB |
| `datasets` | XML da importare nella parametrizzazione del gateway |
| `reports` | Codici guasto, registro di sessione e traccia CAN di esempio |

In ogni cartella di centralina, `unit.json` contiene gli identificativi e i guasti e `results.json` i risultati delle operazioni simulate.

### Rigenerare e verificare

```bash
python scripts/build_examples.py            # riscrive i campioni
python scripts/build_examples.py --check    # controlla che siano aggiornati
python -m pytest tests/test_demo.py
python scripts/demo_screens.py dist/demo-screenshots
```

L'ultimo comando visita pagine, finestre, menu e messaggi nelle cinque lingue. Salva le schermate in `<lingua>/<centralina o sezione>/` ed elenca in `findings.json` testi tagliati, sovrapposizioni e scorrimenti laterali. `--width` e `--height` cambiano la dimensione della finestra.

## English

Made-up control units for trying ContiTool without an adapter or a car. No file comes from a vehicle. Every unit carries the mark `DEMO-NOT-REAL`, every FAZIT starts with `TST-`, and there is no firmware image here.

### Start the demo

```bash
python conti_cp_tool.py demo
python conti_cp_tool.py demo --lang en
ContiTool.exe demo
```

Or from the program: the demo entry in the **Help** menu. It opens a second window; the first keeps its adapter, settings and files.

The yellow bar and the `[DEMO]` prefix in the title are always visible. The bar lets you:

- **open a sample**: one of the seven units;
- **choose how the next operation ends**: success, error, timeout or lost connection.

Close the window to leave: a demo cannot turn into the real program.

### What the demo cannot do

- It opens no adapter: python-can, serial ports, J2534, D-PDU and CAN Hacker are blocked.
- It runs no operation of the diagnostic engine: each is replaced by a simulation, and those without one are refused.
- It does not touch the real settings or dumps. Its files are in `contitool_demo`, next to the program.

The real program in turn refuses these files in its Open windows and in the commands that may reach a control unit.

### Contents

| Folder | Contents |
| :--- | :--- |
| `j533` | Gateway: DataFlash, Uflash, EEPROM, OPBT. The CodeFlash is put together at start from a few fields (`codeflash_fields.json`) and is not firmware |
| `fpke`, `kombi` | Instrument clusters: DataFlash and, for FPK_E, the Extra Area |
| `bcm` | Keys and NvM backups of two units (A and B) to compare |
| `mrr`, `ars4b` | Radars: DataFlash |
| `elv` | Steering lock: 32 KB DataFlash |
| `datasets` | XML files to import into the gateway parametrization |
| `reports` | Sample trouble codes, session log and CAN trace |

In each unit folder, `unit.json` has the identification and trouble codes, and `results.json` the results of the simulated operations.

### Rebuild and check

```bash
python scripts/build_examples.py            # writes the samples again
python scripts/build_examples.py --check    # checks that they are up to date
python -m pytest tests/test_demo.py
python scripts/demo_screens.py dist/demo-screenshots
```

The last command visits pages, dialogs, menus and messages in all five languages. It saves pictures to `<language>/<unit or section>/` and lists cut texts, overlaps and sideways scrolling in `findings.json`. `--width` and `--height` change the window size.

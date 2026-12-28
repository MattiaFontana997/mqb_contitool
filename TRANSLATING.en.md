# Translating ContiTool

[Русский](TRANSLATING.md) · [English source](src/contitool/locales/en.json) · [Russian source](src/contitool/locales/ru.json)

You can install a translation with a text editor and a single JSON file. No build, Python installation or connection to a vehicle is required. Russian, English, Italian, Turkish and Simplified Chinese ship with the application.

## Try a small translation

1. Save the example below as `fr.json` in UTF-8.
2. In ContiTool, choose **View → Languages and translations… → Translation files → Open folder**. The language menu in the top right also opens the language settings.
3. Copy `fr.json` into that folder. Choose **Translation files → Refresh list**, select **Français** and click **Apply**.
4. Look for **Analyser le bus CAN** on the start screen. You can check the label without clicking the button. Edit the file and refresh the list again to preview your changes immediately. Opening the language menu also picks up packs you added, edited or removed.

```json
{
  "version": 1,
  "language": "fr",
  "name": "Français",
  "messages": {
    "common.cancel": "Annuler",
    "common.file": "Fichier",
    "common.select_ecu": "Sélectionner un calculateur",
    "labels.targets.full_can_bus": "Tout le bus CAN",
    "ui.start.open_recent": "Ouvrir {folder}",
    "ui.start.scan_bus": "Analyser le bus CAN"
  }
}
```

The filename must match `language`. For Brazilian Portuguese, use `pt-BR.json`, `"language": "pt-BR"` and `"name": "Português (Brasil)"`. You may include a script subtag, as in `zh-Hant`. Use the language's own name for the menu. Choose an unused code for a new language. A file with the code of a bundled language [updates its texts](#update-a-bundled-language).

## Where to install a pack

| System | Folder for JSON files |
| --- | --- |
| Windows | `%APPDATA%\ContiTool\translations` |
| macOS | `~/Library/Application Support/ContiTool/translations` |
| Linux | `$XDG_DATA_HOME/ContiTool/translations` or `~/.local/share/ContiTool/translations` |

Set `CONTI_CP_LANG_DIR` to use another directory. To preview a language from the command line, run `contitool --lang fr gui` or `contitool --lang fr --help`. The GUI checks `--lang`, then `CONTI_CP_LANG`, the saved selection and finally the system language. Commands started in a terminal use the system language unless you set one of the first two. On Windows this is the display language. If no matching pack is installed, ContiTool uses English. In the desktop app you can simply use the language menu.

You can also manage packs without opening the folder. **Translation files** in the language dialog, which **Settings → Languages and translations…** opens too, offers:

- **Import translation…** checks a JSON file and copies it under the right name, so the downloaded file may be called anything. Replacing an installed pack asks first and keeps the old one as `<code>.json.bak`.
- **Export…** saves the selected language with every key. Untranslated entries are empty. A bundled language is exported with your update applied. To import a copy as a separate variant, give it a new code and name.
- **Remove…** moves an installed pack to the recycle bin. Bundled languages cannot be removed: for them the menu offers **Restore original…**, available while an update file is installed.

Choose **System language** in **Settings** to follow the operating system again after picking a language.

## Update a bundled language

You can correct English, Russian, Italian, Turkish or Chinese without waiting for a release. Export the language, edit the texts, keep `language` as it is and import the file. A short file with only the texts you want to change works too.

- The catalogs that ship with ContiTool are never written to. The update is a separate file in the translations folder, and ContiTool combines the two when it loads them.
- Import asks first, showing how many texts will change, and saves only the differing entries. The untouched texts keep receiving the improvements of later releases.
- Any entry that is missing or has incorrect placeholders or markup keeps its original text. If the whole file is damaged, the bundled language is used unchanged. The language dialog lists the errors.
- If a later release changes the English wording of an entry, ContiTool returns to its own translation for that entry and lists it. This relies on the `source` fingerprints, which import adds for you. Files copied into the folder by hand should include them.
- A new import replaces the previous update, which is kept as `<code>.json.bak`. To go back to it, copy it elsewhere, remove `.bak` from its name and import it.
- **Restore original…** moves the update to the recycle bin and brings the original texts back at once.

Exported reports with separate Russian and English fields keep the original wording in those fields. The update also applies to command-line output.

## What to translate

Use **Translation files → Save English template…** to export a full copy. Save it in your work folder, rename it and set `language` and `name`. Keep `version` at `1`. Within `messages`, edit the values on the right. The keys on the left connect each message to its place in the application.

| Section | Contents |
| --- | --- |
| `common`, `ui.start`, `ui.header`, `labels.targets` | Common actions, connecting and selecting an ECU |
| `ui.dialog`, `ui.language`, other `ui.*` | Dialogs, preferences and workspaces |
| `labels`, `core`, `can`, `progress`, `report` | Status, parameters, operation messages and reports |
| `cli` | Command-line output and help |
| `dtc` | Diagnostic descriptions grouped by ECU family |

- Keep labels short and terminology consistent. Review warnings, actions and their consequences carefully. Preserve negations, numbers, units, filenames and technical identifiers.
- You may reorder named placeholders. For example, `Open {folder}` becomes `Ouvrir {folder}`. Keep the names inside braces unchanged. Use `\n` for line breaks in JSON. Preserve markup, link targets and significant spaces.
- Skip a key or set it to `""` until the translation is ready. For `pt-BR`, ContiTool checks `pt-BR`, then `pt`, then `en`. An entry with incorrect placeholders also falls back. If you leave English text in a template, the coverage count includes it as a filled entry.
- Each key must appear once. Duplicate keys, an unsupported version or invalid JSON prevent the file from loading. The language dialog shows details. Each pack may be up to 16 MiB.
- Native dialogs and standard buttons use the available Qt and operating system translations. Technical identifiers, commands and data returned by an ECU remain unchanged.

## Check and update your translation

Run these commands from the repository root or the unpacked translation kit with Python 3.12 or later. No application dependencies are needed. Windows users can replace `python3` with `py -3.12`. If you installed the Python package, `contitool-i18n` and `python -m contitool.localization` provide the same commands.

```bash
python3 scripts/translations.py path
python3 scripts/translations.py list
python3 scripts/translations.py create fr --name "Français" --scope common --scope ui.start --output work
python3 scripts/translations.py check work/fr.json
python3 scripts/translations.py sync work/fr.json --output updated
python3 scripts/translations.py check updated/fr.json --strict
```

- `create` starts with empty entries. Omit `--scope` to include all sections. To prefill the values, add `--base en` or `--base ru`.
- `check` validates the file, keys, placeholders and markup. Errors and unknown keys produce a nonzero exit code. Add `--missing` to list untranslated keys. With `--strict`, missing entries and unconfirmed English text also count as errors, so the final example will pass once you fill in every string.
- Text identical to English is counted separately from missing entries. Identifiers, acronyms, numbers and units count as technical terms (`--unchanged` lists them). Anything else is reported as `to verify`. Translate it, or add its key to `"unchanged": ["common.terminal"]` next to `messages` if the wording is meant to stay the same. Remove a key from this list when you translate it.
- `sync` writes a new file, keeps existing translations, adds blank entries for new keys and lists obsolete keys. Your original stays intact. If placeholders changed, correct the affected strings or clear them before syncing.
- `create`, `sync` and the template exported by the app record a fingerprint of each English text under `source`. If the English wording later changes under the same key, `check` and `sync` list it as `English text changed`, and `--strict` fails. The old translation stays in use. Review it, then run `sync` with `--confirm KEY` (repeatable, or `--confirm all`).
- For a pack without fingerprints, including the bundled ones, compare with an earlier release: `check --previous v2.3.0-rc58`. In a Git checkout this skips translations edited since that revision. Without Git, pass the path to the earlier `en.json`.
- Unfinished translations are kept in `translations/drafts/`. They are not part of the application until they are complete and moved to `src/contitool/locales/`. To preview one, copy it to the user folder.
- You can associate the [JSON schema](translations.schema.json) with your editor. Use the checker to verify keys and placeholders against the current catalog.

## Contribute a bundled language

Place the completed file in `src/contitool/locales/` as `<code>.json` and run `python3 scripts/translations.py check --strict`. The application, tests and build find the catalog automatically. For language names such as `Italiano` in `--lang`, add an alias in `src/contitool/i18n.py`, and set the thousands separator in `grouped_number` if it is not a comma. Check the narrowest window, ECU selection, language switching, warnings and help. In your pull request, mention the language and the screens you checked.

For developers, use stable identifiers such as `tr("ui.start.open_recent", folder=path.name)`. When revising a sentence, keep its key if the meaning is the same. Add or update the values in every bundled catalog. Format numbers, addresses and filenames in code.

`python3 scripts/check_ui_strings.py` finds user-facing text written directly in the code, unknown keys and missing placeholder values. The test suite runs it too. If a text must stay the same in every language, such as an identifier or a protocol term, add it to the exceptions in that script with the reason.

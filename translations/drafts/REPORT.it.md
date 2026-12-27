# Bozza italiana: stato e revisione

Catalogo: `translations/drafts/it.json`. Chiavi inglesi di riferimento: 8788.

| Tappa | Voci | Completamento |
|---|---:|---:|
| Prima della revisione | 5889 | 67,47% |
| Dopo la revisione | 6000 | 68,74% |
| Traduzione delle voci ordinarie | 6991 | 79,55% |

Dei 6991 testi presenti, 177 sono uguali all'inglese perché tecnici. Le 1797 voci mancanti sono in inglese e richiedono una revisione separata: vedere [REVIEW.it.md](REVIEW.it.md). Finché mancano, il catalogo resta una bozza e non è incluso nel programma.

## Completamento per area

| Area | Tradotte | Totale | |
|---|---:|---:|---:|
| Interfaccia grafica | 1764 | 2728 | 65% |
| Testi comuni | 191 | 230 | 83% |
| Etichette | 378 | 406 | 93% |
| Operazioni e connessione | 806 | 1148 | 70% |
| CLI | 262 | 454 | 58% |
| Analisi di file e dump | 281 | 513 | 55% |
| Codici guasto | 3305 | 3305 | 100% |
| Rapporto problema | 3 | 3 | 100% |
| Avanzamento | 1 | 1 | 100% |

### Mancanti per sezione

| Sezione | Mancanti | Totale |
|---|---:|---:|
| `ui.mrr` | 183 | 334 |
| `ui.elv` | 171 | 331 |
| `cli.main` | 161 | 372 |
| `ui.cluster` | 152 | 359 |
| `ui.ars4b` | 130 | 282 |
| `ui.dialog` | 117 | 429 |
| `ui.bcm` | 105 | 177 |
| `can.elv` | 90 | 129 |
| `can.fpke` | 78 | 141 |
| `ui.ecu` | 74 | 253 |
| `can.kombi` | 65 | 96 |
| `core.patcher` | 62 | 71 |
| `can.mrr` | 57 | 93 |
| `core.fpke` | 56 | 101 |
| `can.workflows` | 43 | 235 |
| `common` | 39 | 230 |
| `cli.formatting` | 31 | 76 |
| `core.ars4b` | 29 | 59 |
| `core.crypto` | 23 | 27 |
| `labels.core` | 22 | 281 |
| `core.kombi` | 18 | 22 |
| `core.mrr` | 18 | 44 |
| `ui.status` | 14 | 55 |
| `core.analyzer` | 9 | 25 |
| `can.ecus` | 8 | 59 |
| `core.elv` | 7 | 19 |
| `ui.fpke` | 7 | 16 |
| `ui.ars4b_overview` | 4 | 21 |
| `core.elv_spc` | 3 | 12 |
| `core.frf` | 3 | 17 |
| `labels.can` | 3 | 58 |
| `ui.fpke_dataset` | 3 | 98 |
| `core.bcm` | 2 | 2 |
| `core.fpke_dataset` | 2 | 48 |
| `labels.dialog` | 2 | 38 |
| `ui.kombi` | 2 | 5 |
| `ui.main_window` | 2 | 76 |
| `can.payloads` | 1 | 1 |
| `labels.main_window` | 1 | 1 |

## Terminologia

| Inglese | Italiano |
|---|---|
| adapter | adattatore («interfaccia» solo per *interface*, GUI e nomi propri) |
| instrument cluster | quadro strumenti («quadro» da solo indica l'accensione) |
| ECU / slave ECU | centralina / centralina a valle |
| fault code, DTC | codice guasto, DTC |
| part number | codice ricambio |
| report | rapporto |
| component protection | protezione componenti |
| application image / mode | immagine / modalità applicativa |
| region | area |
| raw CAN | CAN raw |
| unexpected | imprevisto |
| rpm | giri/min |
| 09 BCM, VCI | il 09 BCM, la VCI |
| Komfort CAN, Diagnosis CAN | CAN Comfort, CAN Diagnosi |

Messaggi, errori e istruzioni nelle finestre: infinito («Controllare…», «Scegliere…»). Pulsanti, menu, caselle e titoli delle finestre di selezione file: imperativo («Apri»).
Nella prima revisione le regole hanno modificato 111 testi oltre ai 119 qui sotto.

## Le 119 traduzioni discordanti

A = testo già nella bozza, B = file cumulativo v2. Scelte: A 103, B 16. In 14 casi il testo scelto è stato poi adeguato alla terminologia.

| Chiave | Scelta | Adeguata |
|---|:-:|:-:|
| `can.ars4b.13_ars4b_radar_detected_j533_sub_bus` | A |  |
| `can.ars4b.active_counter_cp_cnt` | A |  |
| `can.ars4b.active_dtc_u110100` | A |  |
| `can.ars4b.application_auto_vfbl` | A |  |
| `can.ars4b.application_image_crc_32_mismatch_0x_calc` | A | sì |
| `can.ars4b.ars4b_application_image_too_short_its_crc` | B |  |
| `can.ars4b.ars4b_radar_0x757_0x7c1_did_not_answer` | A |  |
| `can.ars4b.ascii_intel_hex_file_was_provided_raw` | B |  |
| `can.ars4b.ascii_motorola_s_record_s0_s3_file` | B |  |
| `can.ars4b.b_name_block_bi_nblocks_returned_resp` | A |  |
| `can.ars4b.blank_check_passed_blank_count_blank_count` | B |  |
| `can.ars4b.block_b_name_programmed_wr_elapsed_s` | A |  |
| `can.ars4b.block_descriptor_not_found_not_ars4b_application` | B |  |
| `can.ars4b.checking_dataflash_backup_0x00800000` | B |  |
| `can.ars4b.chunk_base_must_be_multiples_8` | B |  |
| `can.ars4b.chunk_tail_verification_failed_0x_tail` | A |  |
| `can.ars4b.container_emem_flashed_via_uds_radar_booted` | A |  |
| `can.ars4b.d_pdu_adapter_could_not_open_hardware` | B |  |
| `can.ars4b.empty_application_image` | B |  |
| `can.ars4b.empty_ars4b_application_image` | B |  |
| `can.ars4b.entered_application` | A |  |
| `can.ars4b.factory_stock_unpatched` | A |  |
| `can.ars4b.flash_not_blank_0x_address_programming_refused` | B |  |
| `can.ars4b.found_dtcs_count_dtc_fault_s_active` | A |  |
| `can.ars4b.found_verified_existing_dump_existing_app_path` | A |  |
| `can.ars4b.including_db_51_calibration` | A |  |
| `can.ars4b.invalid_ars4b_application_block_descriptor_expected` | B |  |
| `can.ars4b.invalid_db_51_calibration_block_expected_compressed` | A |  |
| `can.ars4b.invalid_read_frame_size` | A |  |
| `can.ars4b.invalid_signed_datablock_b_name_expected_non` | A |  |
| `can.ars4b.no_datablocks_selected_flashing_odx_frf` | A |  |
| `can.ars4b.no_dtc_faults_stored_radar` | A |  |
| `can.ars4b.none_active_nvm` | A |  |
| `can.ars4b.not_inspected` | A |  |
| `can.ars4b.not_probed` | A |  |
| `can.ars4b.nothing_write` | A |  |
| `can.ars4b.radar_currently_vfbl_bootloader_0xf186_0x02_dtc` | A |  |
| `can.ars4b.radar_passport_pn_txt_sw_sw_txt` | A |  |
| `can.ars4b.radar_state_profile_prof_txt_cp_cp` | A |  |
| `can.ars4b.radar_vfbl_bootloader_29_bit_xcp_unavailable` | A |  |
| `can.ars4b.read_application_image_failed_crc_32_verification` | A | sì |
| `can.ars4b.reading_dtcs_uds_19_02_ff` | A |  |
| `can.ars4b.reading_radar_passport_uds_22_f187_f189` | A |  |
| `can.ars4b.reading_region_region_0x_address_length_bytes` | A |  |
| `can.ars4b.refusing_overwrite_application_0x00fc0000_before` | A |  |
| `can.ars4b.region_region_read_complete_length_bytes_elapsed` | A |  |
| `can.ars4b.reusing_verified_application_backup_0x_base` | A |  |
| `can.ars4b.short_answer_27_03` | A |  |
| `can.ars4b.short_answer_27_11` | A |  |
| `can.ars4b.streaming_b_name_total_kib_compressed_nblocks` | A |  |
| `can.ars4b.unexpected_xcp_dto_data` | A |  |
| `can.ars4b.unknown_region_region` | A |  |
| `can.ars4b.vfbl_memory_reading_unavailable` | B |  |
| `can.ars4b.vfbl_xcp_did_not_respond_exc` | A |  |
| `can.ars4b.write_state_marked_dirty_run_read_based` | A | sì |
| `can.ars4b.xcp_code_flash_read_back_verification_verified` | A |  |
| `can.bcm.09_bcm_0x70e_0x778_did_not_answer_2` | A |  |
| `can.bcm.09_bcm_0x70e_0x778_did_not_respond` | A |  |
| `can.bcm.09_bcm_report_saved_txt_path` | A | sì |
| `can.bcm.bcm_dtcs_cleared_remaining_active` | A |  |
| `can.bcm.bcm_nvm_backup_completed` | A |  |
| `can.bcm.bcm_xcp_agent_did_not_respond_probed` | A |  |
| `can.bcm.checking_17_fpk_e_instrument_cluster_0x714` | A |  |
| `can.bcm.could_not_create_09_bcm_session_folder` | A | sì |
| `can.bcm.could_not_save_09_bcm_report_disk` | A | sì |
| `can.bcm.d_pdu_adapter_could_not_open_hardware` | A | sì |
| `can.bcm.dtc_after_write_unknown` | A |  |
| `can.bcm.dtc_read_failed_exc` | A |  |
| `can.bcm.dtc_unconfirmed` | A |  |
| `can.bcm.empty_nvm_backup` | A |  |
| `can.bcm.no_matching_nvm_blocks_in_backup` | A |  |
| `can.bcm.reading_09_bcm_passport_uds_0x70e_0x778` | A |  |
| `can.bcm.reading_09_bcm_rf_configuration_did_0x0a65` | A |  |
| `can.bcm.reading_component_protection_ks_ffb_remote_key` | A | sì |
| `can.bcm.reading_decoding_dtcs_uds_19_02` | A |  |
| `can.bcm.unsupported_instrument_cluster_answered_address_17` | A |  |
| `can.bridge.closing_can_bridge_returning_j533_gateway` | A | sì |
| `can.bridge.could_not_verify_j533_gateway_returned_application` | A | sì |
| `can.bridge.j533_can_bridge_not_running_stream_was` | A |  |
| `can.bridge.j533_gateway_did_not_confirm_can_bridge` | A |  |
| `can.bridge.j533_gateway_returned_application_mode` | A | sì |
| `can.bridge.j533_transparent_can_bridge_active_diag_can` | A |  |
| `can.bridge.starting_transparent_can_bridge_j533_gateway_diag` | A |  |
| `can.bridge.stream_was_not_sent_it_differs_frame` | A |  |
| `can.canhacker.channel_channel_no_did_not_accept_built` | A | sì |
| `can.canhacker.no_answer_sync_really_can_hacker_port` | A |  |
| `can.canhacker.rx_queue_overflow` | B |  |
| `can.canhacker.unexpected_terminator_response_0x_cmd` | A |  |
| `can.canhacker.unknown_bitrate_bitrate_available_bitrate_index` | A |  |
| `can.coil.check_session` | B |  |
| `can.coil.invalid_reply` | A |  |
| `can.coil.unavailable` | A |  |
| `can.dpdu.adapter_has_no_raw_can_works_only` | A |  |
| `can.dpdu.close_odis_vctool_running_items_while_they` | A | sì |
| `can.dpdu.d_pdu_adapter_provided_only_uds_iso` | A |  |
| `can.dpdu.d_pdu_could_not_reopen_fallback_link` | A |  |
| `can.dpdu.d_pdu_could_not_start_can1_iso` | A |  |
| `can.dpdu.d_pdu_driver_did_not_load_dll` | A |  |
| `can.dpdu.d_pdu_uds_protocol_error_0x_err` | A |  |
| `can.dpdu.d_pdu_unexpected_raw_count_byte_result` | A |  |
| `can.dpdu.d_pdu_vci_send_queue_full` | A |  |
| `can.dpdu.j2534_through_vw_driver` | A |  |
| `can.dpdu.lost_communication_vci_d_pdu_link` | A |  |
| `can.dpdu.module_list_invalid` | A |  |
| `can.dpdu.monitor_stopped` | A | sì |
| `can.dpdu.receiver_busy` | A |  |
| `can.dpdu.rx_queue_overflow` | B |  |
| `can.dpdu.send_cancelled` | A |  |
| `can.dpdu.vci_closed_d_pdu_link` | A |  |
| `can.dpdu.vci_could_not_send_frame` | A |  |
| `can.ecus.clearing_dtcs_0x_tx_id_0x_rx` | A |  |
| `can.ecus.d_pdu_adapter_opened_fixed_links_only` | A |  |
| `can.ecus.found_ecu_diag_addr_part_number_sw` | A |  |
| `can.ecus.found_gateway_19_part_number_sw_version` | A |  |
| `can.ecus.incomplete_dtc_response` | A |  |
| `can.ecus.j533_gateway_fbl_bootloader_skipping_slave_ecu` | A |  |
| `can.ecus.probing_j533_gateway_19_0x710_0x77a` | A |  |
| `can.ecus.reading_dtcs_0x_tx_id_0x_rx` | A |  |
| `can.ecus.uds_identification_dtc_read_clear_can_terminal` | A |  |

## Da rivedere

- Le traduzioni importate sono state controllate su chiavi, segnaposto e terminologia, non rilette tutte una per una.

## Suite di test

Esecuzione completa del 26 dicembre 2026 sul commit `bf1922e` (Windows 11, Python 3.13), senza elencare i file: `python -m pytest -n 8 --dist worksteal`, con `QT_QPA_PLATFORM=offscreen` e `QT_QPA_FONTDIR=C:/Windows/Fonts`.

| Raccolti | Superati | Falliti | Saltati |
|---:|---:|---:|---:|
| 1914 | 1909 | 2 | 3 |

Falliti, anche sul codice precedente alla localizzazione (`4c339bd`):

- `tests/test_dpdu.py::test_a_driver_copied_next_to_contitool_is_offered_first_and_only_64_bit`: trova i driver D-PDU installati sul PC.
- `tests/test_fpke.py::test_gui_opens_dedicated_kombi_screen_for_fpke_uds_and_dumps`: 6 px di scorrimento verticale.

Saltati: 3 test che richiedono collegamenti simbolici, non disponibili su questo sistema.

Il conteggio precedente di 1846 test superati era parziale: il comando `tests/test_*.py` escludeva i 62 test di `tests/openpdu/`. Per la suite completa non indicare i file.

Una cartella `--basetemp` lunga fa fallire `test_issue_215_bcm_automatic_session_report_logging_with_full_k_ffb_and_key_ids`, perché supera il limite di 260 caratteri dei percorsi di Windows. Usare quella predefinita.

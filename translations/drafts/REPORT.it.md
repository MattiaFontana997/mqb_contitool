# Bozza italiana: stato e revisione

Catalogo: `translations/drafts/it.json`. Chiavi inglesi di riferimento: 8728.

| | Prima | Ora |
|---|---:|---:|
| Con testo italiano o invariato | 5889 (67,47%) | 6000 (68.74%) |
| Mancanti (mostrate in inglese) | 2839 | 2728 |

Dei 6000 testi presenti, 128 sono uguali all'inglese perché tecnici. Il catalogo non è completo, quindi resta una bozza e non è incluso nel programma.

## Le 2839 voci mancanti di partenza

| Categoria | Voci | Esito |
|---|---:|---|
| Testo inglese identico già tradotto | 4 | riutilizzate |
| Testo uguale salvo maiuscole | 10 | riutilizzate adattando maiuscole e concordanza |
| Tecniche: sigle, unità, segnaposto, nomi propri | 97 | completate; 3 con unità o congiunzione in italiano |
| Realmente mancanti | 2728 | da tradurre |

Tra le 2728 realmente mancanti:

- 117 sono titoli brevi in maiuscolo (per esempio `KEY SOURCE`, `ODOMETER`). Prima il controllo le considerava tecniche.
- 5 erano già state lasciate in inglese di proposito in una versione precedente:

  - `can.kombi.bypassed_securityaccess_lockout_7f_27_nrc_unlocked`
  - `can.kombi.fd11_supplier_level_7_sl_7_unlocked_2`
  - `can.kombi.fd11_supplier_level_7_sl_7_unlocked_3`
  - `cli.main.mrr_sign_fsc_zero_sig_help`
  - `ui.main_window.last_programming_fingerprint_carries_non_zero`

### Mancanti per sezione

| Sezione | Mancanti | Totale |
|---|---:|---:|
| `cli.main` | 263 | 372 |
| `ui.mrr` | 235 | 334 |
| `ui.elv` | 217 | 331 |
| `can.workflows` | 211 | 235 |
| `ui.cluster` | 199 | 359 |
| `ui.ars4b` | 166 | 282 |
| `ui.dialog` | 161 | 415 |
| `ui.bcm` | 141 | 176 |
| `ui.ecu` | 139 | 250 |
| `core.fpke` | 99 | 101 |
| `can.elv` | 98 | 129 |
| `can.fpke` | 91 | 141 |
| `can.mrr` | 90 | 93 |
| `can.kombi` | 86 | 96 |
| `core.patcher` | 70 | 71 |
| `labels.core` | 59 | 281 |
| `core.ars4b` | 57 | 59 |
| `cli.formatting` | 46 | 76 |
| `core.mrr` | 43 | 44 |
| `common` | 42 | 223 |
| `core.crypto` | 27 | 27 |
| `core.kombi` | 22 | 22 |
| `core.hw_extra` | 21 | 21 |
| `ui.fpke_dataset` | 21 | 98 |
| `core.elv` | 19 | 19 |
| `ui.status` | 17 | 55 |
| `labels.can` | 14 | 58 |
| `core.elv_spc` | 12 | 12 |
| `ui.fpke` | 11 | 16 |
| `core.analyzer` | 10 | 25 |
| `can.ecus` | 9 | 59 |
| `core.fpke_dataset` | 5 | 48 |
| `ui.ars4b_overview` | 5 | 21 |
| `core.zdc` | 4 | 37 |
| `labels.dialog` | 4 | 28 |
| `core.frf` | 3 | 17 |
| `core.bcm` | 2 | 2 |
| `core.checksums` | 2 | 2 |
| `ui.kombi` | 2 | 4 |
| `ui.main_window` | 2 | 76 |
| `can.j2534` | 1 | 9 |
| `can.payloads` | 1 | 1 |
| `labels.main_window` | 1 | 1 |

Elenco completo: `python scripts/translations.py check translations/drafts/it.json --missing`

### Riutilizzi

- `can.workflows.gateway_coding_0x0600_must_be_30_bytes` da `core.zdc.gateway_coding_0x0600_must_be_30_bytes`: La codifica gateway 0x0600 deve essere di 30 byte, ricevuti {coding30_count} B
- `core.mrr.not_odx_file_it_damaged` da `core.frf.not_odx_file_it_damaged`: Non è un file ODX oppure è danneggiato
- `ui.cluster.navigation.ok` da `common.ok_3`: ok
- `ui.cluster.transfer.software` da `common.software`: SOFTWARE
- `cli.formatting.not_learned`: non appreso
- `cli.main.hardware`: Hardware
- `core.ars4b.inactive`: Inattivo
- `ui.ars4b.memory.factory_stock_unpatched`: Originale di fabbrica (senza patch)
- `ui.ars4b.memory.vfbl_bootloader`: Bootloader VFBL
- `ui.bcm.not_polled`: non interrogato
- `ui.ecu.nothing_write`: niente da scrivere
- `ui.elv.locked`: Bloccato
- `ui.status.hardware`: Hardware
- `ui.status.software`: Software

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

Messaggi di registro ed errori: infinito («Controllare…»). Pulsanti e menu: imperativo («Apri»).
Le regole hanno modificato 111 testi oltre ai 119 qui sotto.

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

- Le istruzioni delle sezioni `ui.dialog.zdc` e `ui.ecu` usano ancora in parte l'imperativo («Scegli…»), altre l'infinito: serve una scelta unica.
- Le traduzioni importate sono state controllate su chiavi, segnaposto e terminologia, non rilette tutte una per una.

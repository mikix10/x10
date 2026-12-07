# Table de conformité de la chaîne

<!-- Engendrée depuis docs/conformite/promesses.yaml par
     workspace-tests/test_conformite.py. Ne pas éditer à la main. -->

Révision des promesses : **2026-12-07.5**. **51 promesses**, dont **5 non tenues** (`untested`) : énoncées, et qu'aucun test ne vérifie encore. Les montrer est l'objet de cette table.

Une promesse est un `Invariant` (`earl:TestCriterion`) de [standards-et-outillage.yaml](standards-et-outillage.yaml). Le mode dit comment elle est vérifiée, le résultat ce que la vérification rend : `passed` quand un test la tient et que la suite est verte, `untested` quand rien ne la tient.

**`passed` suppose la suite verte avec ses extras de développement**, que l'intégration continue installe. Un test ignoré faute d'extra — `cf-units`, la pile GRIB ou raster — ne tient rien.

## Promesses non tenues

| Id | Étape | Promesse | Sources | Pourquoi |
|---|---|---|---|---|
| PRO-012.ecmwf-ifs-opendata | acquisition | Un paramètre demandé qui ne produit aucun fichier fait échouer l'acquisition. | ecmwf-ifs-opendata | Levé dans le code (`EcmwfIfsError`, aucun fichier produit), mais aucun test ne retire un paramètre. |
| PRO-014.ecmwf-ifs-opendata | acquisition | Le lignage nomme le réseau effectivement servi. | ecmwf-ifs-opendata | La sélection recopie la demande : une `date` relative (-1) reste -1. Constaté le 07/12/2026. |
| PRO-015.stac | acquisition | Toute acquisition porte sa provenance et sa licence. | copernicus-sentinel2-l2a, copernicus-dem-glo30, nasa-hls-l30 | Le lignage porte la licence (stac.py), mais aucun test ne le vérifie. |
| PRO-021 | decoding | Les échéances que porte une tranche sont celles que son nom annonce. | meteofrance-pnt-opendata | HP3 et IP4 portent six échéances en 00H-06H, pas sept (arome-paquets-et-api-ciblee.md). Non contrôlé à l'exécution. |
| PRO-066 | plausibility | La mise à l'échelle d'un compte raster en grandeur physique est prouvée à l'exécution. | copernicus-sentinel2-l2a, nasa-hls-l30 | `geotiff` applique échelle et décalage ; aucune preuve à l'exécution pour l'instant. |

## catalogue

| Id | Promesse | Famille | Sources | Mode | Résultat | Tenue par |
|---|---|---|---|---|---|---|
| PRO-001 | Chaque origine d'une entrée de catalogue porte sa propre licence, et l'exporte. | ce qui sort est exploitable | all | automatic | `passed` | `test_l_export_porte_la_licence_de_chaque_origine`, `test_la_licence_peut_differer_d_une_origine_a_l_autre` |
| PRO-002 | Des origines sous licences différentes exportent `other`, jamais une licence choisie pour toutes. | on ne devine pas à la place du producteur | all | automatic | `passed` | `test_des_origines_sous_licences_differentes_donnent_other` |
| PRO-003 | Une emprise qui traverse l'antiméridien est servie, pas refusée. | ce qui sort est exploitable | imagery | automatic | `passed` | `test_l_antimeridien_est_une_emprise_et_non_une_erreur`, `test_une_zone_au_dela_de_l_antimeridien_trouve_le_jeu_du_pacifique`, `test_l_antimeridien_s_exporte_en_deux_polygones` |
| PRO-004 | Les origines se résolvent par priorité croissante, de façon déterministe à priorités égales. | on ne devine pas à la place du producteur | all | automatic | `passed` | `test_les_origines_sont_restituees_par_priorite_croissante`, `test_l_ordre_reste_deterministe_a_priorites_egales` |

## acquisition

| Id | Promesse | Famille | Sources | Mode | Résultat | Tenue par |
|---|---|---|---|---|---|---|
| PRO-010 | Rien n'apparaît sous son nom définitif avant la fin de l'écriture. | rien ne se perd en silence | all | automatic | `passed` | `test_la_cible_n_apparait_qu_une_fois_l_ecriture_finie`, `test_un_processus_tue_laisse_un_brouillon_que_le_lecteur_ne_voit_pas` |
| PRO-011.ecmwf-ifs-opendata | Un plafond de volume arrête le téléchargement et ne laisse aucun fichier partiel. | rien ne se perd en silence | ecmwf-ifs-opendata | automatic | `passed` | `test_le_plafond_de_volume_interrompt_et_supprime_l_artefact` |
| PRO-011.meteofrance-pnt-opendata | Un plafond de volume arrête le téléchargement et ne laisse aucun fichier partiel. | rien ne se perd en silence | meteofrance-pnt-opendata | automatic | `passed` | `test_le_plafond_de_volume_interrompt_et_nettoie`, `test_le_plafond_porte_sur_le_cumul_et_non_sur_chaque_fichier` |
| PRO-011.stac | Un plafond de volume arrête le téléchargement et ne laisse aucun fichier partiel. | rien ne se perd en silence | copernicus-sentinel2-l2a, copernicus-dem-glo30, nasa-hls-l30 | automatic | `passed` | `test_le_plafond_de_volume_arrete_et_ne_laisse_rien` |
| PRO-012.meteofrance-pnt-opendata.package | Un paquet demandé et absent de tous les réseaux fait échouer l'acquisition. | rien ne se perd en silence | meteofrance-pnt-opendata | automatic | `passed` | `test_une_selection_introuvable_echoue_clairement` |
| PRO-012.meteofrance-pnt-opendata.time-range | Une tranche d'échéances demandée et absente de tous les réseaux fait échouer l'acquisition. | rien ne se perd en silence | meteofrance-pnt-opendata | automatic | `passed` | `test_une_echeance_absente_de_tout_reseau_echoue_clairement`, `test_chaque_paquet_doit_porter_chaque_echeance` |
| PRO-012.stac.band | Une bande ou une origine inconnue est refusée avant toute requête. | rien ne se perd en silence | copernicus-sentinel2-l2a, copernicus-dem-glo30, nasa-hls-l30 | automatic | `passed` | `test_une_bande_ou_une_origine_inconnue_est_refusee_a_la_construction` |
| PRO-012.ecmwf-ifs-opendata | Un paramètre demandé qui ne produit aucun fichier fait échouer l'acquisition. | rien ne se perd en silence | ecmwf-ifs-opendata | — | `untested` | — |
| PRO-013 | Le garde-fou de chemin et le magasin sur disque refusent un nom qui sortirait de leur racine. | rien ne se perd en silence | all | automatic | `passed` | `test_un_nom_local_qui_remonte_l_arborescence_est_refuse`, `test_un_parametre_qui_remonte_l_arborescence_est_refuse`, `test_une_cle_qui_sortirait_du_magasin_est_refusee` |
| PRO-014.meteofrance-pnt-opendata | Le lignage nomme le réseau effectivement servi. | ce qui sort est exploitable | meteofrance-pnt-opendata | automatic | `passed` | `test_un_reseau_incomplet_fait_reculer_vers_le_precedent` |
| PRO-014.ecmwf-ifs-opendata | Le lignage nomme le réseau effectivement servi. | ce qui sort est exploitable | ecmwf-ifs-opendata | — | `untested` | — |
| PRO-015.stac | Toute acquisition porte sa provenance et sa licence. | ce qui sort est exploitable | copernicus-sentinel2-l2a, copernicus-dem-glo30, nasa-hls-l30 | — | `untested` | — |
| PRO-015.noaa-goes19-abi-l2 | Le granule normalisé garde sa grandeur et la mention de son origine. | ce qui sort est exploitable | noaa-goes19-abi-l2 | automatic | `passed` | `test_le_granule_normalise_garde_la_grandeur_et_la_mention_d_origine` |
| PRO-015 | Toute acquisition porte sa provenance et sa licence. | ce qui sort est exploitable | ecmwf-ifs-opendata, meteofrance-pnt-opendata | automatic | `passed` | `test_le_resultat_porte_la_provenance_et_la_licence`, `test_le_compte_rendu_porte_provenance_licence_et_selection` |
| PRO-016 | Un actif n'est lu que chez un hôte admis, en https ; une redirection hors https ou vers une adresse privée est refusée. | rien ne se perd en silence | copernicus-sentinel2-l2a, copernicus-dem-glo30, nasa-hls-l30 | automatic | `passed` | `test_une_adresse_https_chez_un_hote_admis_passe`, `test_une_adresse_hors_regle_est_refusee`, `test_un_actif_chez_un_hote_non_admis_n_est_jamais_lu`, `test_une_redirection_hors_https_ou_vers_une_adresse_privee_est_refusee` |
| PRO-017 | Un jeton n'est envoyé qu'à l'origine qui l'exige, et ne suit ni un changement d'hôte, de port ou de schéma. | rien ne se perd en silence | nasa-hls-l30 | automatic | `passed` | `test_le_jeton_n_est_envoye_qu_a_l_origine_qui_l_exige`, `test_le_jeton_ne_franchit_pas_un_changement_d_hote`, `test_le_jeton_ne_suit_pas_un_changement_de_port`, `test_le_jeton_est_retire_sur_un_passage_en_http_d_un_meme_hote`, `test_gdal_lit_l_adresse_finale_sans_jamais_recevoir_le_jeton` |
| PRO-018 | Une adresse signée ne figure dans aucun message d'erreur. | rien ne se perd en silence | copernicus-sentinel2-l2a, copernicus-dem-glo30, nasa-hls-l30 | automatic | `passed` | `test_l_erreur_finale_ne_porte_pas_d_url_signee`, `test_un_refus_http_ne_garde_pas_l_url_signee_en_contexte`, `test_le_message_de_refus_ne_porte_pas_la_chaine_de_requete` |
| PRO-019 | Une page HTML servie avec un statut 200 n'est pas prise pour une donnée. | rien ne se perd en silence | copernicus-sentinel2-l2a, copernicus-dem-glo30, nasa-hls-l30, noaa-goes19-abi-l2 | automatic | `passed` | `test_une_page_de_connexion_en_200_n_est_pas_un_tiff`, `test_une_page_html_n_est_pas_un_netcdf` |
| PRO-024 | Une origine en panne passe la main à la suivante ; une erreur de notre fait n'entraîne aucun repli, et un fichier partiel ne survit pas à une bascule. | ce qui sort est exploitable | ecmwf-ifs-opendata, copernicus-sentinel2-l2a, noaa-goes19-abi-l2 | automatic | `passed` | `test_une_origine_inaccessible_entraine_un_repli`, `test_une_erreur_de_notre_fait_n_entraine_aucun_repli`, `test_un_fichier_partiel_ne_survit_pas_a_une_bascule`, `test_une_origine_en_echec_passe_la_main_a_la_suivante`, `test_un_hebergeur_en_panne_passe_la_main` |

## decoding

| Id | Promesse | Famille | Sources | Mode | Résultat | Tenue par |
|---|---|---|---|---|---|---|
| PRO-020 | Un champ perdu au décodage est nommé, jamais écarté en silence. | rien ne se perd en silence | ecmwf-ifs-opendata, meteofrance-pnt-opendata | automatic | `passed` | `test_la_perte_est_nommee_par_le_code_disparu`, `test_un_granule_ampute_est_rapporte_et_non_refuse` |
| PRO-021 | Les échéances que porte une tranche sont celles que son nom annonce. | rien ne se perd en silence | meteofrance-pnt-opendata | — | `untested` | — |
| PRO-022 | Un écrêtage par l'hôte est détecté et rend le granule partiel. | rien ne se perd en silence | copernicus-sentinel2-l2a, nasa-hls-l30 | automatic | `passed` | `test_l_ecretage_se_signale_au_dela_du_seuil`, `test_l_eau_ecretee_se_voit_dans_la_sortie` |

## normalisation

| Id | Promesse | Famille | Sources | Mode | Résultat | Tenue par |
|---|---|---|---|---|---|---|
| PRO-035 | La forme d'origine reste lisible à côté : l'unité GRIB dans `GRIB_units`, un nom standard retiré dans un attribut voisin. | on ne devine pas à la place du producteur | ecmwf-ifs-opendata, meteofrance-pnt-opendata, noaa-goes19-abi-l2 | automatic | `passed` | `test_la_conversion_preserve_l_unite_d_origine_dans_les_cles_grib`, `test_un_nom_standard_hors_tableau_cf_est_retire_et_garde_a_cote` |
| PRO-036 | Le référentiel s'écrit en WKT, que GDAL relit, sans prêter d'autorité à une sphère. | ce qui sort est exploitable | ecmwf-ifs-opendata, meteofrance-pnt-opendata | automatic | `passed` | `test_le_wkt_voyage_avec_le_fichier_et_gdal_le_relit`, `test_le_wkt_decrit_la_sphere_sans_lui_preter_d_autorite` |
| PRO-030 | Toute unité GRIB émise est acceptée par UDUNITS lui-même. | ce qui sort est exploitable | ecmwf-ifs-opendata, meteofrance-pnt-opendata | automatic | `passed` | `test_udunits_valide_lui_meme_chaque_unite_emise`, `test_aucune_unite_emise_n_utilise_la_syntaxe_eccodes` |
| PRO-031 | En mode strict, une unité inconnue interrompt l'écriture au lieu d'être devinée. | on ne devine pas à la place du producteur | all | automatic | `passed` | `test_en_strict_une_unite_inconnue_interrompt` |
| PRO-032 | La licence du lignage voyage dans le fichier produit. | ce qui sort est exploitable | all | automatic | `passed` | `test_la_licence_du_lignage_voyage_avec_le_fichier` |
| PRO-033 | Une grandeur sans nom standard est exposée quand même, sans nom inventé. | on ne devine pas à la place du producteur | all | automatic | `passed` | `test_une_grandeur_sans_nom_standard_reste_exposee`, `test_un_compte_non_declare_sort_sans_nom_standard` |
| PRO-034 | Tout nom CF commité est dimensionnellement cohérent avec son unité. | ce qui sort est exploitable | all | automatic | `passed` | `test_chaque_couple_nom_unite_est_dimensionnellement_coherent` |

## contract

| Id | Promesse | Famille | Sources | Mode | Résultat | Tenue par |
|---|---|---|---|---|---|---|
| PRO-040 | Le contrat de sortie est déterministe : deux exécutions identiques donnent la même empreinte. | ce qui sort est exploitable | all | automatic | `passed` | `test_le_contrat_est_deterministe`, `test_deux_executions_du_meme_granule_rendent_la_meme_reference` |

## report

| Id | Promesse | Famille | Sources | Mode | Résultat | Tenue par |
|---|---|---|---|---|---|---|
| PRO-053 | Un échec porte sa catégorie, et non une phrase seule. | ce qui sort est exploitable | all | automatic | `passed` | `test_un_echec_porte_sa_categorie_et_non_une_phrase_seule` |
| PRO-050 | Le verdict d'une exécution est celui de son pire granule. | rien ne se perd en silence | all | automatic | `passed` | `test_le_verdict_d_une_execution_est_le_pire_de_ses_granules`, `test_un_seul_granule_ampute_ampute_l_execution` |
| PRO-051 | Sans granule à juger, le verdict est `not_assessed`, jamais un succès. | rien ne se perd en silence | all | automatic | `passed` | `test_sans_granule_le_verdict_est_non_evalue` |
| PRO-052 | Un secret porté par une exception n'atteint pas le document déposé au journal. | rien ne se perd en silence | all | automatic | `passed` | `test_le_document_ecrit_au_journal_est_celui_qui_a_ete_caviarde`, `test_un_echec_d_acquisition_ne_porte_pas_le_secret_dans_le_document`, `test_un_echec_de_granule_non_plus` |

## plausibility

| Id | Promesse | Famille | Sources | Mode | Résultat | Tenue par |
|---|---|---|---|---|---|---|
| PRO-067 | Deux sources ne se comparent qu'à leurs nœuds communs, sans regrillage, et leur désaccord n'est jamais un `FAIL`. | on ne devine pas à la place du producteur | ecmwf-ifs-opendata, meteofrance-pnt-opendata | automatic | `passed` | `test_deux_sources_se_comparent_aux_noeuds_communs_quel_que_soit_le_meridien`, `test_sans_noeud_commun_rien_n_est_compare_ni_regrille`, `test_au_dela_de_la_part_toleree_la_confrontation_est_suspecte_jamais_fausse`, `test_deux_instants_differents_ne_se_comparent_jamais`, `test_deux_hauteurs_differentes_ne_se_comparent_jamais`, `test_un_instantane_ne_se_confronte_pas_a_un_maximum` |
| PRO-068 | Une relation s'évalue aussi entre deux sorties d'une même exécution, à grille strictement commune. | rien ne se perd en silence | ecmwf-ifs-opendata, meteofrance-pnt-opendata | automatic | `passed` | `test_une_relation_s_evalue_entre_deux_sorties_de_meme_grille`, `test_une_paire_deja_reunie_dans_un_fichier_n_est_pas_comptee_deux_fois`, `test_une_relation_entre_deux_granules_s_evalue_au_niveau_de_l_execution`, `test_seul_l_instantane_se_rapproche_du_point_de_rosee`, `test_deux_tranches_donnent_deux_paires_jugees_chacune` |
| PRO-069 | Une tolérance déclarée absorbe le codage du producteur sans déplacer la borne physique. | on ne devine pas à la place du producteur | all | automatic | `passed` | `test_une_tolerance_absorbe_le_decalage_d_empaquetage_sans_deplacer_la_borne` |
| PRO-060 | Une valeur hors de son domaine physique est marquée `FAIL`. | rien ne se perd en silence | all | automatic | `passed` | `test_une_temperature_negative_en_kelvins_est_fausse`, `test_une_valeur_infinie_est_fausse_et_non_manquante` |
| PRO-061 | Une borne de domaine empirique ne marque jamais `FAIL` : un record battu est suspect. | on ne devine pas à la place du producteur | all | automatic | `passed` | `test_un_seuil_empirique_ne_peut_que_rendre_suspect`, `test_un_record_battu_est_suspect_et_non_faux`, `test_le_record_sous_abri_ne_vaut_que_sous_dix_metres` |
| PRO-062 | Ne pas avoir pu juger n'est jamais un succès. | on ne devine pas à la place du producteur | all | automatic | `passed` | `test_ne_pas_avoir_pu_juger_l_emporte_sur_un_bon_drapeau`, `test_sans_aucune_mesure_le_drapeau_est_inconnu`, `test_n_avoir_rien_etabli_n_est_pas_un_succes`, `test_une_grandeur_sans_seuil_rend_l_execution_inconnue_et_non_bonne` |
| PRO-063 | Un contrôle signale, et ne fait jamais échouer un granule. | ce qui sort est exploitable | all | automatic | `passed` | `test_une_valeur_implausible_signale_sans_faire_echouer`, `test_un_controle_qui_leve_ne_fait_pas_echouer_le_granule` |
| PRO-064 | Une unité réécrite désigne la même grandeur, au facteur un. | rien ne se perd en silence | ecmwf-ifs-opendata, meteofrance-pnt-opendata | automatic | `passed` | `test_une_unite_reecrite_doit_etre_la_meme_grandeur_au_facteur_un` |
| PRO-065 | Le fichier écrit, relu, porte exactement les valeurs et les coordonnées attendues. | rien ne se perd en silence | all | automatic | `passed` | `test_un_fichier_relu_identique_passe`, `test_un_fichier_altere_echoue_et_compte_les_ecarts`, `test_un_entier_avec_valeur_de_remplissage_se_relit_identique`, `test_un_fichier_dont_la_grille_est_decalee_echoue` |
| PRO-066 | La mise à l'échelle d'un compte raster en grandeur physique est prouvée à l'exécution. | rien ne se perd en silence | copernicus-sentinel2-l2a, nasa-hls-l30 | — | `untested` | — |

## storage

| Id | Promesse | Famille | Sources | Mode | Résultat | Tenue par |
|---|---|---|---|---|---|---|
| PRO-070 | Un enregistrement s'écrit entier ou pas du tout, et deux exécutions ne s'écrasent pas. | rien ne se perd en silence | all | automatic | `passed` | `test_un_processus_tue_laisse_un_brouillon_que_le_lecteur_ne_voit_pas`, `test_un_brouillon_recopie_depuis_un_disque_n_est_pas_rendu`, `test_deux_executions_de_meme_identifiant_ne_s_ecrasent_pas` |

## exposure

| Id | Promesse | Famille | Sources | Mode | Résultat | Tenue par |
|---|---|---|---|---|---|---|
| PRO-080 | Un paramètre que le serveur ignorerait est refusé, en le nommant. | rien ne se perd en silence | api | automatic | `passed` | `test_ce_qui_ne_se_reecrit_pas_est_refuse_en_le_nommant`, `test_un_format_que_coverages_ne_sert_pas_est_refuse` |

## registry

| Id | Promesse | Famille | Sources | Mode | Résultat | Tenue par |
|---|---|---|---|---|---|---|
| PRO-090 | Tout vocabulaire qui se dit EARL ne prend que des valeurs EARL, mode et résultat séparés. | on ne devine pas à la place du producteur | all | automatic | `passed` | `test_les_vocabulaires_dits_earl_ne_prennent_que_des_valeurs_earl`, `test_le_schema_rattache_mode_et_resultat_au_bon_vocabulaire_earl` |

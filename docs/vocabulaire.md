# Vocabulaire X10 — pierre de Rosette

Correspondance entre le vocabulaire de X10 et celui des référentiels du domaine.
Son objet est de rendre une traduction **mécanique** plutôt qu'interprétative, dans les deux sens.

Il joue pour X10 le rôle que [GeoDCAT-AP](https://semiceu.github.io/GeoDCAT-AP/) joue entre INSPIRE et DCAT : un pont documenté, pas un troisième vocabulaire.

**Vérifié le 02/10/2026** contre les sources liées, **complété le 19/10/2026**. Les référentiels évoluent ; redater ce document à chaque reprise.

**Révision du 07/12/2026.** Les sections ajoutées depuis portent chacune leur date ; la plus récente est du 07/12/2026.

**Révision du 14/12/2026.** La plus récente est désormais [Hydro-océano](#hydro-océano--verticale-station-série-qualité-statut), du 14/12/2026, avec ses référentiels et une révision de la section « Conformité ». Le même jour, sous « Classes » : [Format d'une distribution](#format-dune-distribution--modèle-encodage-conteneur-emballage).

**Révision du 15/12/2026.** La plus récente est désormais [Géo-carto](#géo-carto--unité-administrative-identifiant-édition-nomenclature-droits), du 15/12/2026, avec ses référentiels.

**Révision du 16/12/2026.** La plus récente est désormais [Architecture](#architecture--architecture-fonctionnelle-cas-dusage-chaîne-fonctionnelle-forme-filière), du 16/12/2026, avec ses référentiels.

Ce document couvre le vocabulaire de **catalogue** — ce que nous exposons d'un jeu de données. Celui de la **chaîne de normalisation** — les standards, leurs artefacts, les outils qui les interprètent et nos correspondances — est traité à part, dans [standards-et-outillage.md](standards-et-outillage.md), avec son modèle en [standards-et-outillage.yaml](standards-et-outillage.yaml).

*Révision du 16/12/2026 : il couvre aussi le vocabulaire d'**architecture** de X10 — ce que le système fait et comment il le réalise —, dans sa section [Architecture](#architecture--architecture-fonctionnelle-cas-dusage-chaîne-fonctionnelle-forme-filière).*

## Référentiels

| Sigle | Référentiel | Source |
|---|---|---|
| DCAT | W3C Data Catalog Vocabulary 3 | <https://www.w3.org/TR/vocab-dcat-3/> |
| PROV | W3C Provenance Ontology | <https://www.w3.org/TR/prov-o/> |
| INSPIRE | Directive européenne, métadonnées dérivées d'ISO 19115 | <https://inspire.ec.europa.eu/> |
| WCMP2 | WMO Core Metadata Profile 2, extension d'OGC API – Records. Appendice F du *Manual on the WMO Information System* (WMO-No. 1060), volume II | <https://github.com/wmo-im/wcmp2> |
| STAC | SpatioTemporal Asset Catalog | <https://github.com/radiantearth/stac-spec> |
| ECS | Elastic Common Schema, pour la journalisation | <https://www.elastic.co/guide/en/ecs/current/> |
| SKOS | W3C Simple Knowledge Organization System, pour les schémas de concepts | <https://www.w3.org/TR/skos-reference/> |
| ADMS | W3C Asset Description Metadata Schema, profil DCAT des référentiels sémantiques | <https://www.w3.org/TR/vocab-adms/> |
| SSSOM | Simple Standard for Sharing Ontological Mappings, pour les correspondances curées et leur provenance | <https://mapping-commons.github.io/sssom/> |
| EARL | W3C Evaluation And Report Language, pour les critères de conformité et leurs verdicts | <https://www.w3.org/TR/EARL10-Schema/> |
| DQV | W3C Data Quality Vocabulary, pour les mesures de qualité d'une donnée | <https://www.w3.org/TR/vocab-dqv/> |
| ISO 19157 | Qualité des données géographiques : éléments et mesures. Lien vers 19157-1:2023 ; noms de classes lus dans le schéma XML 19157-2 | <https://www.iso.org/standard/78900.html> |
| QARTOD | IOOS, contrôle qualité des données océanographiques en temps réel : drapeaux et tests | <https://ioos.noaa.gov/project/qartod/> |

Les quatre derniers sont **employés par le modèle de la chaîne de normalisation**, pas par celui du catalogue. Ils ont été retenus le 19/10/2026 ; le raisonnement, y compris les raisons d'**écarter SKOS** pour la couche correspondance, est dans [standards-et-outillage.md](standards-et-outillage.md).

**Révision du 07/12/2026.** « Les quatre derniers » ne désigne plus les mêmes lignes. SKOS, ADMS, SSSOM et EARL ont été retenus le 19/10/2026 pour le modèle de la chaîne ; DQV, ISO 19157 et QARTOD le 04/12/2026, pour la plausibilité — section [Plausibilité et preuves de la chaîne](#plausibilité-et-preuves-de-la-chaîne).

**Ajoutés le 14/12/2026**, pour la section [Hydro-océano](#hydro-océano--verticale-station-série-qualité-statut). Une table à part, pour que « les quatre derniers » ci-dessus garde son sens. Chaque texte est cité dans l'édition lue ; « p. » est la page imprimée ou, à défaut, le numéro de la table des matières ; « PDF » est le rang de la page dans le fichier.

| Sigle | Référentiel, édition | Source |
|---|---|---|
| CF 1.13 | NetCDF Climate and Forecast (CF) Metadata Conventions, version 1.13 (17/12/2025) | <https://cfconventions.org/conventions.html> |
| CF-SN v96 | CF Standard Name Table, version 96 (09/12/2026) | <https://cfconventions.org/standard-names.html> |
| ACDD 1.3 | Attribute Convention for Data Discovery 1-3, ESIP | <https://wiki.esipfed.org/Attribute_Convention_for_Data_Discovery_1-3> |
| MG54-3 | COI, Manuals and Guides 54 vol. 3, *Recommendation for a Quality Flag Scheme for the Exchange of Oceanographic and Marine Meteorological Data*, version 1 (mars 2013) | <https://oceanexpert.org/document/10402> |
| Argo 3.44.0 | Argo User's Manual, version 3.44.0 (10/07/2025) | <https://doi.org/10.13155/29825> |
| OceanSITES 1.4 | OceanSITES Data Format Reference Manual, version 1.4 (16/07/2020) | <https://www.ocean-ops.org/oceansites/docs/oceansites_data_format_reference_manual.pdf> |
| NGDAC v4 | IOOS National Glider DAC, NetCDF File Format Version 4 | <https://ioos.github.io/glider-dac/ngdac-netcdf-file-format-version-4.html> |
| ISO 19111 | Referencing by coordinates ; en vigueur : 19111:2019. **Non lu** (payant) : cité selon TG EL, qui cite 19111:2007 | <https://www.iso.org/standard/74039.html> |
| ISO 19115-1 | Metadata — Fundamentals ; en vigueur : 19115-1:2014. **Non lu** : cité selon TG HY et TG MD, fondé sur 19115:2003 | <https://www.iso.org/standard/53798.html> |
| ISO 19156 | Observations, measurements and samples ; en vigueur : 19156:2023. **Non lu** : cité selon TG OF et D2.9, qui citent 19156:2011 | <https://www.iso.org/standard/82463.html> |
| TG EL | INSPIRE D2.8.II.1, Data Specification on Elevation – Technical Guidelines, v3.3.0 (release 2024.1, 31/01/2024) | <https://inspire-mif.github.io/technical-guidelines/data/el/dataspecification_el.pdf> |
| TG HY | INSPIRE D2.8.I.8, Data Specification on Hydrography – Technical Guidelines, v3.4.0 (release 2024.1) | <https://inspire-mif.github.io/technical-guidelines/data/hy/dataspecification_hy.pdf> |
| TG OF | INSPIRE D2.8.III.15, Data Specification on Oceanographic geographical features – Technical Guidelines, v3.0.0 (release 2024.2) | <https://inspire-mif.github.io/technical-guidelines/data/of/dataspecification_of.pdf> |
| TG EF | INSPIRE D2.8.II/III.7, Data Specification on Environmental Monitoring Facilities – Technical Guidelines, v3.2.0 (release 2024.1) | <https://inspire-mif.github.io/technical-guidelines/data/ef/dataspecification_ef.pdf> |
| D2.9 | INSPIRE, Guidelines for the use of Observations & Measurements and Sensor Web Enablement-related standards, version 3.0 (16/12/2016) | <https://knowledge-base.inspire.ec.europa.eu/publications/guidelines-use-observations-measurements-and-sensor-web-enablement-related-standards-inspire_en> |
| TG MD | INSPIRE, Technical Guidance for dataset and service metadata based on ISO/TS 19139:2007, version 2.2.1 (release 2025.1) | <https://inspire-mif.github.io/technical-guidelines/metadata/metadata-iso19139/metadata-iso19139.pdf> |
| S-100 | OHI, S-100 Universal Hydrographic Data Model, édition 5.2.1 (décembre 2025) | <https://iho.int/uploads/user/pubs/standards/s-100/S-100%20Ed%205.2.1_FINAL.pdf> |
| S-102 | OHI, S-102 Bathymetric Surface Product Specification, édition 3.0.0 | <https://registry.iho.int/productspec/view.do?idx=215&statusS=5&domainS=ALL&category=product_ID> |
| S-104 | OHI, S-104 Water Level Information for Surface Navigation, édition 2.0.0 | <https://registry.iho.int/productspec/view.do?idx=209&statusS=5&domainS=ALL&category=product_ID> |
| S-111 | OHI, S-111 Surface Currents Product Specification, édition 2.0.0 | <https://registry.iho.int/productspec/view.do?idx=210&statusS=5&domainS=ALL&category=product_ID> |
| WML2-P1 | OGC WaterML 2.0 Part 1 – Timeseries, OGC 10-126r4, version 2.0.1 | <https://www.opengis.net/doc/IS/waterml/2.0.1> |
| HYF | OGC WaterML 2: Part 3 – Surface Hydrology Features (HY_Features), OGC 14-111r6, version 1.0 | <https://docs.ogc.org/is/14-111r6/14-111r6.pdf> |
| OAF1 | OGC API – Features – Part 1: Core, OGC 17-069r4, version 1.0.1 | <https://docs.ogc.org/is/17-069r4/17-069r4.html> |
| EDR 1.1, EDR 1.2 | OGC API – Environmental Data Retrieval, OGC 19-086r6 (1.1) et 19-086r9 (1.2) | <https://docs.ogc.org/is/19-086r6/19-086r6.pdf>, <https://docs.ogc.org/is/19-086r9/19-086r9.pdf> |
| HYD 2.4 | SANDRE, Dictionnaire de données — Référentiel hydrométrique, version 2.4 | <https://www.sandre.eaufrance.fr/ftp/documents/fr/ddd/hyd/2.4/> |
| ETH 2.2 | SANDRE, Dictionnaire de données — Référentiel hydrographique, version 2.2 | <https://www.sandre.eaufrance.fr/ftp/documents/fr/ddd/eth/2.2/> |
| Hub'Eau | API Hydrométrie v2 (OpenAPI 2.0.1) : un service, pas un standard ; champs **tels que servis**, relevés le 11/12/2026 | <https://hubeau.eaufrance.fr/api/v2/hydrometrie/api-docs> |
| STAC-DC | STAC extension `datacube`, v2.3.0 | <https://github.com/stac-extensions/datacube> |
| STAC-FC | STAC extension `forecast`, v0.2.0 | <https://github.com/stac-extensions/forecast> |

**Ajoutés le 15/12/2026**, pour la section [Géo-carto](#géo-carto--unité-administrative-identifiant-édition-nomenclature-droits). Même convention : chaque texte est cité dans l'édition lue ; « p. » est le rang de la page dans le PDF.

| Sigle | Référentiel, édition | Source |
|---|---|---|
| TG AU | INSPIRE D2.8.I.4, Data Specification on Administrative Units – Technical Guidelines, v3.2.0 (31/01/2024) | <https://inspire-mif.github.io/technical-guidelines/data/au/dataspecification_au.pdf> |
| TG LC | INSPIRE D2.8.II.2, Data Specification on Land Cover – Technical Guidelines, v3.1.0 (31/01/2024) | <https://inspire-mif.github.io/technical-guidelines/data/lc/dataspecification_lc.pdf> |
| GP OAPIF | INSPIRE Good Practice, *Setting up an INSPIRE Download service based on the OGC API – Features standard* | <https://github.com/INSPIRE-MIF/gp-ogc-api-features> |
| DCAT-AP 3 | DCAT Application Profile for data portals in Europe, 3.0.0 | <https://semiceu.github.io/DCAT-AP/releases/3.0.0/> |
| GeoDCAT-AP 3 | GeoDCAT-AP, 3.0.0 | <https://semiceu.github.io/GeoDCAT-AP/releases/3.0.0/> |
| OAF2 | OGC API – Features – Part 2: Coordinate Reference Systems by Reference, OGC 18-058r1, version 1.0.1 | <https://docs.ogc.org/is/18-058r1/18-058r1.html> |
| WFS 2.0.2 | OGC Web Feature Service 2.0 Interface Standard, OGC 09-025r2, version 2.0.2 | <https://docs.ogc.org/is/09-025r2/09-025r2.html> |
| GPKG 1.4 | OGC GeoPackage Encoding Standard, version 1.4 | <https://www.geopackage.org/spec140/index.html> |
| RFC 7946 | IETF, *The GeoJSON Format* (août 2016) | <https://www.rfc-editor.org/rfc/rfc7946> |
| GeoParquet 1.1 | GeoParquet, version 1.1.0 (19/06/2024) | <https://github.com/opengeospatial/geoparquet/blob/v1.1.0/format-specs/geoparquet.md> |
| GeoParquet 2.0 | GeoParquet, version 2.0.0 (05/11/2026) ; texte lu : branche `main` au 14/12/2026, qui se déclare 2.0.0 | <https://github.com/opengeospatial/geoparquet/blob/main/format-specs/geoparquet.md> |
| FGB | FlatGeobuf, schéma `header.fbs`, branche `master` au 14/12/2026 | <https://github.com/flatgeobuf/flatgeobuf/blob/master/src/fbs/header.fbs> |
| MVT 2.1 | Mapbox Vector Tile Specification, version 2.1 | <https://github.com/mapbox/vector-tile-spec/tree/master/2.1> |
| TileJSON 3 | TileJSON, version 3.0.0 | <https://github.com/mapbox/tilejson-spec/tree/master/3.0.0> |
| STAC-CL | STAC extension `classification`, branche `main` au 14/12/2026 | <https://github.com/stac-extensions/classification> |
| STAC-PJ | STAC extension `projection`, branche `main` au 14/12/2026 | <https://github.com/stac-extensions/projection> |
| ODbL 1.0 | Open Data Commons Open Database License, version 1.0 | <https://opendatacommons.org/licenses/odbl/1-0/> |
| OSMF-CG | OpenStreetMap Foundation, *Licence/Community Guidelines* : *Collective Database* (entérinée le 17/06/2016), *Horizontal Map Layers*, *Substantial*, *Produced Work* (entérinées le 06/06/2014), *Geocoding* | <https://osmfoundation.org/wiki/Licence/Community_Guidelines> |
| OSMF-AG | OpenStreetMap Foundation, *Licence/Attribution Guidelines* (adoptées le 25/06/2021) | <https://osmfoundation.org/wiki/Licence/Attribution_Guidelines> |
| LO 2.0 | Licence Ouverte / Open Licence, version 2.0 (Etalab) | <https://www.etalab.gouv.fr/wp-content/uploads/2017/04/ETALAB-Licence-Ouverte-v2.0.pdf> |
| CDLA-P 2.0 | Community Data License Agreement – Permissive, version 2.0 | <https://cdla.dev/permissive-2-0/> |
| IGN | Géoplateforme, WFS 2.0 et téléchargement : un service, pas un standard ; champs **tels que servis**, relevés les 14 et 15/12/2026 | <https://data.geopf.fr/wfs/ows?SERVICE=WFS&REQUEST=GetCapabilities> |

## Classes

| X10 | DCAT | INSPIRE / ISO 19115 | WCMP2 | STAC | PROV |
|---|---|---|---|---|---|
| `Dataset` | `dcat:Dataset` | ressource de type *dataset* | `dataset` | `Collection` | `prov:Entity` |
| `granule` | `dcat:Dataset` membre d'une `dcat:DatasetSeries` ; ses canaux en sont les `dcat:Distribution` | *dataset* d'une *series* | *data granule*, relation `item` | `Item` | `prov:Entity` |
| `Distribution` | `dcat:Distribution` | *Resource locator* | entrée de `properties.links` — voir la révision sous le tableau | — | — |
| `Agent` | `dcterms:Agent` | `CI_ResponsibleParty` | entrée de `properties.contacts` | entrée de `providers` | `prov:Agent` |
| `Retrieval` | — (renvoie à PROV) | `LI_Lineage` | — | — | `prov:Activity` + `Entity` |
| `Registry` | `dcat:Catalog` | — | catalogue WCMP | `Catalog` | — |
| `CatalogEntry` | `dcat:CatalogRecord` | — | enregistrement WCMP, partiel | — | — |
| `Variable` | `dcat:Dataset` / propriétés CF | élément de *Content information* | — | — | — |
| `SourceTerms` | — | — | — | — | — |
| `SpatialExtent` | `dcterms:spatial` | *Geographic bounding box* + *Reference system* | `geometry` | `bbox` + `proj:code` | — |
| `Acquisition` | — | `MI_AcquisitionInformation` (ISO 19115-2) | — | `constellation`, `platform`, `instruments`, `processing:level` | — |

**Révision du 07/12/2026 : WCMP2 et `Distribution`.** Le lien d'une distribution est une entrée de `links` **à la racine** du record, et non de `properties.links` : c'est la forme de WCMP2, et celle qu'émet `to_records()`.

**Révision du 07/12/2026 : la correspondance `granule` ↔ `dcat:Distribution` est contestée.** En DCAT 3, un granule serait plutôt un `dcat:Dataset` membre d'une `dcat:DatasetSeries`, la `dcat:Distribution` restant une forme d'accès. La ligne est maintenue en l'état.

**Révision du 07/12/2026, seconde : la contestation est levée, la ligne corrigée.** Un granule est un `dcat:Dataset` membre d'une `dcat:DatasetSeries` — DCAT 3 §6.7, « time series composed of periodically released subsets ». Le fichier NetCDF, son COG et sa collection OGC API sont trois `dcat:Distribution` de ce granule. C'est ce qui fonde « mêmes droits dans chaque canal » : DCAT 3 §6.8.5 attend les droits au niveau de la distribution, et déconseille qu'ils divergent. La ligne disait `dcat:Distribution` d'un `dcat:Dataset`.

> Les rôles d'acteur ci-dessous **ne sont pas encore rapprochés de WCMP2**.
> Son `properties.contacts` porte bien des rôles, hérités d'OGC API – Records,
> mais les treize cellules demandent une vérification qui n'a pas été faite.
> Mieux vaut une colonne absente qu'une colonne devinée.
>
> **Révision du 07/12/2026.** `to_records()` émet pourtant ces rôles, tels
> quels, dans `properties.contacts` : le code contredit cette note. L'écart
> est à résoudre — vérifier les cellules ou cesser de les émettre.

### Pourquoi « granule », et pas « paquet »

L'unité **téléchargeable** d'une collection n'avait pas de nom chez nous. Le
mot du producteur, « paquet », entre en collision deux fois : avec le paquet
**Python** — `AGENTS.md` employait les deux sens à quelques lignes d'écart,
jusqu'à ce que ce relevé le mette au jour — et avec **GeoPackage**, norme OGC
et format `.gpkg` que X10 produira dès qu'il fera de la géographie.

**Le terme vient de l'OMM, pas d'un emprunt à la pratique satellitaire.**
WCMP2 l'emploie dans sa clause 7, qui est normative :

> *A **dataset** is the primary granularity of a WCMP record describing a
> collection of data granules.*

et sa table des relations de lien pose `item` pour « a link providing a single
data granule », `items` pour « numerous data granules » — soit exactement la
relation d'OGC API – Records, dont WCMP2 est une extension, et de STAC.

Trois sources sont à distinguer, ce que la rédaction initiale confondait :

| Source | Nature | Où `granule` y figure |
|---|---|---|
| **WCMP2 / WIS 2.0** | standard de l'OMM | clause **normative** |
| WIS2 Notification Message | standard de l'OMM | clause **informative** et exemples |
| NASA EOSDIS, CMR | pratique d'implémentation | usage répandu, sans portée normative |

Le mot n'a par ailleurs **aucun sens logiciel**, ce qui le met hors d'atteinte
des deux collisions, et il vaut pour le satellite comme pour l'océan et
l'atmosphère.

Il ne remplace pas `Distribution`, qui dit **où aller chercher** ; un granule
est ce qu'on rapporte. Et « paquet » reste employé pour désigner un produit
**nommé** du producteur — le paquet SP1, le paquet HP1 —, où le mot est le
sien et ne prête pas à confusion.

### Format d'une distribution — modèle, encodage, conteneur, emballage

*Ajouté le 14/12/2026.* « Format » recouvre quatre notions, et GeoPackage
pousse à les confondre : son nom évoque un emballage, sa norme se range parmi
les encodages, et son fichier est un conteneur. DCAT 3 les sépare.

| Notion | Ce qu'elle fixe | Exemple vecteur | DCAT 3 |
|---|---|---|---|
| **modèle** | ce qu'est une donnée : entité, géométrie, attributs | *Simple Features*, commun à GeoPackage, GeoParquet et aux géométries simples CF | `dcterms:conformsTo`, §6.8.15 — « the model, schema, ontology, view or profile that this representation of a dataset conforms to », « a complementary concern to the media-type or format » |
| **encodage** | comment la géométrie s'écrit en octets | GeoPackageBinary (en-tête `GP` puis WKB) ; WKB ou GeoArrow pour GeoParquet | avec le conteneur, `dcat:mediaType` (type IANA) ou `dcterms:format`, §6.8.16-17 |
| **conteneur** | le fichier qui range tables, métadonnées et index | base SQLite ; fichier Parquet ; fichier HDF5 pour NetCDF-4 | idem |
| **emballage** | le regroupement de fichiers pour le transfert | ZIP, TAR, 7z, BagIt | `dcat:packageFormat`, §6.8.19 ; la compression : `dcat:compressFormat`, §6.8.18 |

**GeoPackage est un encodage dans un conteneur, pas un emballage.** OGC le
classe *Encoding Standard* ; son introduction le dit « a platform-independent
SQLite database file », et sa clause 2.1.3.1.1 (exigence 19) impose l'encodage
GeoPackageBinary des géométries. Un GPKG peut en revanche voyager **dans** un
emballage : une archive `.7z` qui contient un `.gpkg` relève de deux
propriétés DCAT distinctes, `dcat:packageFormat` pour l'archive et
`dcat:mediaType` pour ce qu'elle contient. GeoParquet suit le même partage :
une convention d'encodage — « Geometry columns MUST be encoded as WKB or
using the single-geometry type encodings based on the GeoArrow
specification » — dans le conteneur Parquet.

**Ce qui en découle.** Comparer GeoPackage, GeoParquet et les géométries
simples CF ne revient pas à comparer trois modèles : le modèle est le même.
On compare ce que chaque encodage et chaque conteneur gardent de ce modèle, et
où chacun range la licence.

**Écart, 14/12/2026.** `Distribution` ne porte que `media_type`, en face de
`dcat:mediaType`. Il n'a aucun champ pour `dcat:packageFormat` ni pour
`dcat:compressFormat` : une distribution servie en archive doit nommer soit
l'archive, soit son contenu, et perd l'autre.

Sources : W3C, *Data Catalog Vocabulary (DCAT) – Version 3*, §6.8.15 à
§6.8.19, <https://www.w3.org/TR/vocab-dcat-3/> ; OGC 12-128r19,
*GeoPackage Encoding Standard* 1.4.0, introduction et §2.1.3.1.1,
<https://docs.ogc.org/is/12-128r19/12-128r19.html> ; *GeoParquet* 1.1.0,
« Geometry columns », <https://geoparquet.org/releases/>. Que NetCDF-4 soit
un fichier HDF5 : [formats-de-sortie](formats-de-sortie.md), §1.

## Imagerie — emprise, acquisition, bande

Ajouté le 01/12/2026 avec la première source d'imagerie
([imagerie-et-acces-raster.md](imagerie-et-acces-raster.md)). Les termes
viennent de STAC, qui est le vocabulaire de fait de l'imagerie, rapprochés
d'ISO 19115-2 et de CF.

| X10 | STAC | ISO 19115 / 19115-2 | CF | Sens |
|---|---|---|---|---|
| `SpatialExtent.bbox` | `bbox` | `EX_GeographicBoundingBox` | `geospatial_lat_min`… (ACDD) | emprise WGS84 : ouest, sud, est, nord |
| `SpatialExtent.crs` | `proj:code` | `MD_ReferenceSystem` | variable `grid_mapping` | référentiel **natif** des données |
| `Acquisition.constellation` | `constellation` | — (ISO n'a pas de notion de constellation) | — | famille de satellites |
| `Acquisition.platforms` | `platform` | `MI_Platform.identifier` | `platform` (ACDD) ; nom standard CF `platform_name` | satellite |
| `Acquisition.instruments` | `instruments` | `MI_Instrument` | `instrument` (ACDD) | capteur |
| `Acquisition.processing_level` | `processing:level` | `MD_Identification.processingLevel` (19115-1) | `processing_level` (ACDD) | niveau L1C, L2A… |
| `Variable.band` | `eo:common_name` (v1.1.0, vocabulaire fermé) | `MD_Band` | — | bande, par son nom commun |
| `Variable.central_wavelength_um` | `eo:center_wavelength` (µm) | `MD_Band.peakResponse` | `radiation_wavelength` (m), coordonnée | longueur d'onde centrale |

**Les noms de plateforme sont normalisés à l'entrée** — minuscules, tirets —,
parce que trois hôtes écrivent le même satellite de trois façons
(X10-DIV-0024). C'est la forme que STAC recommande ; X10 l'impose.

**La version de traitement n'a pas de champ de catalogue**, délibérément :
la *processing baseline* change d'une prise de vue à l'autre au sein d'un
même jeu. Elle voyage avec ce qui a été rapporté — attribut du fichier
produit et lignage —, pas avec le jeu.

**Bande du producteur et bande normalisée sont deux termes.** `B04` est le
nom Sentinel-2 du rouge, `B4` celui de Landsat 8, `SR_B4` celui de sa
collection 2 : `Variable.band` vaut `red` pour les trois.

## Rôles d'acteur

Notre codelist réunit STAC et INSPIRE. Chaque terme garde l'orthographe de sa source — camelCase pour INSPIRE, dont la [codelist](https://inspire.ec.europa.eu/metadata-codelist/ResponsiblePartyRole) est gouvernée au niveau **« Legal (EU) »**, donc réglementaire.

| X10 | DCAT | INSPIRE | STAC | Sens |
|---|---|---|---|---|
| `producer` | `dcterms:creator` | `originator` | `producer` | a créé la ressource |
| `publisher` | `dcterms:publisher` | `publisher` | — | l'a publiée |
| `distributor` | `dcterms:publisher` (sens large) | `distributor` | `host` | la distribue, p. ex. un miroir |
| `resourceProvider` | — | `resourceProvider` | — | la fournit |
| `processor` | — | `processor` | `processor` | l'a transformée |
| `licensor` | `dcterms:rightsHolder` | *(aucun)* ; `rightsHolder` d'ISO 19115-1 en sortie NetCDF | `licensor` | la concède sous licence |
| `owner` | `dcterms:rightsHolder` | `owner` | — | la possède |
| `custodian` | — | `custodian` | — | en assume la redevabilité |
| `harvester` | — | *(aucun)* | — | l'a moissonnée et ré-exposée |
| `pointOfContact` | `dcat:contactPoint` | `pointOfContact` | — | contact pour la ressource |
| `author` | — | `author` | — | l'a rédigée |
| `user` | — | `user` | — | l'utilise |
| `principalInvestigator` | — | `principalInvestigator` | — | responsable de la collecte |

**`originator` n'est pas dans notre codelist**, délibérément. `producer` couvre le même concept et s'exporte vers `originator` ; deux termes pour une notion invitent l'incohérence. La correspondance étant bijective, l'aller-retour INSPIRE est sans perte.

**`licensor` et `harvester` n'ont aucun équivalent INSPIRE.** Le premier vient de STAC ; le second, parce qu'INSPIRE traite le moissonnage au niveau du service de découverte et non du rôle d'un acteur. Un export INSPIRE les rend par `owner` et `distributor`, avec perte de nuance — à documenter si l'export devient exigible.

## Droits et conditions

Trois notions, que notre premier modèle confondait en un champ.

| X10 | DCAT | INSPIRE |
|---|---|---|
| `Distribution.license` | `dcterms:license` | *Conditions applying to access and use* |
| `Distribution.access_rights` | `dcterms:accessRights` | [*Limitations on public access*](https://inspire.ec.europa.eu/metadata-codelist/LimitationsOnPublicAccess) |
| rôle `licensor` / `owner` | `dcterms:rightsHolder` | `owner` |

**Complété le 07/12/2026 : ce que la sortie NetCDF porte des droits.** `Retrieval.rights`, un modèle `Rights`, recueille ce que la licence d'une source oblige à conserver. Chaque champ sort en attribut global ; le nom vient d'ACDD quand ACDD en a un, sinon il porte le préfixe `x10_`. Les colonnes DCAT et INSPIRE ne sont pas rapprochées pour ces champs.

| X10 | Attribut NetCDF | Nom tiré de |
|---|---|---|
| `Rights.license_url`, à défaut `Rights.license_id` | `license` | ACDD |
| `Retrieval.license`, quand `rights` est absent | `license` | ACDD |
| `Rights.license_id` (identifiant SPDX) | `x10_license_id` | X10 |
| `Rights.producer` (un `Agent`) | `creator_name`, `creator_url` | ACDD |
| `Rights.licensor` (un `Agent`) | `contributor_name`, et `contributor_role` = `rightsHolder` | ACDD ; rôle tiré d'ISO 19115-1 `CI_RoleCode` — voir la limite ci-dessous |
| `Rights.attribution`, `[Year]` complété | `acknowledgement` | ACDD |
| `Rights.attribution`, telle que le concédant l'écrit, quand X10 la complète | `x10_attribution_template` | X10 |
| `Rights.copyright_notice` | `x10_copyright_notice` | X10 : ACDD n'en a pas |
| `Rights.disclaimer` | `x10_disclaimer` | X10 : ACDD n'en a pas |
| `Rights.additional_terms` | `x10_additional_terms`, joints par « ; » | X10 |
| déclaration de licence du producteur, quand X10 en retient une autre | `x10_source_license_statement` (GOES-19) | X10 |
| `Retrieval.cdm_data_type` (`CdmDataType`) | `cdm_data_type`, `Grid` ou `Image` | ACDD |

**Révision du 07/12/2026 : le créateur est le producteur.** La table écrivait `Rights.licensor` en `creator_name`, décision du 24/11/2026. ACDD définit `creator_name` comme « the person […] principally responsible for creating this data », et DCAT 3 §6.4.4 `dcterms:creator` comme « the entity responsible for producing the resource » : un moissonneur créditait donc l'Union européenne de la production de Sentinel-2. `Rights` porte désormais un `producer`, écrit en `creator_name` ; le concédant sort en contributeur, ACDD n'ayant aucun attribut de concédant. **Trois notions, trois emplacements** : le producteur (`creator_name`), le concédant (`contributor_name`), les titulaires du droit d'auteur, nommés dans l'avis que la licence impose (`acknowledgement` ou `x10_copyright_notice`).

**Limite de la correspondance, écrite le 07/12/2026 : `rightsHolder` n'est pas « titulaire ».** ISO 19115-1 le définit comme la partie qui **détient ou gère** les droits (« owning or managing rights »). Pour le relief, l'ESA ne les détient pas — l'article 9 de la licence les laisse au *Provider*, Airbus — : elle les gère, par sous-licence. Le rôle est le même pour toutes les sources ; qui détient le droit d'auteur se lit dans l'avis imposé.

**Concédant d'une renonciation, écrit le 07/12/2026 : une lecture X10.** Une renonciation CC0 n'a pas de concédant au sens d'une licence, et la collection STAC de HLS n'en déclare aucun. `contributor_name` y nomme le **déclarant** de la renonciation, le LP DAAC — une lecture de X10, pas un constat de la source.

**Ajouté le 07/12/2026 : `[Year]`.** L'avis juridique Sentinel impose « Contains modified Copernicus Sentinel data [Year] » sans dire ce que désigne l'année. X10 y lit l'année UTC de l'acquisition — une lecture, pas un texte du concédant —, et garde le gabarit d'origine sous `x10_attribution_template`. Sans instant d'acquisition, l'écriture est refusée.

**Ajouté le 07/12/2026 : la forme, `cdm_data_type`.** Une **forme** et non un domaine : `Grid` pour une grille de modèle, `Image` pour une image. Les deux notions divergent sur GOES-19, de la météo par son domaine, une `Image` par sa forme. Le connecteur la déclare ; le rédacteur l'écrit ; seul le COG la lit.

**Ajouté le 07/12/2026 : des droits instruits.** Une sortie dont les droits sont instruits porte `license`, `x10_license_id`, `contributor_name` et `contributor_role` ; le rédacteur ne les écrit que depuis un `Rights`. Il retire tout attribut de droits hérité du fichier décodé.

`access_rights` reprend **verbatim** la codelist INSPIRE : `noLimitations`, puis les huit alinéas de l'article 13 de la directive. Ce sont des motifs juridiques de restriction, non des licences — la confusion est fréquente et produit des métadonnées fausses.

## Lignage

| X10 `Retrieval` | PROV | INSPIRE |
|---|---|---|
| `artefacts` | `prov:Entity` | — |
| `retrieved_at` | `prov:Activity` + `endedAtTime` | *Date* de la lignée |
| `origin` | `prov:used` | — |
| `agent` | `prov:wasAssociatedWith` | — |
| `selection` | paramètres de l'`Activity` | — |
| `license`, `rights` | — | — |
| `origin_last_modified` | — | — |

**Complété le 07/12/2026.** Les deux dernières lignes ne sont pas rapprochées de PROV ni d'INSPIRE. `license` et `rights` sont détaillés sous « Droits et conditions » ; `origin_last_modified`, date de dernière écriture **déclarée par l'origine**, sort en `x10_origin_last_modified`.

**Révision du 07/12/2026 : le réseau de prévision.** Le *réseau* (*model run*) est l'analyse dont part une prévision ; CF le nomme `forecast_reference_time`, et `selection["run"]` le porte pour les deux sources de prévision, en UTC.

| X10 | Norme | Sens |
|---|---|---|
| `selection["run"]` | CF `forecast_reference_time` | le réseau **effectivement pris**, résolu une fois par origine pour l'IFS |
| `selection["requested_date"]`, `["requested_time"]` | — | ce qui a été demandé ; `null` laisse le réseau au résolveur |
| `selection["sent"]` | paramètres de l'`Activity` PROV | la requête **effectivement envoyée** au client ECMWF, date et heure explicites |
| `selection["completeness_reference"]` | — | par paquet Météo-France, le réseau contre lequel la complétude a été jugée — le même cycle, la veille ou avant ; `null` : aucun, le réseau n'est pas jugé et n'est pas publié |
| `Publication` | `dcat:Distribution` d'une livraison | une sortie et ce que le dossier servi en a fait : `collection`, réseau, empreinte, `published`, `withheld` — retenue —, ou `retired` — retirée, que plus rien ne la renouvelait |
| `cleanup_failures` | — | ce que la publication ou la rétention n'a pas pu faire ; ne dégrade pas le verdict |
| `expired` | — | fichiers de réseaux antérieurs retirés de la destination, la rétention écoulée. **Pas une perte** : rien de ce que l'exécution a produit n'y figure ; une collection retirée du dossier servi est une `Publication` `retired` |

**Nous sommes plus structurés qu'INSPIRE sur ce point.** GeoDCAT-AP ramène `LI_Lineage` à `dct:provenance`, c'est-à-dire un **énoncé en texte libre**. Produire cet énoncé depuis notre structure est trivial ; l'inverse serait impossible.

## Exposition — OGC API EDR, Coverages et Records

Ajouté le 03/12/2026, avec [exposition-ogc](exposition-ogc.md). Le serveur
est pygeoapi 0.24 ; la colonne « tel que servi » dit ce qu'il émet
réellement, mesuré, et non ce que la norme permet.

| X10 | OGC API | Tel que servi | Écart |
|---|---|---|---|
| sortie NetCDF-CF (un fichier) | `collection` (EDR et Coverages) | identifiant = nom du fichier sans extension ; titre = attribut `title` suivi de l'identifiant | une collection par fichier, pas par `Dataset` : le regroupement attend la décision de stockage |
| `Variable`, par son nom NetCDF | `parameter` EDR | `id` = nom de la variable (`t2m`), `observedProperty.label` = `long_name` | **le `standard_name` CF est perdu** ; il reste lisible dans le fichier natif |
| axe `valid_time` | axe `t` du domaine CoverageJSON ; `datetime`, ou `subset=valid_time(…)` | `t`, en UTC sans fuseau | `time`, heure du réseau, n'est pas servi ; une date en `Z` est ramenée à l'axe sans fuseau |
| `crs`, sphère de 6 371 229 m | `storage_crs` de la configuration ; `referencing` du CoverageJSON | CRS84 dans `referencing` ; la collection n'annonce pas `storageCrs`, que pygeoapi réserve aux collections EDR ou Features | **approximation déclarée** : la description de la collection nomme la sphère d'origine |
| licence de la sortie (`license`, `x10_license_id`) | lien `rel=license` de la collection, et sa description | le lien n'existe que si `license` est une URL ; la description dit toujours la licence, le producteur (`creator_name`), le concédant et son rôle (`contributor_name`, `contributor_role`), l'attribution (`acknowledgement`), et chaque autre attribut de droits et de provenance sous son nom, `history` compris | absente du CoverageJSON lui-même |
| sortie dont les droits ne sont pas instruits | — | refusée, en le nommant, par la collection comme par le COG | aucune exposition sans droits instruits |
| emprise demandée | `bbox` (Coverages) | réécrite en `subset` par `x10-api`, ou refusée en 400 quand elle ne peut pas l'être | `bbox` seul est ignoré par pygeoapi 0.24 |
| forme de réponse attendue par une famille de clients | `profile` (OGC API ; W3C *Content Negotiation by Profile*) | réservé : seule la valeur `default` existe, consommée par `x10-api` ; toute autre est refusée en 400 | stipulé, sans équivalent servi tant qu'aucun client n'en demande un autre |
| format de réponse | `f` | liste fermée par point d'accès : `json`, `html`, `netcdf` sur Coverages ; `json`, `html` sur EDR | un `f` inconnu est pris par pygeoapi pour le format natif |
| sortie X10 projetée ou datée sans axe (relief, imagerie) | — (fichier lié, comme un *asset* STAC) | COG sur `/files/{id}.tif`, type `image/tiff; application=geotiff; profile=cloud-optimized`, index `/files` ; **seule une sortie `cdm_data_type` = `Image`** | hors OGC API : ni EDR ni Coverages ne la servent avec pygeoapi 0.24 ; une `Grid`, ou une sortie sans forme déclarée, est refusée au COG |
| paramètre que le serveur n'honore pas (`scaleSize`, `z`, `limit`…) | — | refusé en 400 en le nommant, sur Coverages et sur EDR `position` et `cube` | pygeoapi 0.24 l'ignore sans le dire |
| `CatalogEntry` | `record` (Records) | `to_records()`, identifiant = celui du `Dataset` | — |
| `Distribution.license` | `properties.license` du record, et membre `license` de chaque lien `item` | l'identifiant SPDX commun, ou `other` si les origines diffèrent | `other` ne dit pas laquelle : les liens le disent |

**Révision du 07/12/2026 : la grammaire des requêtes.** Quatre notions entrent, et la ligne de l'axe daté gagne un alias. La table servie est dans [exposition-ogc](exposition-ogc.md#la-grammaire-servie-et-sa-norme).

| X10 | OGC API | Tel que servi | Écart |
|---|---|---|---|
| axe `valid_time` | `time(…)` sous `subset` (Coverages 1.0.0rc4, brouillon) | alias de l'axe daté, quel que soit son nom dans le fichier | — |
| instant demandé | `date-time` RFC 3339 (EDR `datetime`) ; valeur unique sous `subset` (Coverages) | EDR : date-heure complète, l'heure sans secondes lue `:00` ; Coverages : l'instant exact, composantes omises à zéro | une date seule est refusée sur EDR, minuit sur Coverages |
| intervalle ouvert | `..` ou borne vide (EDR, `datetime` Coverages) ; `*` (`subset` Coverages) | borné par l'étendue de l'axe | — |
| intersection vide | 204 (EDR 1.1 §9.2 ; Coverages « 204 or 404 ») | 204 ; les autres 204 relevés le 07/12/2026 — instant EDR, nom de paramètre inconnu — sont devenus 200 ou 400 | — |
| instance d'une collection | `/collections/{c}/instances` (EDR, classe *Instances*) | 404 nommé | classe non servie : une collection par fichier |

**Révision du 07/12/2026 : une adresse par produit.** La ligne « sortie NetCDF-CF (un fichier) » tient toujours pour le serveur ; ce qui change est ce que le client lui donne à servir.

| X10 | OGC API | Tel que servi | Écart |
|---|---|---|---|
| produit de prévision : la source, puis le nom de la sortie sans son réseau | `collection` | identifiant stable d'un réseau à l'autre, dans le dossier publié (`X10_PUBLISH`) ; il ne sert que le **dernier réseau complet** | réseaux passés non servis ; leur identité est au journal |
| hypercube d'un granule GRIB | — (une collection par hypercube) | nommé par ce qu'il porte : type et niveau, traitement, variables — `heightAboveGround2-instant__r2-t2m` ; le rang `__00` est retiré | — |
| réseau servi | description de la collection | « Forecast reference time: … », lu dans le fichier | décrit au démarrage du serveur : voir [exposition-ogc](exposition-ogc.md) |

**Révision du 07/12/2026 : « le concédant (`creator_name`) » est contesté.** ACDD définit `creator_name` comme le nom du créateur de la donnée, pas de son concédant ; les deux coïncident souvent, pas sur une source republiée. Le nom d'attribut est maintenu en l'état.

**Révision du 07/12/2026, seconde : tranché.** `creator_name` nomme le producteur, le concédant sort en `contributor_name` — voir « Droits et conditions ». La ligne de la table est corrigée.

## Plausibilité et preuves de la chaîne

Ajouté le 04/12/2026. **Deux sujets, deux vocabulaires, et aucun terme
ajouté à l'un ni à l'autre** : une **valeur** produite se juge en drapeaux
QARTOD, une **affirmation de la chaîne** en résultats EARL. Les noms de
famille et de base de seuil sont les nôtres, faute de référentiel ; chacun
déclare ci-dessous son rattachement le plus proche.

| X10 | Référentiel | Provenance | Sens |
|---|---|---|---|
| `QartodFlag` : `GOOD` 1, `UNKNOWN` 2, `SUSPECT` 3, `FAIL` 4, `MISSING` 9 | QARTOD, `ioos_qc.qartod.QartodFlags` | **reprise exacte**, codes compris | drapeau d'une valeur |
| `EarlOutcome` : `passed`, `failed`, `cantTell`, `inapplicable`, `untested` | `earl:OutcomeValue` | **reprise exacte** | résultat d'une affirmation de la chaîne |
| `QualityMeasurement` | `dqv:QualityMeasurement` | reprise | une mesure de plausibilité sur une variable produite |
| `QualityMeasurement.computed_on` | `dqv:computedOn` | reprise, **avec une liberté** : DQV y attend une ressource (`dcat:Dataset` ou `dcat:Distribution`), nous y mettons l'empreinte SHA-256 qui la désigne | l'empreinte de la sortie mesurée |
| `QualityMeasurement.value` | `dqv:value` | reprise | la part de points suspects ou faux |
| `ConversionAssertion` | `earl:Assertion` | reprise | une affirmation de la chaîne, vérifiée sur une exécution |
| `ConversionAssertion.subject` | `earl:subject` | reprise | l'empreinte de la sortie |
| `Span`, `fail_span`, `suspect_span` | QARTOD, `gross_range_test(fail_span, suspect_span)` | reprise | plage hors de laquelle une valeur est fausse, ou suspecte |
| `Span.tolerance` | — | **inventé** | marge que le codage du producteur ajoute — un empaquetage GRIB —, sans déplacer la borne |
| `ExternalComparison` (P5) | ISO 19157, évaluation **directe externe** de `DQ_QuantitativeAttributeAccuracy` | rattachement | tolérance entre deux sources d'une grandeur, et part de désaccord admise |
| `PipelineReport.run_plausibility` | — | **inventé** | mesures qui portent sur plusieurs sorties d'une exécution, et n'appartiennent à aucun granule |
| famille `domain_consistency` (P1) | ISO 19157 `DQ_DomainConsistency` | rattachement | valeur dans son domaine physique |
| famille `internal_consistency` (P2) | OMM, « internal consistency » ; ISO 19157 `DQ_ConceptualConsistency` ou `DQ_DomainConsistency`, non tranché | **inventé**, rattaché | relation entre deux grandeurs d'un jeu |
| familles `continuity` (P3), `field_statistic` (P4), `external_comparison` (P5) | ISO 19157 `DQ_TemporalConsistency` pour P3 (partiel), `DQ_QuantitativeAttributeAccuracy` pour P4 et P5 | **inventés**, rattachés | non encore outillées pour P3 et P4 |
| famille `conversion` (P6) | EARL | **inventé** | affirmation de la chaîne : unité réécrite, fichier écrit |
| `ThresholdBasis` : `physical`, `specified`, `empirical` | — ; le plus proche est la séparation QARTOD de `fail_span` et `suspect_span` | **inventé** | pourquoi une borne est où elle est. Une borne `physical` seule peut aller dans `fail_span` |

**La table de conformité** ([conformite](conformite.md)) reprend le modèle
de [standards-et-outillage.yaml](standards-et-outillage.yaml) :

| X10 | Référentiel | Provenance | Sens |
|---|---|---|---|
| promesse (`docs/conformite/promesses.yaml`) | `earl:TestCriterion`, via `Invariant` | rattachement | ce que la chaîne s'engage à faire, à une étape, pour des sources |
| mode `automatic`, `manual` | `earl:TestMode` | reprise | comment la promesse est vérifiée ; absent quand rien ne la vérifie |
| résultat `passed`, `untested` | `earl:OutcomeValue` | reprise, **déduit du mode** | ce que la vérification rend ; jamais écrit à la main |
| famille « rien ne se perd en silence », « ce qui sort est exploitable », « on ne devine pas à la place du producteur » | C1, exigence produit, C3 | **inventé** | à quel principe la promesse répond |

**Trois pièges, et le mot qui les évite.**
- **`valid_min` / `valid_max` de CF ne sont pas des bornes de plausibilité.**
  Dans le mécanisme NUG qu'ils servent, une valeur hors plage est
  **manquante**, pas implausible. La plausibilité ne les écrit ni ne les lit.
- **Une borne empirique ne rend jamais `FAIL`.** Un record battu est suspect,
  pas faux ; le modèle refuse une `fail_span` qui ne serait pas `physical`.
- **`UNKNOWN` et `untested` ne sont jamais un succès.** Une grandeur sans seuil,
  ou une preuve que l'outillage ne peut pas conduire, le dit.

## Pertes et retraits — le compte rendu

Ajouté le 07/12/2026. **Deux notions, deux noms.** Une **perte** est ce que la
sortie ne permet plus de reconstituer ; un **retrait** est une décision de
X10, nommée avec sa règle. Seule la perte dégrade le verdict. Les confondre
ferait rendre `partial` à tout granule qui porte du vent dérivé, et un verdict
toujours partiel ne discrimine plus rien.

| X10 | Référentiel | Provenance | Sens |
|---|---|---|---|
| perte — `GranuleReport.dropped` | ISO 19157 `DQ_CompletenessOmission`, « Omission » depuis ISO 19157-1:2023 : « data absent from the data set » | rattachement | identité présente à l'entrée, ni servie ni écartée par une règle ; pour un raster, `<bande>:clipped` (valeurs écrêtées par l'hôte) et `<bande>:scale` (comptes sortis sans échelle) |
| retrait — `GranuleReport.excluded`, `Exclusion` | ISO 19115-1 `LI_ProcessStep` (lignage) ; dans le fichier, CF `history` | rattachement | ce que X10 écarte, et la règle qui le décide |
| `ExclusionRule` : `derived_from_components`, `recomputable_statistic`, `recomputable_from_grid`, `outside_served_quantities`, `not_in_cf_standard_name_table` | — | **inventé** | les trois premières écartent ce qui se reconstitue depuis la sortie — `recomputable_from_grid` : une emprise ou un centre d'image, jamais une position de plateforme —, les deux dernières ce que X10 ne sert pas |
| `Verdict.COMPLETE` | — | **inventé** | tout ce qui est entré est ressorti, ou a été écarté par une règle nommée |
| `parameters_in` | — | **inventé** | identités distinctes de l'inventaire d'entrée : paramètre GRIB dans son édition, variable netCDF, bande raster |

**Le champ ne s'appelle pas `withdrawn`.** Le mot désigne déjà, dans les
sondes, un constat sur un producteur que nous avons retiré parce que nous
nous étions trompés. Un consommateur qui lirait `withdrawn` au compte rendu y
verrait une erreur de X10, là où il s'agit d'une décision. `excluded` n'a pas
d'autre emploi ; `omitted` est écarté, ISO 19157 l'emploie pour la perte.

**Ce que GOES-19 restitue en attribut**, une valeur par granule que ni la
grille ni la projection ne portent : `x10_nominal_satellite_subpoint_lat`,
`_lon`, `x10_nominal_satellite_height`, `x10_percent_uncorrectable_GRB_errors`
et `_L0_errors`, chacun avec son unité d'origine en `<nom>_units` ;
`institution` (CF), `processing_level` (ACDD), `x10_platform_id`,
`x10_orbital_slot`, `x10_scene_id`, `x10_instrument_id` ; la méthode de
cellule du producteur en `x10_source_cell_methods` ; la part de pixels par
drapeau (`percent_*_qf`) sur `DQF`. Le compte rendu n'inventorie que les
**variables** d'entrée : un attribut non repris n'y figure pas.

**CF et ACDD n'offrent aucune forme structurée de retrait** (CF 1.11 et ACDD
1.3, lus le 07/12/2026) : `external_variables` ne vaut que pour
`cell_measures`, `ancillary_variables` relie deux variables présentes. Le
fichier porte donc une ligne `history` par règle, seul emplacement que CF
prévoit pour une modification ; la forme structurée est au compte rendu. Le
rattachement ISO 19157 est lu par la documentation de GeoAPI, le texte ISO
n'ayant pas été lu.

## Hydro-océano — verticale, station, série, qualité, statut

Ajouté le 14/12/2026. **Correspondances établies par les textes eux-mêmes,
entre eux** ; chaque cellule a été lue dans l'édition citée — sigles et
adresses sous [Référentiels](#référentiels). **La colonne X10 est vide :
aucun terme n'est adopté**, et une colonne absente vaut mieux qu'une colonne
devinée. ISO n'est pas lu, ses textes étant payants : la colonne ISO dit ce
qu'en écrit un dérivé libre, et ne vaut que pour l'édition que ce dérivé
cite. « — » : le texte lu ne porte pas la notion.

| Notion | X10 | CF | ISO 19115 / 19156, par dérivé | INSPIRE | OHI S-100 | WaterML / SANDRE | STAC |
|---|---|---|---|---|---|---|---|
| sens de l'axe vertical | | `positive` = `up` / `down`, exigé hors unité de pression, `down` par défaut pour une pression (CF 1.13 §4.3, p. 43) ; ACDD : `geospatial_vertical_positive` (ACDD 1.3, *Recommended*) | — | `ElevationPropertyTypeValue` : *height*, « opposite to the gravity field », ou *depth* (TG EL §5.4.2.1.1, p. 50 ; p. 6) | `verticalCS` : EPSG 6498, profondeur vers le bas, ou 6499, hauteur vers le haut (S-100 Part 10c, Table 10c-6, PDF 547) ; S-102 n'admet que 6498 (S-102 Table 10-2, PDF 35) | — | — : la dimension verticale n'a pas d'attribut de sens (STAC-DC, *Vertical Spatial Dimension Object*) |
| référence verticale | | `geoid_name` ou `geopotential_datum_name`, attributs de grid mapping, mutuellement exclusifs (CF 1.13 annexe F, Table F.1, p. 177-178) ; `VERTCRS` d'un `crs_wkt` (§5.6.1, exemple 5.12, p. 66-67) ; référence dans le nom standard : `height_above_geopotential_datum`, `water_surface_height_above_reference_datum`… (CF-SN v96) ; ACDD : `geospatial_bounds_vertical_crs`, code EPSG (ACDD 1.3) | CRS vertical `SC_VerticalCRS`, ou CRS composé — ISO 19111:2007 selon TG EL §6.2.1.4.1, p. 111-114 | composante verticale d'un CRS composé : LAT en mer à marée appréciable, MSL sinon, EVRS à terre (TG EL §6.1.1.2, p. 105 ; bathymétrie §6.2.1.2, p. 110-111) | `verticalDatumReference` (1 : liste S-100, 2 : registre EPSG) et `verticalDatum` (Part 10c, Tables 10c-6 et 10c-23, PDF 547 et 580) ; liste `S100_VerticalAndSoundingDatum` (Table 10c-25, PDF 581-582) | WaterML : `verticalDatum` du `MonitoringPoint`, un `CD_VerticalDatum` d'ISO 19111 ou un identifiant EPSG (WML2-P1 §9.19.10, p. 64) ; SANDRE : référence altimétrique de la station, datée, et `SysAltiRefAlti`, nomenclature n° 76 (HYD 2.4 §V.29, §VI.179) ; Hub'Eau : `code_systeme_alti_serie` | `reference_system` d'une dimension `z` : EPSG, WKT2 ou PROJJSON, **4326 par défaut**, système sans axe vertical (STAC-DC) |
| zéro hydrographique, datum de carte | | **aucun terme** (constat ci-dessous) ; cinq noms standard rapportent la hauteur de marée à un niveau nommé — LAT, MHHW, MLLW, MLWS, MSL (`tidal_sea_surface_height_above_*`, CF-SN v96) — ; aucun ne nomme le zéro hydrographique ni un datum de carte | absent d'ISO 19111 selon TG EL : « important properties of these datums are missing from ISO 19111 » (p. 113) | `ChartDatum`, datum de carte non enregistré (TG EL §6.2.1.4.2, p. 115-116) ; niveau d'eau `WaterLevelValue` (TG HY §5.5.2.3.4, p. 92) | `hydrographicZero` = 49, « near the lowest astronomical tide (LAT) » ; `lowestAstronomicalTide` = 23 (Table 10c-25, PDF 582) | SANDRE : la laisse des plus basses eaux « correspond au zéro des cartes marines » (ETH 2.2 §V.10) | — |
| étendue verticale du jeu | | ACDD : `geospatial_vertical_min`, `geospatial_vertical_max` ; `geospatial_vertical_units`, EPSG:4979 par défaut, hauteur ellipsoïdale (ACDD 1.3) | `EX_Extent`, élément 45 d'ISO 19115 : « bounding box, bounding polygon, vertical, and temporal extent » — selon TG HY §8.3.3, p. 137 | facultative ; `EX_VerticalExtent` absent des textes lus (constat ci-dessous) | — | — | `extent` ou `values` d'une dimension `z` (STAC-DC) |
| station, point de mesure | | instance d'une `timeSeries` ; une variable de station `cf_role = timeseries_id` « strongly recommended », `platform_name`, `surface_altitude`, `platform_id` recommandées (CF 1.13 annexe H.2, p. 184) | `SF_SamplingPoint`, que `MonitoringPoint` spécialise (selon WML2-P1 §9.19, p. 62) ; « no formal facility or station concept within the O&M standard » (selon D2.9, PDF 90) | `EnvironmentalMonitoringFacility`, « a georeferenced object directly collecting or processing data » ; `specialisedEMFType` en donne pour exemples « platform, site, station, sensor » (TG EF §5.3.2.1.4, p. 55-56) | S-111 : `stationName`, `stationIdentification`, `locationMRN` (S-111 Table 12-4, PDF 117-118) | WaterML : `MonitoringPoint` (WML2-P1 §9.19) ; SANDRE : site et station hydrométriques (HYD 2.4 §VI.22, §VI.16) | — |
| identifiant de station | | `cf_role` = `timeseries_id`, `profile_id`, `trajectory_id` (CF 1.13 §9.5, p. 144) ; nom standard `platform_id`, « this may be a WMO station identification number » (CF-SN v96) | — | `inspireId` et `thematicId` (TG EF §5.3.2.1.2, p. 49) | `stationIdentification` : « Letter-number combination, or 'Not Available' » (S-111 Table 12-4, PDF 118) | SANDRE : `CdSiteHydro`, 8 caractères, zone hydrographique et numéro ; `CdStationHydro`, code du site et 2 caractères, « sous la responsabilité des producteurs » (HYD 2.4 §VI.22, §VI.16) ; Hub'Eau : `code_site`, `code_station` | — |
| réseau de stations | | — | — | `EnvironmentalMonitoringNetwork` (TG EF §5.3.2.1.5, p. 57) | — | `HY_HydrometricNetwork` (HYF §7.5.1) | — |
| série en station | | `featureType = timeSeries`, temps strictement croissants ; un seul type par fichier (CF 1.13 §9.1, Table 9.1, p. 138-139) | point `SF_SamplingPoint`, période `TM_Period` — selon TG OF §5.3.1.3, p. 60 | `PointTimeSeriesObservation`, dont le résultat est « a TimeSeries (from WaterML) » (TG OF §5.3.1.3, p. 60) | groupe `Group_nnn` : « a time point in a time series, or for different stations » (Part 10c, Table 10c-2, PDF 538) ; codages `fixedStations` = 1, `stationwiseFixed` = 8 (Table 10c-20, PDF 579) | WaterML : série de mesures en paires temps-valeur, *Measurement Timeseries TVP* (WML2-P1 §9.15, p. 45) | — |
| profil, trajectoire | | `profile`, `trajectory`, `timeSeriesProfile`, `trajectoryProfile` (CF 1.13 Table 9.1) | `SF_SamplingCurve` — selon TG OF §5.3.1.3, p. 61 | `ProfileObservation`, `TrajectoryObservation` (TG OF §5.3.1.2.7-8, p. 51-53 ; §5.3.1.3, p. 61) | codage `movingPlatform` = 4 (Table 10c-20, PDF 579) | — | — |
| nature du produit : observation, prévision, simulation | | — | — | `ResultNatureValue` : « primary data, processed data or coming from simulation models » ; valeurs au registre INSPIRE, non lues (TG EF p. 44) | `dataDynamicity` : `observation` 1, `astronomicalPrediction` 2, `analysisOrHybrid` 3, `hydrodynamicForecast` 5 (S-104 Table 12-10, PDF 98) | `processType` : `Simulation`, `ManualMethod`, `Sensor`, `Algorithm` (WML2-P1 §9.22, Table 8, p. 67) | `forecast:reference_datetime`, obligatoire, en UTC (STAC-FC) |
| **drapeau du producteur**, par valeur | | variable de drapeau liée par `ancillary_variables` (CF 1.13 §3.4, p. 35-36), décrite par `flag_values`, `flag_meanings`, `flag_masks` (§3.5, p. 37-40) ; noms standard `quality_flag`, `status_flag`, `<test>_quality_flag` (CF-SN v96) ; **aucun attribut ne nomme le schéma** (annexe A) | `resultQuality : DQ_Element [0..*]` pour une observation de qualité uniforme ; une qualité **par valeur** va dans le résultat — ISO 19156:2011 selon D2.9 (figure, PDF 46 ; §H.3.2.3, PDF 84-85) | aucun vocabulaire de drapeau | S-102 : qualité **par cellule**, non par valeur — `dataAssessment` et table d'attributs (S-102 Table 10-8, PDF 41) | WaterML : `quality`, six catégories `good`, `suspect`, `estimate`, `poor`, `unchecked`, `missing` (WML2-P1 §9.12.3.2.1, Table 5, p. 41) ; `qualifier`, pour le code du producteur (§9.12.3.2.5) ; Hub'Eau : `code_qualification_obs` | — |
| **drapeau de plausibilité calculé par X10**, QARTOD | | les **mêmes** noms standard : `gross_range_test_quality_flag`, `spike_test_quality_flag`, `rate_of_change_test_quality_flag`, `flat_line_test_quality_flag` (CF-SN v96) | — | — | — | — | — |
| exigence de qualité minimale | | — | mesures numérotées d'après ISO/DIS 19157:2012 — selon TG EL p. 121 | « No minimum data quality requirements » (TG EL §7.2, p. 136 ; TG OF p. 79) | « All the S-100 Quality measures are intentionally optional » (S-100 Part 4c, PDF 182) | — | — |
| incertitude verticale | | variable ancillaire d'incertitude (CF 1.13 §3.4, p. 35) | — | erreur quadratique moyenne, mesure 39 d'ISO/DIS 19157:2012 (TG EL §7.1.7, Rec. 29, p. 134-135) | S-102 : « 1-dimensional and at the 2-sigma or 95% confidence level » (S-102 §1.3.2.24, PDF 10) | — | — |
| **statut provisoire / validé** | | **aucun terme** (constat ci-dessous) | — | **aucun terme** ; le lignage, texte libre, peut dire « whether the data set has been validated or quality assured » (TG EL §8.1.2, p. 143) | — : *provisional* n'y qualifie qu'une spécification de service (S-100, `S100_OC_StatusType`, PDF 675) ou une publication en préparation (S-104, PDF 12) | WaterML : `status` de la série, « e.g. 'Validated', 'Provisional' », mais « WaterML2.0 does not currently define a code list » (WML2-P1 §9.4.1.8.2, p. 25) ; Hub'Eau : `code_statut` **par valeur**, 4 « Brute », 16 « Donnée validée » | — |

**Le statut existe chez les réseaux, pas dans les conventions.** Argo le
porte en `DATA_MODE` — `R` temps réel, `A` ajusté, `D` différé (Argo 3.44.0
§1.7, p. 16) —, OceanSITES en `data_mode` et `<PARAM>_DM` — `R`, `P`
provisoire, `D`, `M` mixte (OceanSITES 1.4 §3.4, p. 24). Ni l'un ni l'autre
n'a de nom CF.

### Drapeau du producteur, drapeau de X10 : deux notions, deux lignes

X10 juge déjà la plausibilité de **ses** sorties en drapeaux QARTOD
(`QartodFlag`, section [Plausibilité](#plausibilité-et-preuves-de-la-chaîne)).
Un producteur porte **les siens**, dans son schéma, et certains sont
QARTOD : le format des planeurs IOOS réserve
`qartod_<variable>_gross_range_flag`, `_spike_flag`, `_rate_of_change_flag`,
`_flat_line_flag`, `_primary_flag` aux résultats des tests QARTOD (NGDAC v4,
*Variables*, « Important Note »).

**Ce que produirait leur confusion.** CF donne aux deux les mêmes noms
standard et **aucun attribut ne dit qui a émis un drapeau, ni selon quel
schéma** (CF 1.13 annexe A) : un `gross_range_test_quality_flag` lu dans une
sortie ne dirait plus si le producteur a jugé la valeur ou si X10 l'a fait.
Un `FAIL` du producteur passerait pour un rejet de X10 ; un `UNKNOWN` de X10
— grandeur sans seuil — recouvrirait un `GOOD` du producteur. Et le même code
ne dit pas la même chose d'un schéma à l'autre :

| Code | MG54-3 v1, niveau primaire (§5.1, Table 1) | Argo 3.44.0, table 2 (§3.2.1, p. 76) | OceanSITES 1.4, table 2 (§3.2, p. 23) | QARTOD, repris par X10 |
|---|---|---|---|---|
| 0 | — | No QC is performed | unknown | — |
| 1 | Good | Good data | good data | `GOOD` |
| 2 | Not evaluated, not available or unknown | Probably good data | probably good data | `UNKNOWN` |
| 3 | Questionable/suspect | Probably bad data that are potentially adjustable | potentially correctable bad data | `SUSPECT` |
| 4 | Bad | Bad data | bad data | `FAIL` |
| 9 | Missing data | Missing value | missing value | `MISSING` |

Un 2 est « non évalué » chez la COI, `UNKNOWN` chez QARTOD (`ioos_qc.qartod.QartodFlags`,
nom repris par X10), « probablement bon » chez Argo et OceanSITES. Les codes 5 à 8 d'Argo et d'OceanSITES ne sont pas
repris ici.

### Ce que les textes lus ne portent pas — constats du 14/12/2026

Mesurés par recherche dans le texte de l'édition citée.

- **Aucun statut provisoire / validé dans CF, ACDD ni INSPIRE.** CF 1.13 :
  *provisional* n'apparaît que dans l'historique de gouvernance du document,
  *real-time* que pour la représentation ragged indexée (§9.3.4 et ses
  exemples de l'annexe H). ACDD 1.3 :
  ni *provisional*, ni *real-time*, ni *delayed*. INSPIRE : *provisional*
  absent de TG EL, TG HY, TG OF, TG EF, D2.9 et TG MD.
- **Aucun terme CF pour le zéro hydrographique.** Les attributs de datum
  vertical de CF 1.13 sont `geoid_name` et `geopotential_datum_name` (Table
  F.1) ; aucune des 5 164 entrées de CF-SN v96 ne nomme un datum de carte ni
  un zéro hydrographique ; cinq y rapportent la hauteur de marée à un niveau
  nommé — LAT, MHHW, MLLW, MLWS, MSL (`tidal_sea_surface_height_above_*`). Un tel zéro ne se dit en CF que par un `VERTCRS` en WKT (§5.6.1).
  S-100 a le terme (`hydrographicZero`, 49) ; CF non.
- **La troisième coordonnée n'a pas le même sens selon l'API.** OGC API –
  Features : « the (optional) third coordinate number is always the
  ellipsoidal height » (OAF1 §7.11, `/req/core/crs84`). EDR, sans `crs` :
  « heights will be assumed to be in meters above mean sea level » (EDR 1.1
  §8.2.4, p. 39-40 ; même texte en EDR 1.2 §8.2.4). Un même triplet
  `(lon, lat, z)` change de référence d'une API à l'autre, sans signal.
- **Aucune étendue verticale imposée par INSPIRE.** `EX_VerticalExtent`
  n'apparaît dans aucun des six textes INSPIRE lus ; le CRS, composante
  verticale comprise, se déclare par `referenceSystemInfo` (TG EL p. 146).

## Géo-carto — unité administrative, identifiant, édition, nomenclature, droits

Ajouté le 15/12/2026, même régime que la section précédente :
correspondances lues dans les textes de l'édition citée, **colonne X10
vide**, « — » quand le texte lu ne porte pas la notion, « non lu » quand
aucun texte de la colonne n'a été lu pour elle. La colonne IGN dit ce que le
service **sert**, pas ce qu'un standard prescrit.

| Notion | X10 | INSPIRE | DCAT-AP / GeoDCAT-AP | OGC API Features, WFS, GeoPackage | Formats d'échange | STAC | IGN, tel que servi |
|---|---|---|---|---|---|---|---|
| unité administrative | | `AdministrativeUnit` ; `nationalCode`, « thematic identifier corresponding to the national administrative codes » ; `nationalLevel`, niveau dans la hiérarchie nationale (TG AU §5.4.2.1.2, p. 51 ; p. 36) | non lu pour cette notion | — | — | non lu | Admin Express `commune` : `code_insee`, `code_insee_du_departement`, `code_siren`, `statut` |
| identifiant d'objet | | `inspireId`, « external object identifier … published by the responsible body » (TG LC p. 54) | — | chemin `/collections/{collectionId}/items/{featureId}` (OAF1 §7.1) | GeoJSON : un identifiant usuel « SHOULD be included » sous `id` (RFC 7946 §3.2) ; MVT : `id` facultatif par objet, « SHOULD be unique » dans la couche (MVT 2.1 §4.2) ; GeoParquet : aucun champ réservé, il est « RECOMMENDED » de désigner la colonne d'identifiant dans des métadonnées clé/valeur propres (GeoParquet 2.0, *Feature identifiers*) ; FGB : aucun champ réservé, une colonne peut être marquée `primary_key` (table `Column`) | non lu | `cleabs`, chaîne de 24 caractères (`COMMUNE_0000000000097601`) |
| version d'un objet | | `beginLifespanVersion`, « date and time at which this version of the spatial object was inserted or changed » (TG AU §5.4.2.1.1, p. 47, fiche *AdministrativeBoundary* ; §5.2.7, p. 32) | — | — | — | non lu | `date_creation`, `date_modification` (BD TOPO) |
| **édition d'un jeu** (millésime) | | non lu | `dcat:version`, `adms:versionNotes`, `dcat:hasVersion`, `dcat:inSeries` (DCAT-AP 3, *Quick Reference*) | `gpkg_contents.last_change`, « should be treated as informative » (GPKG 1.4 §1.1.3.1.2) | TileJSON : `version`, numéro semver **des tuiles**, facultatif (§3.17) | non lu | dans le **nom** du livrable (`…_D976_2023-03-15`) et dans une table propre au produit (`metadonnees_lot.titre_ressource`) ; aucun champ d'édition dans l'objet servi par WFS |
| CRS de stockage | | au moins un CRS du registre INSPIRE par collection, recommandé (GP OAPIF §8.5, `/rec/inspire-crs/recognised-crs`) | système de référence déclaré, propriété *reference system* (GeoDCAT-AP 3) ; pas de notion de stockage | `storageCrs`, exigé quand toutes les entités d'une collection partagent un CRS (OAF2 §6.2.2, Req. 3) ; CRS84 par défaut en sortie (OAF1 §7.11, `/req/core/crs84`) ; table `gpkg_spatial_ref_sys` (GPKG 1.4 §1.1.2.1.1) | GeoParquet 1.1 : `crs` en PROJJSON, **CRS84 si absent** ; GeoParquet 2.0 : CRS porté par le type logique Parquet ; GeoJSON : CRS84, sauf accord préalable entre parties (RFC 7946 §4) ; FGB : `Crs.org`, `Crs.code` (0 = inconnu), `Crs.wkt` | `proj:code`, `proj:wkt2`, `proj:projjson` (STAC-PJ) | `gpkg_spatial_ref_sys` EPSG:4471 et, dans `metadonnees_lot`, `urn:ogc:def:crs:IGNF:1.1` `RGM04UTM38S` pour le même livrable |
| sens des anneaux | | — | — | — | RFC 7946 : extérieur anti-horaire, mais un lecteur « SHOULD NOT reject » l'inverse (§3.1.6) ; GeoParquet 1.1 : `orientation`, absente = aucune assertion | non lu | — |
| page, troncature | | suivre les liens `next` « is considered to meet the requirements for a download service » (GP OAPIF §8.1, NOTE 5) | — | WFS : plafond annoncé par `CountDefault` (§7.6.3.5), pagination par `next`/`previous` (§7.7.4.4.1) ; OAF1 : `limit` au-delà du maximum n'est pas une erreur (`/req/core/fc-limit-response-1`), lien `next` **recommandé** seulement (`/rec/core/fc-next-1`) | — | non lu | `CountDefault` 5000 annoncé ; au-delà, 5 000 objets rendus, **sans** `next`, en GeoJSON comme en GML |
| **classe d'occupation du sol** | | `LandCoverNomenclature`, nomenclature de référence selon ISO 19144-2 (TG LC §5.4.2.1.1) ; `LandCoverValue` = `class` + `coveredPercentage` (§5.5.2.2.2) ; liste `CorineValue` (§5.4.2.2.1) | — | — | — | `classification:classes`, « unique coded integer values » d'un raster ou d'une bande (STAC-CL) | RPG : la nomenclature servie comme **couche** (`codes_cultures` : `code_culture`, `libelle_culture`) |
| **licence** du jeu | | lien vers la licence du jeu dans `/collections`, relation `license`, exigé (GP OAPIF §8.1, `/req/pre-defined/licence`) | *licence* sur la distribution ; *access rights* sur le jeu et la distribution : deux propriétés distinctes (GeoDCAT-AP 3, propriétés des classes) | lien de licence par collection, relation `license`, recommandé (OAF1 §7.13.2, `/rec/core/fc-md-license`) ; GeoPackage **peut** la porter dans un document de métadonnées, dont `md_standard_uri` nomme la structure (GPKG 1.4, *Metadata Table*) | TileJSON : `attribution`, facultatif (§3.4) ; FGB : `metadata` libre, aucun champ de licence ; MVT : — | non lu | flux Atom sans élément `rights` trouvé ; BD TOPO GPKG : licence en texte dans `metadonnees_lot` (« licence ouverte Etalab », sans version) |

Une **republication** d'OCS GE en GeoParquet, hors de l'IGN, porte par objet
deux codes — couverture `code_cs`, usage `code_us` — et un `millesime` : la
classe y est un couple, et l'édition un attribut de l'objet.

### Droits propres au vecteur

Les licences ouvertes du domaine ne se distinguent pas par le droit
d'usage mais par **ce qu'elles imposent à la sortie**.

| Obligation | ODbL 1.0 | OSMF-CG, OSMF-AG | LO 2.0 | CDLA-P 2.0 |
|---|---|---|---|---|
| attribution | avis pour la base (§4.2) ; avis pour une œuvre produite utilisée publiquement (§4.3) | crédit à « OpenStreetMap » et mention de l'ODbL, par exemple par un lien vers la page de copyright (OSMF-AG, *Attribution text*) | source, « au moins le nom du Concédant », **et date de dernière mise à jour** (p. 1) | — |
| partage à l'identique | toute base dérivée utilisée publiquement (§4.4) ; une œuvre produite n'en est pas une (§4.5 b) | une base **collective**, non dérivée, tant qu'un même type de données est tout OSM ou tout non-OSM dans un même découpage régional (*Collective Database*) | — | — |
| mise à disposition | la base dérivée entière, le fichier de ses modifications ou leur méthode, **aux destinataires** (§4.6) | publier une œuvre produite oblige à publier la base (*Produced Work*) | — | le texte de la licence avec la donnée partagée (§2.1) |
| seuil | « Substantial », défini à l'article 1 ; des extractions répétées et systématiques de parties non substantielles peuvent en constituer une | moins de 100 objets, extraction non systématique, ou zone d'au plus 1 000 habitants — une seule fois (*Substantial*) | — | — |

### Ce que les textes lus ne portent pas — constats du 15/12/2026

- **Aucun format d'échange vecteur lu n'a de champ de licence** :
  GeoParquet, FlatGeobuf, MVT, GeoJSON. GeoPackage peut la porter dans un
  document de métadonnées, dont `md_standard_uri` nomme la structure.
- **L'édition d'un jeu n'a de champ que dans les formats de tuiles** :
  `version` en TileJSON (§3.17) ; GeoPackage déclare informatif son seul
  horodatage de contenu (`last_change`) ; GeoParquet, FlatGeobuf et GeoJSON
  n'en ont pas.
- **Aucun identifiant d'objet n'est réservé** par GeoParquet ni FlatGeobuf :
  le premier recommande de désigner la colonne, le second permet de la
  marquer ; GeoJSON et MVT le recommandent sous `id`.
- **Une tuile vectorielle ne dit ni son emprise ni sa projection** : « A
  Vector Tile SHOULD NOT contain information about its bounds and
  projection » (MVT 2.1 §3).

## Architecture — architecture fonctionnelle, cas d'usage, chaîne fonctionnelle, forme, filière

Ajouté le 16/12/2026. Ces termes décrivent X10 lui-même, pas un jeu de
données. Ils sont repris de l'ingénierie système (SEBoK) quand elle les
définit, et sinon attestés dans le domaine ou déclarés forgés.

| Notion | X10 (fr) | X10 (en) | Référentiel | Combien |
|---|---|---|---|---|
| ce que fait X10, indépendamment des composants qui le réalisent : chercher, rapporter, traduire, étiqueter et contrôler, rendre compte, servir | **architecture fonctionnelle** | *functional architecture* | « a set of functions and their sub-functions that defines the transformations of input flows into output flows performed by the system to achieve its mission » (SEBoK, glossaire) | une |
| un usage de X10 : ce qu'il fait pour un acteur, et comment cet acteur s'y adresse | **cas d'usage** | *use case* | « description of the behavioral requirements of a system and its interaction with a user » (ISO/IEC/IEEE 26515, repris par le glossaire SEBoK) | un par usage, ci-dessous |
| la suite des fonctions qu'un cas d'usage parcourt, en tout ou en partie | **chaîne fonctionnelle** | *functional chain* | voisin du SEBoK : « a chain of functions that are performed as a sequence and synchronized by a set of control flows to work to achieve a global transformation of inputs into outputs », sous le nom *scenario of functions* (*Logical Architecture* §1.2). Le SEBoK n'emploie pas *functional chain*, et son scénario porte en plus la synchronisation, que la notion X10 ne retient pas. Le terme est attesté en ingénierie système à base de modèles : « A functional chain is a means to describe one specific path among all possible paths traversing the dataflow », « in a given context » (Arcadia-QA §4.5, p. 19), chacune « describing a use case » d'une capacité (§4.1, p. 16) | une par cas d'usage |
| l'axe qui sépare les filières | **forme** | *data form*, **forgé** | le terme établi le plus proche est le *feature type* du CDM d'Unidata, auquel renvoie ACDD ; il n'est pas repris parce qu'il entre en collision avec `featureType` de CF et avec le *feature type* d'ISO 19109, une classe d'entités | — |
| ce que l'architecture fonctionnelle fait d'une forme : format normalisé, étiquetage, voie d'exposition | **filière** | *processing chain* | mot attesté, sens différent : à l'Ifremer, « un ensemble de données cohérentes pouvant avoir en commun une thématique, un mode de collecte ou de traitement, une finalité (usages), et/ou une communauté d'utilisateurs ; et pour laquelle il existe un pilotage scientifique significatif dédié » (Ifremer-P8, p. 5) — un découpage par thème, collecte ou usage, non par forme ; *processing chain* désigne en observation de la Terre une réalisation propre à un instrument et à un niveau de produit (ESA-PC) | une par forme |

**Les cas d'usage.** Notre propre vérification de bout en bout, par
`x10-client` ; un système externe qui réutilise les paquets comme
bibliothèque ; l'exposition des résultats par API, par `x10-api` ; un SIG
externe qui exploite les sorties. Ils parcourent la même architecture
fonctionnelle, mais pas par les mêmes fonctions.

**Une filière se nomme par sa forme, jamais par sa source ni par son
domaine.** Elle fixe ce qui suit l'acquisition ; l'acquisition elle-même
reste propre à chaque source, et une filière sert plusieurs connecteurs.
Sentinel-2, le relief, HLS et GOES-19 relèvent de la même forme, `Image`,
par des accès différents. Les formes que X10 écrit sont celles de
`CdmDataType`, dans `x10_models`.

**Deux écarts, au 16/12/2026**, à côté de l'énoncé qu'ils démentent :

- **une même forme n'a pas encore une seule voie d'exposition** : GOES-19,
  une `Image`, n'est pas servi en COG faute de `crs_wkt`
  ([exposition-ogc](exposition-ogc.md)) ;
- **la frontière entre grille et image suit l'origine plus que la forme** :
  le relief, une grille latitude-longitude, est déclaré `Image` parce qu'il
  vient d'un raster observé servi en COG ; CF, CovJSON et ISO 19115-1 ne
  séparent pas les deux, seul le CDM le fait.

| Forme | CDM `FeatureType` (netCDF-Java 5.6), d'où ACDD 1.3 tire `cdm_data_type` | CF 1.13 | CovJSON 1.0 `domainType` (§9.10) | ISO 19115-1 `MD_SpatialRepresentationTypeCode` |
|---|---|---|---|---|
| grille | `GRID` ; X10 écrit `Grid` | sans `featureType` : hors géométries discrètes (chap. 9) | `Grid` | `grid` |
| image | `IMAGE` ; X10 écrit `Image` | sans `featureType` | `Grid` | `grid` |
| série en station | `STATION` | `featureType = timeSeries` | `PointSeries` | `vector` |
| profil | `PROFILE` | `featureType = profile` | `VerticalProfile` | `vector` |
| trajectoire | `TRAJECTORY` | `featureType = trajectory` | `Trajectory` | `vector` |
| entités vectorielles | `SIMPLE_GEOMETRY` | géométries (§7.6), seules ou combinées à un `featureType` | `Point`, `MultiPoint`, `Polygon`, `MultiPolygon` ; aucune ligne | `vector` |

ACDD n'énumère pas les valeurs de `cdm_data_type` : il renvoie au
`dataType` de THREDDS, dérivé du CDM. ISO 19115-1 classe toutes ces formes
sous `grid` ou `vector` parmi ses six codes : il ne suffit pas comme axe.
CovJSON voit toute donnée comme une couverture, et n'a pas de type pour des
entités attributaires.

### Deux notions voisines, deux noms

- **Chaîne fonctionnelle et filière.** La première suit un cas d'usage à
  travers les fonctions ; la seconde fixe ce que ces fonctions font d'une
  forme. Les confondre ferait croire qu'une nouvelle forme exige de
  nouvelles fonctions, alors qu'elle exige une nouvelle filière.
- **Filière et source.** Les « quatre chaînes »
  d'[imagerie-et-acces-raster](imagerie-et-acces-raster.md) sont quatre
  sources éprouvées de bout en bout, toutes de forme `Image`, et non quatre
  filières.
- **« La chaîne », sans qualificatif**, a trois sens dans les notes, que le
  contexte sépare : le plus souvent l'acquisition jusqu'à l'écriture (la
  « chaîne ETL » de `x10-connectors`) ; parfois tout ce que X10 réalise ;
  et, dans « chaîne de normalisation », les standards et l'outillage
  qu'elle mobilise ([standards-et-outillage](standards-et-outillage.md)).
  Aucun n'est une filière ni une chaîne fonctionnelle.
- **Forme et requête.** Les types de requête d'EDR — `position`, `area`,
  `trajectory`… — sont des formes **demandées** ; une forme de X10 est
  celle de la donnée **stockée**.

### Référentiels de cette section

| Sigle | Référentiel | Source |
|---|---|---|
| SEBoK | *Guide to the Systems Engineering Body of Knowledge*, v. 2.15 (30/11/2026) : *Logical Architecture* §1.2 ; glossaire, *Functional Architecture*, *Use Case* | <https://sebokwiki.org/wiki/Logical_Architecture>, <https://sebokwiki.org/wiki/Functional_Architecture_(glossary)>, <https://sebokwiki.org/wiki/Use_Case_(glossary)> |
| ISO/IEC/IEEE 26515 | *Systems and software engineering — Developing user documentation in an agile environment*, 2011, cité par le glossaire SEBoK ; texte non lu | — |
| CDM | Unidata netCDF-Java 5.6, énumération `ucar.nc2.constants.FeatureType` | <https://docs.unidata.ucar.edu/netcdf-java/5.6/javadoc/ucar/nc2/constants/FeatureType.html> |
| CovJSON 1.0 | OGC CoverageJSON Community Standard 1.0, 21-069r2, §9.10 *Common Domain Types* | <https://docs.ogc.org/cs/21-069r2/21-069r2.html> |
| ISO 19115-1 (codes) | catalogue de codes ISO/TC 211, `MD_SpatialRepresentationTypeCode` | <https://schemas.isotc211.org/resources/codelists/ISO19115-1.1.mcc.MD-SpatialRepresentationTypeCode/> |
| Ifremer-P8 | Ifremer, fiche processus P8 « Recueillir et mettre à disposition des données sur le milieu marin », v4.4 (février 2023), sous-processus A, p. 5 | <https://data-sismer.ifremer.fr/rda_wcs_coretrustseal/R0-D3-ISO9001_Ifremer-P8_process_sheet_v4.4.pdf> |
| Arcadia-QA | J.-L. Voirin, *Arcadia — Questions & Answers*, Thales, 2023, §4.1 et §4.5 | <https://mbse-capella.org/resources/arcadia-reference/Arcadia%20Q&A.pdf> |
| ESA-PC | ESA, *Ground Processor Prototype* (MetOp, GOME-2) : « level 0-1 processing chain » | <https://www.esa.int/Applications/Observing_the_Earth/Meteorological_missions/MetOp/Ground_Processor_Prototype> |

## Extensions X10, sans équivalent

| Champ | Pourquoi |
|---|---|
| `Distribution.provider` | DCAT ne porte aucun agent sur une distribution — `dcterms:publisher` appartient à la ressource. Or une distribution par origine n'a de sens que si l'on sait qui la sert. Les rôles de l'agent portent la précision. |
| `Distribution.priority` | La politique de résolution entre origines redondantes. Aucun référentiel ne modélise une préférence entre miroirs. |
| `Distribution.origin` | Identifiant court de l'origine, transmis au connecteur. Commodité, pas une notion. |

## Pourquoi STAC n'est pas la cible du catalogue

STAC reste pertinent pour le catalogage d'imagerie et pour consommer les sources qui en exposent. Il **ne convient pas à la redondance** : sa spécification pose qu'il ne doit y avoir *qu'un seul* `host`, désignant un hébergeur faisant autorité. C'est précisément le cas que `Distribution` doit modéliser.

## Conformité — où nous en sommes

**Compatible, non conforme.** X10 n'émet pas de métadonnées INSPIRE et ne prétend à aucune conformité. L'alignement du vocabulaire rend cette production mécanique le jour où elle serait exigée, par exemple si X10 alimentait une infrastructure de données géographiques publique.

Trois écarts subsisteraient à combler ce jour-là : les éléments de métadonnée obligatoires du profil INSPIRE que nous ne portons pas — identifiant de ressource, emprise géographique, référentiel de coordonnées, contact de la métadonnée ; la sérialisation, INSPIRE attendant du XML ISO 19139 ; et l'énoncé de lignée en texte libre, à dériver de `Retrieval`.

**Révision du 14/12/2026 : « compatible, non conforme » n'est pas un degré INSPIRE.** Le degré de conformité déclaré à une spécification prend trois valeurs : `true` pour une ressource conforme, `false` pour une ressource non conforme, ou un `gmd:pass` vide portant `nilReason="unknown"` quand la conformité n'a pas été évaluée (TG MD, TG Requirement C.22, p. 62). Notre formule n'est aucune des trois.

**Révision du 14/12/2026, seconde : les trois écarts ne sont pas les seuls.** Le TG MD pose d'autres exigences que ce document ne couvre pas — établi contre le vocabulaire de la Rosette, pas contre le code. Pour deux lignes, l'élément lui-même est déjà mis en correspondance (« Rôles d'acteur », « Droits et conditions ») ; ce qui manque est l'adresse fonctionnelle et les valeurs réservées :

| Élément | Obligation | Source |
|---|---|---|
| mot-clé de thème INSPIRE, avec la citation du vocabulaire d'origine | au moins un | TG MD, TG Requirement 1.4, p. 67 |
| catégorie de sujet ISO 19115 (`MD_TopicCategoryCode`) | au moins une | TG Requirement 1.7, p. 72 |
| référence temporelle : une date de publication, de révision ou de création de la ressource | au moins une | TG Requirement C.11, p. 44 |
| adresse électronique **fonctionnelle** de l'organisation responsable | pour chaque organisation | TG Requirement C.10, p. 43 ; même exigence pour le contact de la métadonnée, C.6, p. 39 |
| date de la métadonnée | une | TG Requirement C.7, p. 40 |
| conditions d'accès et d'usage : quand aucune ne s'applique ou qu'elles sont inconnues, les valeurs réservées `noConditionsApply` ou `conditionsUnknown` | un élément, au moins une condition | TG Requirement C.18, p. 54-55 |
| conformité : une spécification citée et son degré | au moins une | TG Requirements C.20 à C.22, p. 59-62 |

---

## Décisions arrêtées, déplacées du guide le 20/11/2026

*Elles occupaient la moitié d'un fichier relu à chaque session. Le guide
y renvoie désormais ; le texte est inchangé.*

- **Vocabulaire aligné sur DCAT, PROV-O et INSPIRE.** La correspondance complète est **ci-dessus** — notre pierre de Rosette, qui joue le rôle que GeoDCAT-AP joue entre INSPIRE et DCAT. **La consulter avant d'ajouter ou de renommer un terme du vocabulaire** : la plupart des notions sont déjà normalisées.
  Deux points vérifiés le 02/10/2026. La codelist INSPIRE des rôles est gouvernée au niveau **« Legal (EU) »**, donc réglementaire. Et `dcterms:publisher` n'est **pas** une propriété de `dcat:Distribution` : elle appartient à la ressource, d'où `Dataset.publisher` et une extension X10 nommée `Distribution.provider`, DCAT ne modélisant aucun agent par distribution.

- **Licence et restriction d'accès sont deux notions.** `Distribution.license` porte les conditions d'usage, `Distribution.access_rights` les motifs juridiques de restriction, repris verbatim de la codelist INSPIRE des alinéas de l'article 13. Les confondre produit des métadonnées fausses.

- **Vocabulaire du catalogue aligné sur DCAT et PROV-O**, sans sérialisation RDF. Ces standards distinguent depuis longtemps ce que notre premier modèle confondait : `dcterms:creator` le producteur, `dcterms:publisher` le diffuseur, `dcat:Distribution` un accès concret, `dcat:CatalogRecord` une ré-exposition après moissonnage, et PROV-O le lignage. Les réinventer aurait été une faute ; un export DCAT ou STAC reste possible sans rien reprendre.
  **`DataSource` est supprimé** — question en suspens depuis le premier connecteur, désormais tranchée. Le vocabulaire (`Agent`, `Dataset`, `Distribution`, `Retrieval`) vit dans `x10-models` parce que ce sont des modèles de domaine ; le registre et la politique de résolution vivent dans `x10-catalog` parce qu'un registre est un comportement, pas un type — `Registry` le porte depuis le 16/10/2026, l'écart entre cette intention et le code ayant duré deux semaines.

- **L'unité téléchargeable s'appelle un `granule`, pas un « paquet ».** Le mot du producteur entre en collision deux fois : avec le **paquet Python**, et avec **GeoPackage**, norme OGC que X10 produira dès qu'il fera de la géographie. `granule` vient de l'OMM elle-même : **WCMP2 l'emploie en clause normative** — « a dataset is the primary granularity of a WCMP record describing a collection of data granules » — et pose la relation `item` pour un granule unique, comme OGC API – Records dont il est l'extension, et comme STAC. Le mot n'a aucun sens logiciel. Il ne remplace pas `Distribution`, qui dit **où aller chercher** ; un granule est ce qu'on rapporte. « Paquet » reste employé pour un produit **nommé** du producteur — le paquet SP1 —, où le mot est le sien. Correspondance complète **ci-dessus**.
  **Révision du 07/12/2026** : la correspondance du granule avec `dcat:Distribution` est contestée — voir sous la table des classes.

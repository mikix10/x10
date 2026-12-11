# Image de collecte X10, et sonde de son propre deploiement.
#
# ELLE COLLECTE : c'est elle que `deploy/k8s/job.yaml` epingle et lance.
# L'en-tete precedent disait « elle ne collecte rien » -- vrai jusqu'au
# 30/11/2026, date que le paragraphe suivant porte.
#
# Elle prouve en outre trois choses dans un orchestrateur : qu'une image a
# nous demarre, que la pile GRIB s'y importe avec les memes tables que
# l'integration continue, et que le sortant atteint les producteurs que
# les connecteurs declarent.
#
# Elle porte aussi le point d'entree de collecte depuis le 30/11/2026 :
# `x10-client` declare `[project.scripts]`, et c'est cette commande qui est
# le POINT D'ENTREE PAR DEFAUT. La sonde, elle, se demande explicitement --
# `command: ["python", "/opt/verifier.py"]` dans un manifeste,
# `--entrypoint python` sous Docker.
#
# L'inverse avait ete envisage, et il est pire : une tache de collecte dont
# le `command:` manque rendrait alors le rapport de la sonde et un code 0,
# soit une collecte qui n'a rien collecte et qui se declare reussie. Avec
# `x10` par defaut, le meme oubli rend l'aide et un code 2. Entre deux
# defauts, le plus cher est celui qui ne se voit pas.

# L'image de base est epinglee par EMPREINTE, jamais par etiquette : une
# etiquette est mutable, et c'est exactement la doctrine qui fait epingler
# les actions GitHub par empreinte. Relevee le 23/11/2026 pour
# `python:3.12-slim` ; pour en relever une nouvelle, sans Docker :
#
#   T=$(curl -s "https://auth.docker.io/token?service=registry.docker.io\
#   &scope=repository:library/python:pull" | sed -n 's/.*"token":"\([^"]*\)".*/\1/p')
#   curl -sI -H "Authorization: Bearer $T" \
#     -H "Accept: application/vnd.oci.image.index.v1+json" \
#     https://registry-1.docker.io/v2/library/python/manifests/3.12-slim \
#     | grep -i docker-content-digest
FROM python:3.12-slim@sha256:5e2bdb1b0d542d5039cffb8181c65930093949194a65c365dfb1b0fe13a4fa5b

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:${PATH}"

# `uv` est epingle a la version du poste et de l'integration continue : une
# resolution differente ici produirait un environnement different la.
RUN pip install --no-cache-dir uv==0.12.16

WORKDIR /src
COPY pyproject.toml uv.lock ./
COPY packages/ packages/
COPY services/ services/

# `--frozen` installe EXACTEMENT ce que le verrou dit, sans reresoudre.
# Sans lui, deux constructions du meme commit embarqueraient deux versions
# d'ecCodes -- donc deux jeux de tables sous une meme empreinte d'image, et
# la tracabilite que l'empreinte est censee porter serait fausse.
#
# C'est `x10-client` qui est installe, et non `x10-connectors` seul : il
# apporte la commande `x10`, et tire le connecteur par dependance. Ce que
# cela ajoute au-dela du paquet precedent est du Python pur -- le catalogue
# et les modeles -- la pile scientifique etant deja la par l'extra `grib`.
#
# `s3` est la pour que le journal survive au pod : sans lui, un
# `X10_JOURNAL` en `s3://` ferait refuser le depart -- franchement, mais
# dans le cluster. Cout mesure le 01/12/2026 : 24 Mio installes, quatre
# paquets en Python pur, sur une image qui porte deja la pile GRIB.
#
# `stac` apporte `pystac-client` et `rasterio`, donc les trois sources
# d'imagerie -- Sentinel-2, le relief Copernicus, NASA HLS. Sans lui
# l'image ne couvre que trois sources sur six, mesure du 10/12/2026 dans
# l'image publiee elle-meme : `ModuleNotFoundError` sur les deux modules.
RUN uv sync --frozen --no-dev --package x10-client --extra grib --extra s3 --extra stac

# `libexpat1` N'EST PAS UNE DEPENDANCE PYTHON, et c'est pourquoi aucun
# verrou ne la porte. Les roues de `rasterio` -- donc l'extra `stac`, donc
# l'imagerie Sentinel-2, le relief Copernicus et NASA HLS -- la chargent
# dynamiquement, et AUCUNE image `python:*-slim` ne la fournit : mesure du
# 10/12/2026, zero entree sur trixie comme sur bookworm, quatre sur
# l'image complete. L'ajouter ici coute une centaine de kilo-octets ;
# passer a l'image complete en couterait 357 Mio.
#
# ELLE NE SUFFIT PAS SEULE : ce que cette ligne ferme est le PREALABLE
# SYSTEME -- pour une centaine de kilo-octets, l'extra cesse d'etre bloque.
# L'extra lui-meme s'installe plus haut.
#
# Revision du 10/12/2026. Le texte precedent disait que l'extra coutait
# 138 Mio de roues et que « la decision n'est pas prise ici ». Elle est
# prise. Ce qui l'a emportee : une image qui porte la bibliotheque systeme
# sans porter la roue qui s'en sert ne couvre toujours que trois sources
# sur six, et le defaut ne se voit qu'a l'execution, dans le cluster.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends libexpat1 \
    && rm -rf /var/lib/apt/lists/*

COPY deploy/verifier.py /opt/verifier.py

# Utilisateur sans privilege, dont l'identifiant numerique est repris tel
# quel par `runAsUser` dans le manifeste : les deux doivent concorder.
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin x10
USER 10001

# **L'IMAGE DECLARE CE QU'ELLE DOIT POUVOIR IMPORTER**, et `deploy/verifier.py`
# importe cette liste-la sans en ecrire aucune. Les deux recettes du depot
# n'installent pas la meme pile : une liste tenue dans la sonde serait fausse
# pour l'une des deux, et la sonde rendrait tout-vert sur une image amputee.
#
# Ce que chaque nom couvre ici : `eccodes` et `cfgrib` le decodage GRIB2,
# `xarray` et `netCDF4` le chemin decodage-ecriture, `pystac_client` et
# `rasterio` les trois sources d'imagerie de l'extra `stac`, `boto3` le
# journal sur magasin d'objets de l'extra `s3` -- sans lui, un `X10_JOURNAL`
# en `s3://` ne fait refuser le depart que dans le cluster.
#
# REVISION DU 11/12/2026 : `xarray` et `netCDF4` MANQUAIENT, et c'etait le
# defaut meme que cette declaration ferme. Les deux sont des entrees
# EXPLICITES des extras `grib` et `stac` -- ni `cfgrib` ni `rasterio` ne les
# tirent --, et `grib2.py` comme `netcdf_cf.py` ne les importent que dans le
# chemin d'ecriture, jamais au chargement. Sans eux, la garde d'import
# passait, la sonde passait, et la collecte levait dans le cluster.
#
# C'est desormais tenu : `test_concordance_deploiement` resout les extras
# que la ligne `uv sync` ci-dessus installe et exige que chacune de leurs
# distributions soit declaree ici, ou nommement dispensee.
ENV X10_IMAGE_MODULES="eccodes,cfgrib,xarray,netCDF4,pystac_client,rasterio,boto3"

# **L'IMAGE NOMME LA REVISION QUI L'A CONSTRUITE.** Sans cela, un fichier
# produit ne dit pas quel artefact l'a produit : l'empreinte de registre
# n'est pas lisible depuis le conteneur, et l'objet de l'orchestrateur qui
# la porte s'efface. L'etiquette OCI sert l'inspection du registre, la
# variable sert la chaine -- `netcdf_cf._outillage()` la reporte en
# `history`.
#
# Vide par defaut, et c'est delibere : une construction locale ne pretend
# pas nommer une revision qu'elle ne connait pas.
ARG X10_IMAGE_REVISION=""
ENV X10_IMAGE_REVISION=${X10_IMAGE_REVISION}
LABEL org.opencontainers.image.revision=${X10_IMAGE_REVISION}
LABEL org.opencontainers.image.source="https://github.com/mikix10/x10"

ENTRYPOINT ["x10"]

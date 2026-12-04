# x10-api

Les sorties NetCDF-CF de X10 servies en OGC API : EDR pour les systèmes
clients, Coverages pour une visionneuse, Records pour le catalogue.

**L'API sert, le client consomme.** C'est la phrase qui distingue ce membre
de [`x10-client`](../x10-client/README.md) : une surface HTTP exposée à des
systèmes extérieurs, pas un appelant de la chaîne.

```bash
uv sync --package x10-api --extra serve
x10-api serve <dossier des sorties> --url http://localhost:5000     --title "X10" --contact "X10 Team"     --metadata-license-name <id> --metadata-license-url <url> --catalogue
```

Le serveur est pygeoapi, configuré par `x10-api` et jamais modifié. Ce que
`x10-api` corrige autour, et pourquoi : [exposition-ogc](../../docs/exposition-ogc.md).

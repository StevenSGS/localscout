# localscout

[![CI](https://github.com/StevenSGS/localscout/actions/workflows/ci.yml/badge.svg)](https://github.com/StevenSGS/localscout/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](pyproject.toml)

**Español** · [English](README.en.md)

Búsqueda web con un modelo local y citas que se pueden comprobar.

`localscout` planifica la consulta, lanza los buscadores en paralelo, puntúa y normaliza los resultados, visita solo las fuentes elegidas y responde citando únicamente lo que se ha leído. Sin modelo disponible entrega igualmente los resultados encontrados, sin síntesis.

```console
$ localscout --no-llm --source wikipedia -n 2 "write ahead logging"
## write ahead logging

1. **Write-ahead logging - Wikipedia**
   In computer science, write-ahead logging (WAL) is a family of techniques for providing atomicity and durability (two of the ACID properties) in database systems.[1] A write ahead log is an append-only auxiliary disk-resident structure used for crash and transaction recovery. [...]
   https://en.wikipedia.org/wiki/Write-ahead_logging

2. **Algorithms for Recovery and Isolation Exploiting Semantics - Wikipedia**
   In computer science, Algorithms for Recovery and Isolation Exploiting Semantics, or ARIES, is a recovery algorithm designed to work with a no-force, steal database approach; it is used by IBM Db2, Microsoft SQL Server and many other database systems.[1] IBM Fellow Chandrasekaran Mohan is the primary inventor of the ARIES family of algorithms.[2] Three main principles lie behind ARIES: - Write-ahea [...]
   https://en.wikipedia.org/wiki/Algorithms_for_Recovery_and_Isolation_Exploiting_Semantics

Sources:
1. Write-ahead logging - Wikipedia
   https://en.wikipedia.org/wiki/Write-ahead_logging
   Wikipedia
2. Algorithms for Recovery and Isolation Exploiting Semantics - Wikipedia
   https://en.wikipedia.org/wiki/Algorithms_for_Recovery_and_Isolation_Exploiting_Semantics
   Wikipedia
```

![Búsqueda extractiva con fuentes reales](docs/screenshots/01-search.png)

## Por qué existe

Un buscador devuelve enlaces. Una respuesta con citas devuelve afirmaciones atadas a un documento concreto, y la diferencia importa cuando el texto lo escribe un modelo pequeño que alucina con facilidad.

| Etapa | Qué ocurre | Depende del modelo |
|---|---|---|
| `plan` | La pregunta se convierte en una a tres consultas cortas | Sí |
| `gather` | ddgs, Bing, Google News RSS y Wikipedia en paralelo | No |
| `rank` | Puntuación por dominio, coincidencia de términos y posición | No |
| `select` | Elección de las fuentes que se van a visitar | Sí |
| `fetch` | Descarga y extracción del cuerpo del artículo | No |
| `synthesize` | Respuesta con marcas `[n]` sobre las fuentes leídas | Sí |

Las tres etapas que no dependen del modelo funcionan siempre. Si el endpoint no responde, el planificador inventa un plan a partir de la pregunta, el ranking decide las fuentes y el resultado sale en listas, modo que el JSON marca como `extractive`.

La garantía de citas se aplica después de generar el texto: cualquier `[n]` que apunte fuera del conjunto descargado se elimina y el recorte se anota en `cited` dentro del JSON. Un modelo que escribe `[9]` con tres fuentes no puede producir una cita falsa.

## Instalación

Requiere Python 3.11 o superior.

```sh
git clone https://github.com/StevenSGS/localscout.git
cd localscout
./install.sh
```

Instala en `~/.local/bin/localscout` y `~/.local/lib/localscout/`. Acepta `--prefix` y `--uninstall`.

Dependencias opcionales, declaradas como extras:

```sh
pip install localscout          # solo stdlib, modo extractivo
pip install "localscout[full]"  # trafilatura + ddgs + rich
```

| Extra | Qué aporta | Sin él |
|---|---|---|
| `trafilatura` | Extracción del cuerpo del artículo | Texto plano de `article`, `main` o `body` |
| `ddgs` | Motor principal de DuckDuckGo | Se raspa el endpoint lite |
| `rich` | No se usa todavía; reservado para el render | Salida en texto plano |

## Uso

```sh
localscout "quien gano el mundial 2022"
localscout --fast "precio del bitcoin hoy"
localscout --no-llm -n 2 "write ahead logging"
localscout --json "estado de la fusion nuclear" | jq .answer
localscout --source bing --source wikipedia -v "kernel linux 6.12"
```

| Flag | Efecto |
|---|---|
| `--no-llm` | Fuerza el modo extractivo. No toca el endpoint |
| `--fast` | Como mucho dos fuentes, sin planificador, respuesta corta |
| `--json` | Salida legible por máquina, con plan, fuentes, uso y tiempos |
| `--source NAME` | Restringe las fuentes, repetible: `ddg`, `bing`, `gnews`, `wikipedia` |
| `-n N` | Páginas que se visitan |
| `--lang` | `auto`, `es` o `en` |
| `-v` | Progreso por stderr. Stdout queda limpio |
| `-c FILE` | Fichero de configuración alternativo |

Códigos de salida: `0` correcto, `1` fallo en ejecución, `2` error de uso o configuración, `3` sin resultados, `4` fallo del modelo cuando era necesario.

## Configuración

En `~/.config/localscout/config.toml`. El fichero es opcional: todas las claves tienen un valor por defecto funcional. `config/example.toml` documenta el conjunto completo.

| Sección | Clave | Efecto |
|---|---|---|
| `llm` | `api_base` | Base OpenAI-compatible, `http://127.0.0.1:8080/v1` por defecto |
| `llm` | `model`, `api_key`, `timeout` | Identificador, credencial y espera máxima |
| `search` | `max_sources`, `scan` | Páginas visitadas y resultados pedidos por motor |
| `search` | `max_chars`, `max_bytes`, `fetch_timeout` | Recorte por página y límites por descarga |
| `search` | `lang`, `region`, `per_host`, `workers` | Idioma, región, tope por dominio y paralelismo |
| `sources` | `enabled` | Motores activos y su orden |

Cada clave admite sobreescritura por entorno con el patrón `LOCALSCOUT_<SECCION>_<CLAVE>`, y por flag en la línea de comandos, que gana sobre todo lo demás:

```sh
LOCALSCOUT_LLM_API_BASE=http://127.0.0.1:11434/v1 \
LOCALSCOUT_LLM_MODEL=my-model \
localscout "consulta"
```

Cualquier endpoint OpenAI-compatible vale: llama.cpp, vLLM, Ollama o LM Studio. Ningún nombre de modelo viene incluido.

## Añadir una fuente

Cada módulo de `localscout/sources/` expone `search(query, n, cfg) -> list[dict]`. El registro está en `sources/__init__.py`.

```python
from . import _http
from ._record import record


def search(query: str, n: int, cfg) -> list[dict]:
    url = "https://ejemplo.org/buscar?" + _http.urlencode({"q": query})
    try:
        body = _http.fetch(url, timeout=cfg.search.fetch_timeout,
                           max_bytes=cfg.search.max_bytes)
    except _http.FetchError:
        return []
    return [record(title="...", url="...", body="...", kind="web", rank=0)]
```

Toda la red pasa por `_http.fetch`, así que los timeouts y el tope de bytes se aplican en un solo sitio. Un módulo nuevo solo necesita una línea en `REGISTRY` para entrar en el pipeline.

## Tests

```sh
python3 -m unittest discover -s tests -t tests -v
bats tests/test_cli.bats
```

Los parsers se prueban contra respuestas reales guardadas en `tests/fixtures/`: una página de resultados de Bing, una del endpoint lite de DuckDuckGo, un RSS de Google News, la respuesta de búsqueda de Wikipedia y su extracto, y un artículo completo para la extracción. La suite no abre un socket.

El modelo se sustituye por un doble que devuelve respuestas fijas, de modo que las invariantes del pipeline se comprueban sin GPU: las citas no salen del conjunto leído, un índice inventado se descarta, y una respuesta vacía o basura termina en modo extractivo.

![131 pruebas unitarias y 13 de CLI](docs/screenshots/02-tests.png)

## Compatibilidad

| Plataforma | Estado | Nota |
|---|---|---|
| Linux | Sí | Debian y Alpine probados en CI |
| macOS | Sí | Sin probar en CI |
| FreeBSD | Sí | Sin probar en CI |
| Windows | No | Solo mediante WSL |
| Termux | Sí | `trafilatura` requiere compilar lxml |

## Limitaciones

- El scraping de Bing y del endpoint lite de DuckDuckGo se rompe cuando cambian el marcado o endurecen el bloqueo. Los fixtures detectan el fallo, no lo evitan.
- Sin `ddgs` instalado, DuckDuckGo responde a menudo con una página anti-bot y esa fuente devuelve cero resultados. Bing sigue funcionando.
- Google News solo entra cuando el plan marca la consulta como noticia.
- La síntesis necesita un modelo con contexto suficiente para las fuentes recortadas. Un modelo pequeño tiende a ignorar `[n]` y el resultado se recorta, no se corrige.

## Licencia

MIT — ver [LICENSE](LICENSE).

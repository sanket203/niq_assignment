# NIQ Innovation Enablement - Object Counter Challenge

This repo shows how to apply Hexagonal Architecture to an ML-based system.

The application is a Flask API that receives an image and a confidence threshold. It detects the
objects in the image, counts the ones scoring at or above the threshold, grouped by class (e.g. `cat`,
`cup`), and returns those counts together with the running totals of every object counted so far.

Changes made to the supplied code, with the reasoning and verification for each, are listed in
[CHANGES.md](CHANGES.md).

## Architecture

The code is split into three layers:

- **domain** (`counter/domain`): business logic and models. It defines the *ports*, the interfaces
  `ObjectDetector`, `ObjectCountRepo` and `DebugImageWriter`, and does not depend on any external
  service or library such as Pillow.
- **adapters** (`counter/adapters`): implementations of the ports that talk to external services,
  translating between domain objects and each service's format.
  - Object detectors: `TFSObjectDetector` (TensorFlow Serving) and `FakeObjectDetector`.
  - Count repositories: `CountPostgresRepo` (PostgreSQL), `CountMongoDBRepo` (MongoDB) and `CountInMemoryRepo`.
  - Debug images: `PillowDebugImageWriter`, used only in debug mode.
- **entrypoints** (`counter/entrypoints`): the Flask API (`webapp.py`) and a command-line runner
  (`main.py`). They receive requests, call the domain, and return responses.

`counter/config.py` is the only module that knows the concrete adapters. The object detector and the
count repository are chosen independently, through `OBJECT_DETECTOR` and `COUNT_REPO`, and debug mode
is turned on or off with `DEBUG`. `ENV` is a shortcut that sets defaults for all three:

| `ENV`           | `OBJECT_DETECTOR` default         | `COUNT_REPO` default           | `DEBUG` default | External services needed |
|-----------------|-----------------------------------|--------------------------------|-----------------|--------------------------|
| `dev` (default) | `fake` (`FakeObjectDetector`)     | `memory` (`CountInMemoryRepo`) | `true`          | None                     |
| `prod`          | `tfs` (`TFSObjectDetector`)       | `mongo` (`CountMongoDBRepo`)   | `false`         | TensorFlow Serving, MongoDB |

An explicit value overrides the `ENV` default. For example, `ENV=prod COUNT_REPO=memory` uses the real
model without MongoDB, `ENV=prod COUNT_REPO=postgres` stores the totals in PostgreSQL, and
`ENV=prod DEBUG=true` writes debug images while using the real model. Unknown values
stop the application at startup with a message listing the valid ones.

The model is **SSD MobileNet v2 trained on COCO** (`ssd_mobilenet_v2_coco_2018_03_29`) from the
[TensorFlow 1 Detection Model Zoo](https://github.com/tensorflow/models/blob/master/research/object_detection/g3doc/tf1_detection_zoo.md).
Class IDs are mapped to names using `counter/adapters/mscoco_label_map.json`.

## Prerequisites

- **Python 3.10 or newer**
- **GNU Make** and a **bash** shell (on Windows, use WSL or Git Bash)
- **Docker**, only needed to run against the real services (`ENV=prod`)
- **curl**, to download the model and call the API

To run the whole application with the real model, **Docker with Compose is enough**: no Python, Make
or bash needed, so this also works on Windows without WSL. See
[Running everything in Docker](#running-everything-in-docker).

## Quick start

All tasks are run through the `Makefile`. Run `make help` to list them.

```bash
make test        # create the virtualenv, install dependencies, run the unit tests
make run         # start the API on http://localhost:5000 using fakes (no Docker needed)
```

In another terminal:

```bash
make call IMAGE=resources/images/cat.jpg THRESHOLD=0.9
```

## Running everything in Docker

`compose.yaml` runs the API with the real model, MongoDB and PostgreSQL:

```bash
docker compose up -d --build --wait     # or: make up
curl -F "threshold=0.9" -F "file=@resources/images/cat.jpg" http://localhost:8080/object-count
docker compose down                     # or: make down
```

The first start downloads the model (180 MB, over HTTPS, checksum verified) into a Docker volume and
takes about a minute; later starts reuse it. `make call PORT=8080 ...` also works against it.

| Service | What it runs |
|---|---|
| `api` | The API, built from the `Dockerfile` and served by gunicorn (2 workers × 4 threads), as an unprivileged user. Published on **127.0.0.1:8080** only. |
| `model` | Downloads the model into the `model` volume if it is missing, then exits. |
| `tfserving` | `tensorflow/serving:2.21.0` with the model. Reported healthy only once the model has answered a prediction (`scripts/tfserving-healthcheck.sh`), so the first real request does not hit a cold model. |
| `mongo` | `mongo:9.0`, data in the `mongo-data` volume. |
| `postgres` | `postgres:17`, table created from `db/postgres/`, data in the `postgres-data` volume. |

Only the API is published. TF Serving and the databases are reachable from the `api` container
only, so the stack does not clash with services already running on this machine, including the
development services started by `make services`. The API starts once TF Serving and both databases
report healthy. The model volume (`object-counter-model`) is shared with `make services`, so it is
downloaded once.

Settings, from the shell or a `.env` file next to `compose.yaml`:

```bash
COUNT_REPO=postgres docker compose up -d --wait   # store totals in PostgreSQL (default: mongo)
API_PORT=9000 docker compose up -d --wait         # publish the API on another port (default: 8080)
DEBUG=true docker compose up -d --wait            # write debug images inside the api container
```

`MAX_UPLOAD_MB` and `TFS_TIMEOUT` are passed through as well. Stored totals survive
`docker compose down`; `docker compose down -v` deletes them and the downloaded model.

The `tensorflow/serving` image is published for amd64 (Intel) only. On Apple Silicon, Docker runs it
under emulation; this has not been tested.

## Running with the real model and database

To work on the code against the real services, run the services in Docker and the API from your
checkout, so a change only needs a restart, not an image rebuild:

```bash
make services    # start TF Serving, MongoDB and PostgreSQL (first run downloads the model)
make run-prod    # start the API with ENV=prod, storing totals in MongoDB
make call IMAGE=resources/images/boy.jpg THRESHOLD=0.9   # in another terminal
make services-down   # stop the services when done; stored totals are kept
```

To store the totals in PostgreSQL instead of MongoDB, start the API with:

```bash
make run-prod COUNT_REPO=postgres
```

`make services` starts the `tfserving`, `mongo` and `postgres` services of `compose.yaml`, with
`compose.dev.yaml` publishing them on 127.0.0.1:

| Service | Host port | Notes |
|---|---|---|
| TF Serving | `TFS_PORT`, default 8501 | Ready once the model has answered a first prediction. |
| MongoDB | `MONGO_PORT`, default 27017 | |
| PostgreSQL | `POSTGRES_PORT`, default **5433** | Not 5432, to avoid clashing with a locally installed PostgreSQL. The `object_counts` table is created on first start. |

They run as a separate Compose project (`object-counter-dev`), so their containers and stored totals
are independent of `make up`, and both can run at the same time. The make target returns once all three
are ready. Running it again is safe. Stored totals are kept in Docker volumes until
`make services-reset`.

## Tests

```bash
make test               # unit tests; no external services needed
make test-integration   # starts PostgreSQL and MongoDB in Docker and runs the integration tests against them
```

Integration tests are marked `@pytest.mark.integration`. They read the database from
`POSTGRES_TEST_DSN` and are skipped when it is not set. Each test creates and drops its own temporary
schema, so they never touch the application's data.

## Make targets

| Target | Description |
|---|---|
| `make install` | Create `.venv` and install `requirements.txt`. Re-runs only when `requirements.txt` changes. |
| `make test` | Run the unit tests. |
| `make test-integration` | Start PostgreSQL and MongoDB and run the integration tests against them. |
| `make run` | Run the API with fakes (`ENV=dev`). |
| `make run-prod` | Run the API against TensorFlow Serving, storing totals in `COUNT_REPO` (`mongo` or `postgres`). |
| `make call` | Send `IMAGE` with `THRESHOLD` to `ENDPOINT` (`object-count` or `predictions`) of the running API. |
| `make up` / `make down` | Start / stop the whole stack in Docker (`compose.yaml`); API on port 8080. |
| `make services` / `make services-up` | Start TensorFlow Serving, MongoDB and PostgreSQL in Docker (`compose.yaml` + `compose.dev.yaml`), published on 127.0.0.1. |
| `make services-down` | Stop all three; stored totals are kept. |
| `make services-reset` | Stop all three and delete their stored totals. |
| `make tfserving-up` / `make tfserving-down` | Start / stop only TensorFlow Serving. |
| `make mongo-up` / `make mongo-down` | Start / stop only MongoDB. |
| `make postgres-up` / `make postgres-down` | Start / stop only PostgreSQL. |
| `make clean` | Remove caches and debug images (`tmp/debug`). |
| `make clean-all` | `clean`, plus remove the virtualenv and `tmp/model` (left by earlier versions, which downloaded the model there). |

### Configuration

Make variables can be overridden on the command line, e.g. `make run PORT=8000` or
`make install PYTHON=/usr/local/bin/python3.11`.

| Variable | Default | Used by |
|---|---|---|
| `PYTHON` | First Python ≥ 3.10 found on `PATH` | `install` |
| `IMAGE` | `resources/images/boy.jpg` | `call` |
| `THRESHOLD` | `0.9` | `call` |
| `ENDPOINT` | `object-count` | `call` |
| `HOST` / `PORT` | `localhost` / `5000` | `call` |
| `TFS_PORT` | `8501` | `services`, `tfserving-up`, `run-prod` |
| `MONGO_PORT` | `27017` | `services`, `mongo-up`, `run-prod`, `test-integration` |
| `POSTGRES_PORT` | `5433` | `services`, `postgres-up`, `run-prod`, `test-integration` |
| `POSTGRES_PASSWORD` | `counter` (local containers only; user and database are `counter`) | `services`, `postgres-up`, `up` |
| `POSTGRES_DSN` | Built from `POSTGRES_PASSWORD` and `POSTGRES_PORT` | `run-prod`, `test-integration` |
| `COUNT_REPO` | `mongo` | `run-prod`, `up` |
| `API_PORT` | `5000` for `run`/`run-prod`, `8080` for `up` | `run`, `run-prod`, `up` |

The application itself reads these environment variables (see `counter/config.py`):

| Variable | Default |
|---|---|
| `ENV` | `dev` (`dev` or `prod`, case-insensitive) |
| `OBJECT_DETECTOR` | From `ENV` (`fake` or `tfs`) |
| `COUNT_REPO` | From `ENV` (`memory`, `mongo` or `postgres`) |
| `DEBUG` | From `ENV`: on in `dev`, off in `prod` (`true`/`false`; also `1`/`0`, `on`/`off`, `yes`/`no`) |
| `TFS_HOST` / `TFS_PORT` | `localhost` / `8501` |
| `MODEL_NAME` | `ssd_mobilenet_v2` |
| `TFS_TIMEOUT` | `10` seconds to connect to TF Serving and, separately, to wait for its answer |
| `MONGO_HOST` / `MONGO_PORT` / `MONGO_DB` | `localhost` / `27017` / `prod_counter` |
| `POSTGRES_DSN` | None. Required when `COUNT_REPO=postgres`, e.g. `postgresql://user:password@host:5432/counter` |
| `API_HOST` / `API_PORT` | `127.0.0.1` / `5000`: the API is reachable only from this machine. Set `API_HOST=0.0.0.0` to expose it, e.g. inside a container. |
| `MAX_UPLOAD_MB` | `10`: larger requests get `413` |
| `FLASK_DEBUG` | Off. `1` turns on Flask's interactive debugger. Never on a server others can reach: it lets them run code on it. |

The application has no built-in database password. Outside the local Docker setup, pass
`POSTGRES_DSN` from your secret store.

## API

Both endpoints take the same multipart form fields:

| Field | Required | Description |
|---|---|---|
| `file` | yes | The image to analyse, in any format Pillow reads (JPEG, PNG, ...). Greyscale, palette, CMYK and 16-bit images are converted to RGB, and transparent areas become white. |
| `threshold` | no | Minimum confidence score, between 0 and 1 inclusive. Defaults to `0.5`. Predictions scoring at or above it are kept. |

Invalid requests get a `400` with a JSON error, for example:

```json
{"error": "threshold must be between 0 and 1, got '1.5'"}
```

A request is invalid when `file` is missing, is not an image, or declares more than about 89 million
pixels (Pillow's decompression-bomb limit), or when `threshold` is not a number between 0 and 1. Other errors, also as JSON:

| Status | When |
|---|---|
| `413` | The request is larger than `MAX_UPLOAD_MB` (10 MB by default). |
| `502` | The model failed: TF Serving is unreachable, did not answer within `TFS_TIMEOUT`, or returned an error. The client gets a generic message; the details are in the server log. |

### `POST /object-count`

Counts the objects in the image per class and adds them to the stored totals.

Example:

```bash
curl -F "threshold=0.9" -F "file=@resources/images/cat.jpg" http://localhost:5000/object-count
```

Response in `dev` mode (the fake detector always returns one cat):

```json
{
  "current_objects": [{"count": 1, "object_class": "cat"}],
  "total_objects": [{"count": 1, "object_class": "cat"}]
}
```

`current_objects` holds the counts for this image; `total_objects` holds the running totals across all
requests, kept in the configured count repository.

### `POST /predictions`

Returns every object detected in the image with its class, confidence score and bounding box. It does
not change the stored totals.

Example:

```bash
curl -F "threshold=0.9" -F "file=@resources/images/cat.jpg" http://localhost:5000/predictions
# or: make call ENDPOINT=predictions IMAGE=resources/images/cat.jpg
```

Response in `dev` mode:

```json
{
  "predictions": [
    {
      "class_name": "cat",
      "score": 0.999190748,
      "box": {"xmin": 0.367288858, "ymin": 0.278333426, "xmax": 0.735821366, "ymax": 0.6988855}
    }
  ]
}
```

Box coordinates are fractions of the image width (`x`) and height (`y`), from 0 to 1, with the origin
at the top-left corner. An empty `predictions` list means nothing reached the threshold.

## Command-line runner

The detection can also be run without the API:

```bash
.venv/bin/python -m counter.entrypoints.main resources/images/cat.jpg 0.9
```

It uses the same configuration as the API (`ENV`, `OBJECT_DETECTOR`, `COUNT_REPO`, ...) and applies the same
checks: the threshold must be a number between 0 and 1 and the file must be a readable image. Invalid
arguments exit with status 2 and a usage message; invalid configuration, or a model that cannot be
reached or fails, exits with status 1 and a one-line message. Run it with
`--help` to see the arguments.

## Debug images

In debug mode, every request writes two annotated copies of the image to `tmp/debug/` (relative to
the folder the app runs from): all predictions, and the predictions over the threshold. Debug mode is
**on by default in `dev` and off in `prod`**, because it writes users' images to disk. Override it with
`DEBUG`:

```bash
make run DEBUG=false                       # dev without debug images
make run-prod DEBUG=true                   # real model, with debug images
ENV=prod DEBUG=true .venv/bin/python -m counter.entrypoints.main resources/images/cat.jpg 0.9
```

Each request overwrites the previous request's images. `make clean` removes them.

## Troubleshooting

- **`Python >= 3.10 not found`**: install a newer Python or pass `PYTHON=/path/to/python` to `make install`.
- **Connection errors on Windows**: replace `localhost` with `127.0.0.1`, e.g. `make call HOST=127.0.0.1`.
- **Port already in use**: change it, e.g. `make services TFS_PORT=8502` and then `make run-prod TFS_PORT=8502`.
  Containers from older versions of this Makefile (`tfserving`, `test-mongo`, `counter-postgres`) hold
  the default ports; stop them with `docker stop tfserving test-mongo counter-postgres`.
  The same works for `MONGO_PORT` and `POSTGRES_PORT`. For the API itself, set `API_PORT` (and `PORT` for
  `make call`), e.g. `make run API_PORT=5055` and `make call PORT=5055`. On macOS, port 5000 is often taken
  by AirPlay Receiver.
- **Database schema**: the table is created only when the PostgreSQL container starts with an empty data
  volume. After changing `db/postgres/`, run `make services-reset` (or `docker compose down -v` for
  `make up`), or apply the SQL to the existing database yourself.

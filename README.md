# NIQ Innovation Enablement - Object Counter Challenge

This repo shows how to apply Hexagonal Architecture to an ML-based system.

The application is a Flask API that receives an image and a confidence threshold. It detects the
objects in the image, counts the ones scoring at or above the threshold, grouped by class (e.g. `cat`,
`cup`), and returns those counts together with the running totals of every object counted so far.

Changes made to the supplied code, with the reasoning and verification for each, are listed in
[CHANGES.md](CHANGES.md).

## Assignment tasks

| # | Task | Where to find it |
|---|---|---|
| 1 | Endpoint returning the predictions over the threshold | `POST /predictions` ([API](#post-predictions)); [CHANGES.md #4](CHANGES.md#4-post-predictions-endpoint-and-request-validation) |
| 2 | `ObjectCountRepo` adapter for a relational database | `CountPostgresRepo` (PostgreSQL); [CHANGES.md #5](CHANGES.md#5-postgresql-adapter-for-objectcountrepo) |
| 3 | Code review and proposed improvements | [docs/REVIEW.md](docs/REVIEW.md) |
| 4 | Improvements implemented | [CHANGES.md](CHANGES.md): every entry marked task 4 (setup, security, bug fixes, performance, logging) |
| 5 | Project setup for several internally trained, non-public models | [docs/TASK5_PROPOSAL.md](docs/TASK5_PROPOSAL.md) (changes to this repository) and [docs/Model Platform HLD.pdf](docs/Model%20Platform%20HLD.pdf) (high-level design of the platform around it) |
| 6a | Integration and end-to-end tests | `make test-integration` and `make test-e2e` ([steps 4 and 5](#4-run-the-integration-tests)); [CHANGES.md #15 and #17](CHANGES.md#17-end-to-end-tests-through-the-api) |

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

| To... | You need |
|---|---|
| Run the whole application with the real model | **Docker** with Compose |
| Develop and run the tests | **Python 3.10 or newer**, and Docker for the real model and the databases |
| Run the tasks below | **GNU Make** (included with macOS and most Linux distributions), and **curl** for `make call` |

There are two ways to run it:

- [Everything in Docker](#running-everything-in-docker): one command, the real model, nothing to install
  but Docker.
- [Locally, for development](#developing-locally): the API runs from your checkout, so a change only needs a
  restart. The model and the databases run in Docker.

## Tasks

Every task is a `make` target; `make` on its own lists them. Each target runs one or two plain
commands, shown below, so they also work without Make. On Windows, use `.venv\Scripts\` instead of
`.venv/bin/`, and set a variable with `set NAME=value` (cmd) or `$env:NAME="value"` (PowerShell) instead
of `NAME=value` before a command.

| Target | What it does | Runs |
|---|---|---|
| `make up` | Build and start the whole stack; API on http://localhost:8080 | `docker compose up -d --build --wait` |
| `make down` | Stop it (keeps the model and the stored totals) | `docker compose down` |
| `make install` | Create `.venv` and install the dependencies | `python3 -m venv .venv` and `.venv/bin/pip install -r requirements.txt` |
| `make test` | Unit tests, no services needed | `.venv/bin/pytest` |
| `make run` | API on http://localhost:5000 with a fake detector and in-memory totals | `.venv/bin/python -m counter.entrypoints.webapp` |
| `make services` | Start TF Serving, MongoDB and PostgreSQL for development | `docker compose -f compose.dev.yaml up -d --wait` |
| `make run-prod` | API with the real model, totals in MongoDB (`COUNT_REPO=postgres` for PostgreSQL) | `ENV=prod POSTGRES_DSN=postgresql://counter:counter@localhost:5433/counter .venv/bin/python -m counter.entrypoints.webapp` |
| `make services-down` | Stop the development services (keeps their stored totals) | `docker compose -f compose.dev.yaml down` |
| `make services-reset` | Stop them and delete their stored totals | `docker compose -f compose.dev.yaml down -v` |
| `make test-integration` | Start MongoDB and PostgreSQL, run the integration tests | `docker compose -f compose.dev.yaml up -d --wait mongo postgres` and `.venv/bin/pytest -m integration` |
| `make coverage` | Start MongoDB and PostgreSQL, run the unit and integration tests with line coverage; HTML report in `htmlcov/` | `docker compose -f compose.dev.yaml up -d --wait mongo postgres`, `.venv/bin/coverage run -m pytest -m "not e2e"`, `.venv/bin/coverage report` and `.venv/bin/coverage html` |
| `make test-e2e` | Start the whole stack, run the end-to-end tests through the API | `docker compose up -d --build --wait` and `.venv/bin/pytest -m e2e` |
| `make call` | Send an image to a running API | `curl -F "threshold=0.9" -F "file=@resources/images/cat.jpg" http://localhost:5000/object-count` |
| `make clean` | Remove caches, debug images and coverage data | `rm -rf .pytest_cache tmp/debug .coverage htmlcov` and the `__pycache__` folders |

Settings go after the target and reach both Docker Compose and the application, for example
`make up COUNT_REPO=postgres`, `make services TFS_PORT=8502` or `make run-prod DEBUG=true`. `make call`
takes `URL` (default `http://localhost:5000`), `ENDPOINT` (`object-count` or `predictions`), `IMAGE`
and `THRESHOLD`.

## Running everything in Docker

`compose.yaml` runs the API with the real model, MongoDB and PostgreSQL:

```bash
make up
make call URL=http://localhost:8080
make down
```

The first start downloads the model (180 MB, over HTTPS, checksum verified) into a Docker volume and
takes about a minute; later starts reuse it.

| Service | What it runs |
|---|---|
| `api` | The API, built from the `Dockerfile` and served by gunicorn (2 workers × 4 threads), as an unprivileged user. Published on **127.0.0.1:8080** only. |
| `model` | Downloads the model into the `model` volume if it is missing, then exits. |
| `tfserving` | `tensorflow/serving:2.21.0` with the model. Reported healthy only once the model has answered a prediction (`scripts/tfserving-healthcheck.sh`), so the first real request does not hit a cold model. |
| `mongo` | `mongo:9.0`, data in the `mongo-data` volume. |
| `postgres` | `postgres:17`, table created from `db/postgres/`, data in the `postgres-data` volume. |

Only the API is published. TF Serving and the databases are reachable from the `api` container
only, so the stack does not clash with services already running on this machine, including the
[development services](#3-run-against-the-real-model-and-databases). The API starts once TF Serving and
both databases report healthy. The model volume (`object-counter-model`) is shared with the development
services, so it is downloaded once.

Settings, after the target or from the shell or a `.env` file next to `compose.yaml`:

```bash
make up COUNT_REPO=postgres   # store totals in PostgreSQL (default: mongo)
make up API_PORT=9000         # publish the API on another port (default: 8080)
make up DEBUG=true            # write debug images inside the api container
```

`MAX_UPLOAD_MB`, `TFS_TIMEOUT` and `LOG_LEVEL` are passed through as well. Stored totals survive `make down`;
`docker compose down -v` deletes them and the downloaded model.

The `tensorflow/serving` image is published for amd64 (Intel) only. On Apple Silicon, Docker runs it
under emulation; this has not been tested.

## Developing locally

All commands run from the repository root.

### 1. Set up Python and run the unit tests

```bash
make test
```

This creates `.venv` with the first Python 3.10 or newer it finds (`make install PYTHON=/path/to/python`
to choose one), installs the dependencies, and runs the unit tests. They need no external services:
the detector and the database are replaced by fakes.

### 2. Run the API with fakes

```bash
make run
```

This starts the API on http://localhost:5000 with `ENV=dev`: a fake detector that always finds one cat,
and totals kept in memory. No Docker needed. In another terminal:

```bash
make call                         # POST /object-count
make call ENDPOINT=predictions    # POST /predictions
```

On macOS, port 5000 is often taken by AirPlay Receiver; use `make run API_PORT=5055` and
`make call URL=http://localhost:5055`. Stop the API with Ctrl+C.

### 3. Run against the real model and databases

Start TF Serving, MongoDB and PostgreSQL in Docker. The first start downloads the model (180 MB) and
takes about half a minute; the command returns once all three are ready:

```bash
make services
```

Then start the API with the real model, storing the totals in MongoDB or PostgreSQL:

```bash
make run-prod                       # totals in MongoDB
make run-prod COUNT_REPO=postgres   # totals in PostgreSQL
```

Stop the services when you are done:

```bash
make services-down    # keep the stored totals
make services-reset   # delete them too
```

`compose.dev.yaml` runs the `tfserving`, `mongo` and `postgres` services defined in `compose.yaml`,
published on 127.0.0.1 only:

| Service | Host port | Notes |
|---|---|---|
| TF Serving | `TFS_PORT`, default 8501 | Ready once the model has answered a first prediction. |
| MongoDB | `MONGO_PORT`, default 27017 | |
| PostgreSQL | `POSTGRES_PORT`, default **5433** | Not 5432, to avoid clashing with a locally installed PostgreSQL. User, password and database are all `counter` (local only). The `object_counts` table is created on first start. |

They run as a separate Compose project (`object-counter-dev`), so their containers and stored totals
are independent of the full stack, and both can run at the same time.

### 4. Run the integration tests

```bash
make test-integration
```

This starts MongoDB and PostgreSQL if they are not running, then tests the MongoDB and PostgreSQL
adapters against them, including concurrent updates. Each test uses its own temporary database or
schema, so they never touch stored totals. If a database cannot be reached, the tests fail with the
command that starts it. To use other servers, run `.venv/bin/pytest -m integration` with
`POSTGRES_TEST_DSN`, `MONGO_TEST_HOST` and `MONGO_TEST_PORT` set.

### 5. Run the end-to-end tests

```bash
make test-e2e                       # totals in MongoDB
make test-e2e COUNT_REPO=postgres   # totals in PostgreSQL
```

This starts the whole stack in Docker (as `make up`) and sends the images in `resources/images` through
the API to the real model and the database: the counts each image should give, totals growing by
exactly those counts, `/predictions` leaving the totals alone, threshold filtering, and the `400`
answers to invalid requests. Totals are kept between runs, so the tests check how much they grow, not
their values. To test another deployment, run `.venv/bin/pytest -m e2e` with `E2E_BASE_URL` set
(default `http://localhost:8080`).

### Test coverage

```bash
make coverage
```

This runs the unit and integration tests (steps 3 and 4) under coverage.py and reports which lines of
`counter/` they never ran, then writes an HTML report to `htmlcov/index.html`. The settings are in
`.coveragerc`. Two kinds of line are left out because they never run by design: the abstract methods
of the ports (`raise NotImplementedError`) and the `if __name__ == '__main__':` guards. The
end-to-end tests are not included, because they call the API inside Docker, where coverage cannot see
it. At the time of writing every line is covered.

### Cleaning up

```bash
make clean              # caches, debug images and coverage data
make services-reset     # development services and their totals
docker compose down -v  # full stack, its totals and the downloaded model
rm -rf .venv            # the virtualenv
```

## Configuration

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
| `LOG_LEVEL` | `INFO` (`DEBUG`, `INFO`, `WARNING` or `ERROR`). Logs go to stderr as `time LEVEL logger: message`; at start-up the API logs the adapters it chose (never hosts, DSNs or passwords). `DEBUG` adds a line per TF Serving call (URL, latency, detection count) and per threshold filter. |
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
make run DEBUG=false                 # dev without debug images
make run-prod DEBUG=true             # real model, with debug images
ENV=prod DEBUG=true .venv/bin/python -m counter.entrypoints.main resources/images/cat.jpg 0.9
```

Each request overwrites the previous request's images. `make clean` removes them.

## Troubleshooting

- **Python too old**: the project needs Python 3.10 or newer. `make install` picks the newest one on
  `PATH`; to choose another, run `rm -rf .venv` and then `make install PYTHON=/path/to/python3.11`.
- **Connection errors on Windows**: replace `localhost` with `127.0.0.1` in the URLs.
- **Port already in use**: choose other host ports and pass the same ones to every target, e.g.
  `make services TFS_PORT=8502`, then `make run-prod TFS_PORT=8502`. The same works for `MONGO_PORT`
  and `POSTGRES_PORT` (the Makefile builds `POSTGRES_DSN` from it). For the API, set `API_PORT`. On
  macOS, port 5000 is often taken by AirPlay Receiver.
  Containers from older versions of this project (`tfserving`, `test-mongo`, `counter-postgres`) hold
  the default ports; stop them with `docker stop tfserving test-mongo counter-postgres`.
- **Database schema**: the table is created only when the PostgreSQL container starts with an empty data
  volume. After changing `db/postgres/`, recreate it with `make services-reset` and `make services`
  (or `docker compose down -v` for the full stack), or apply the SQL to the existing database yourself.

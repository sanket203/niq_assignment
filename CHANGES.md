# Changes

What was changed in the supplied code, why, and how each change was verified.
Newest entries first. The baseline is the original `object-counter-main.zip`.

## Overview

| # | Change | Assignment task | Commit |
|---|---|---|---|
| 20 | [Test coverage: `make coverage`, in-memory repository tests](#20-test-coverage-make-coverage-in-memory-repository-tests) | 4 (tests, setup) | — |
| 19 | [Unreadable TF Serving detections give 502, not 500](#19-unreadable-tf-serving-detections-give-502-not-500) | 4 (bug fix) | `6fd8b08` |
| 18 | [Logging instead of print](#18-logging-instead-of-print) | 4 (improvement) | `f04d142` |
| 17 | [End-to-end tests through the API](#17-end-to-end-tests-through-the-api) | 6a | `b7dc060` |
| 16 | [Thin Makefile over Compose](#16-thin-makefile-over-compose) | 4 (setup) | `23dd548` |
| 15 | [Standalone `compose.dev.yaml`; `pytest` runs the unit tests by default](#15-standalone-composedevyaml-pytest-runs-the-unit-tests-by-default) | 4 (setup, tests, documentation) | `23dd548` |
| 14 | [`make services` runs on Compose; TF Serving warm-up](#14-make-services-runs-on-compose-tf-serving-warm-up) | 4 (setup) | `4851975` |
| 13 | [Docker Compose for the whole stack; verified model download](#13-docker-compose-for-the-whole-stack-verified-model-download) | 4 (setup, security) | `e4b87ac` |
| 12 | [Accept any image mode; 20× faster pixel conversion](#12-accept-any-image-mode-20-faster-pixel-conversion) | 4 (bug fix, performance) | `4cd3752` |
| 11 | [API security: local bind, no debugger, upload limit, TF Serving timeout](#11-api-security-local-bind-no-debugger-upload-limit-tf-serving-timeout) | 4 (improvement) | `1380043` |
| 10 | [Debug mode: on in dev, off in prod](#10-debug-mode-on-in-dev-off-in-prod) | 4 (improvement) | `1c650a3` |
| 9 | [MongoDB: one round trip per update](#9-mongodb-one-round-trip-per-update) | 4 (improvement) | `a609070` |
| 8 | [MongoDB: reuse one client, one document per class](#8-mongodb-reuse-one-client-one-document-per-class) | 4 (improvement) | `919b55f` |
| 7 | [Docstrings for every class and function](#7-docstrings-for-every-class-and-function) | 3, 4 (readability) | `c32ad19` |
| 6 | [Validate command-line runner input](#6-validate-command-line-runner-input) | 4 (improvement) | `b08e7be` |
| 5 | [PostgreSQL adapter for `ObjectCountRepo`](#5-postgresql-adapter-for-objectcountrepo) | 2 | `0013eee` |
| 4 | [`POST /predictions` endpoint and request validation](#4-post-predictions-endpoint-and-request-validation) | 1, and 4 (validation) | `c922b7b` |
| 3 | [Choose the object detector and the count repository independently](#3-choose-the-object-detector-and-the-count-repository-independently) | 4 (improvement) | `ccb1038` |
| 2 | [Fix crash when a port is set through the environment](#2-fix-crash-when-a-port-is-set-through-the-environment) | 4 (improvement) | `fda66b2` |
| 1 | [Automated setup: Makefile and README](#1-automated-setup-makefile-and-readme) | 4 (improvement) | `b71e018` |

---

## 20. Test coverage: `make coverage`, in-memory repository tests

**Problem.** Test coverage could not be measured from a fresh setup. coverage.py was installed in one
developer's virtualenv only, and nothing said how to run it. Measured by hand, the unit and integration
tests covered 98% of `counter/`. Two of the 8 missing lines were real gaps, both in `CountInMemoryRepo`,
the default repository in dev: reading only some classes, and adding to a class that already has a total.
No test counted the same class twice in memory, because each web app test starts a fresh app. The
other six never run by design: the abstract methods of the ports and the `python -m` guards.

**Change.**
- **`tests/adapters/test_count_in_memory_repo.py`** (new, 7 tests):
  - it starts empty;
  - new classes are stored, and counts are added to existing totals;
  - an empty update changes nothing;
  - reads can be limited to some classes;
  - each repository has its own totals;
  - an unknown class reads as `None`.
- **`make coverage`** starts MongoDB and PostgreSQL, runs the unit and integration tests under
  coverage.py, prints the lines never run and writes an HTML report to `htmlcov/`. `make clean`
  removes the report.
- **`.coveragerc`** (new): measures `counter/` and excludes the two kinds of line that never run by
  design.
- **`requirements.txt`** pins `coverage==7.18.0`. **`.gitignore`** ignores `.coverage` and `htmlcov/`.
- **README**: a Make targets row and a "Test coverage" section.

**Decisions.**
- **The unknown-class test records current behaviour, not a fix.** The in-memory repository answers
  `None` for an unknown class, while MongoDB and PostgreSQL leave it out. This test pins that
  difference so a later fix that aligns the adapters has to change it deliberately.
- **Unit and integration tests together.** The PostgreSQL adapter is only exercised against a real
  server, so a unit-only figure (96%) would report it as untested. The end-to-end tests are left out:
  they reach the code inside the api container, where coverage cannot measure it.
- **Exclusions are by pattern, not `# pragma: no cover`,** so the source stays unchanged and the list
  of what is excluded is in one file.
- **No minimum enforced** (`fail_under`). The report is for reading; a threshold can be added once a
  CI pipeline exists.

**Verification.**
- `make coverage`: 179 passed, 474 statements, **100%** covered.
- **The new tests can fail:** making `update_values` overwrite the total instead of adding to it makes
  `test_counts_are_added_to_existing_totals` fail.

**Files.** `tests/adapters/test_count_in_memory_repo.py` (new), `.coveragerc` (new), `Makefile`,
`requirements.txt`, `.gitignore`, `README.md`

---

## 19. Unreadable TF Serving detections give 502, not 500

**Problem.** Change 11 made `TFSObjectDetector` raise `ObjectDetectorError` for a timeout, an
unreachable server, an error status or a reply without `predictions`, so the API answers `502`. But the
detections inside the reply were parsed after that error handling. A reply whose detections could not
be read (a missing `num_detections` or `detection_scores`, a class id the COCO label map does not know,
fewer detections than announced, a box with too few coordinates) raised a bare `TypeError`, `KeyError`
or `IndexError`, and the API answered a generic `500`. Found during the review: with class id 999 in
the reply, `POST /predictions` returned `500`.

**Change.** `predict()` parses the detections inside its own error handling. Any of those errors now
raises `ObjectDetectorError("TF Serving sent detections that cannot be read: ...")`: the API answers
`502` with its generic message and logs the reason, and the CLI exits with status 1, as for every other
model failure. The docstring lists the new case.

**Verification.**
- `tests/adapters/test_tfs_object_detector.py`: 5 new cases (no `num_detections`, no
  `detection_scores`, unknown class id, fewer detections than announced, short box) each raise
  `ObjectDetectorError`. All 5 fail against the previous code.
- Through the Flask test client with the reply replaced: class id 999 gives `502` and one `ERROR` log
  line naming `KeyError(999.0)`.
- `pytest`: 162 passed.

**Files.** `counter/adapters/object_detector.py`, `tests/adapters/test_tfs_object_detector.py`

---

## 18. Logging instead of print

**Problem.** The code reported what it did with `print`. `TFSObjectDetector` printed the TF Serving
URL and then the whole list of predictions on every request, to stdout, with no level, time or
source, and no way to turn it down. The CLI printed its errors with `print(..., file=sys.stderr)`.
The web app logged detector failures through `app.logger`, which wrote in Flask's own format.
Nothing logged which adapters the API had chosen at start-up.

**Change.**
- **`counter/logs.py`** (new): `configure_logging()` sends every record to stderr as
  `time LEVEL logger: message`, at the level in **`LOG_LEVEL`** (`DEBUG`, `INFO`, `WARNING`, `ERROR`;
  default `INFO`). Calling it twice adds no second handler. An unknown level is a configuration error,
  like an unknown `ENV`.
- Every module logs through `logging.getLogger(<module>)`:
  - `TFSObjectDetector`: at `DEBUG`, the image size and URL before the call, then the latency and the
    detection count. The three `print`s are gone.
  - `FindDetectedObjects`: at `DEBUG`, how many predictions passed the threshold.
  - `PillowDebugImageWriter`: at `DEBUG`, each debug image saved.
  - Web app: `create_app()` sets up logging first, so Flask's and werkzeug's request lines use the same
    format. It logs one `INFO` line naming the chosen adapters (from the new `config.describe()`) and
    logs detector failures at `ERROR` through its own logger.
  - CLI: errors are logged at `ERROR`. The count result is the program's output, so it still goes to
    stdout, through `sys.stdout.write`.
- **`compose.yaml`** passes `LOG_LEVEL` to the api container. The README documents it.

**Decisions.**
- **No `print` anywhere in `counter/`.** `tests/test_logs.py` parses every module and fails on any
  `print(` call, so new ones cannot come back unnoticed.
- **Per-request detail stays at `DEBUG`.** At the default `INFO` a request adds nothing beyond the
  access log; gunicorn already writes one line per request.
- **No image data or credentials in logs.** The detector logs the image size, never its pixels, and no
  longer dumps the predictions. `config.describe()` gives only adapter names, never hosts, DSNs or
  passwords. A test covers it with a DSN that contains a password.
- **The handler looks up `sys.stderr` when it writes,** not when it is created. Redirections and
  pytest's capture still see the output.
- **Logger names are fixed in the entrypoints.** Under `python -m` the module name is `__main__`, so
  the CLI and the web app name their loggers `counter.entrypoints.main` and `counter.entrypoints.webapp`.
- **An invalid `LOG_LEVEL` still gets reported.** The handler is installed before the level is
  checked.
- **Not done: gunicorn's own lines** (worker start and stop, the access log) keep gunicorn's format.
  Giving them the same format needs a `--logconfig` file; not worth it for this service.

**Verification.**
- `pytest`: 157 passed. There are 15 new or updated tests: `tests/test_logs.py` (8), `config.describe()`
  (2), webapp start-up line and detector-failure log (2), TF Serving debug lines (1), and CLI invalid
  `LOG_LEVEL` and `DEBUG` output (2). The CLI error tests now expect `ERROR counter.entrypoints.main: ...`
  and no traceback.
- **The guard can fail:** a module containing `print("leak")` made it fail with
  `{'counter/_leak.py': [1]}`. The previous `object_detector.py` and `main.py` contain 6 `print` calls.
- **By hand:**
  - The CLI prints only the result on stdout. `LOG_LEVEL=debug` adds the threshold line on stderr.
    `ENV=staging` and `LOG_LEVEL=loud` each give one `ERROR` line and exit status 1.
  - Under the Flask dev server, the start-up line and werkzeug's request lines come out in one format.
  - Under gunicorn with TF Serving unreachable: the client gets the generic `502`, and the log has one
    `ERROR` line with the connection details.

**Files.** `counter/logs.py` (new), `counter/adapters/object_detector.py`,
`counter/adapters/debug_image_writer.py`, `counter/domain/actions.py`, `counter/config.py`,
`counter/entrypoints/webapp.py`, `counter/entrypoints/main.py`, `compose.yaml`, `README.md`,
`tests/conftest.py` (new), `tests/test_logs.py` (new), `tests/test_config.py`,
`tests/entrypoints/test_main.py`, `tests/entrypoints/test_webapp.py`,
`tests/adapters/test_tfs_object_detector.py`

---

## 17. End-to-end tests through the API

**Problem.** The unit tests replace the model and the database with fakes, and the integration tests
cover the database adapters on their own. Nothing tested the whole path, HTTP request to API to TF
Serving with the real model to the database and back, except running it by hand.

**Change.**
- **`tests/e2e/test_api.py`** (new, 17 tests, marker `e2e`) sends the images in `resources/images`
  through the running stack, as a client does:
  - `/object-count` returns the model's counts per image (one cat; one person; a cup and a bowl at 0.9;
    plus three dining tables at 0.7);
  - the totals grow by exactly the counts of each request, and `/predictions` leaves them unchanged;
  - `/predictions` returns class, score and a box inside the image; a lower threshold returns more
    (cat and car at 0.5, cat only at 0.9); no threshold means 0.5;
  - invalid threshold, a file that is not an image, and a missing file get `400` with a JSON error, on
    both endpoints.
- **`make test-e2e`** starts the whole stack (`docker compose up -d --build --wait`) and runs
  `pytest -m e2e`; `make test-e2e COUNT_REPO=postgres` runs the same tests with the totals in PostgreSQL.
  `E2E_BASE_URL` points the tests at another deployment.
- **`pytest.ini`**: `pytest` on its own still runs only the unit tests; the `e2e` marker is registered.
- **README**: new step 5 and a row in the Tasks table.

**Decisions.**
- **Expected counts come from the pinned model.** The model is checked by SHA-256 on download, so its
  answers are fixed. Each threshold sits well away from every score (the nearest is the boy image's
  "sports ball" at 0.50, which no test relies on), so the tests do not depend on rounding.
- **Deltas, not absolute totals.** The stack keeps its totals in Docker volumes between runs, so the
  tests compare totals before and after their own requests instead of wiping the database. They
  assume no other client counts at the same time.
- **Fail, not skip,** when the API cannot be reached, with the command that starts it, as the
  integration tests do.

**Verification.**
- `make test-e2e`: 17 passed with MongoDB; `make test-e2e COUNT_REPO=postgres`: 17 passed with
  PostgreSQL (the api container's `COUNT_REPO` confirmed as `postgres`).
- **The tests can fail:** against the API running with the fake detector (which always answers one
  cat), 4 of the 17 fail: the boy and food counts and the threshold filtering. With the stack stopped,
  every test fails with "cannot reach the API ... Start the stack with `make up`".
- `make test`: 142 passed; the e2e tests are deselected.

**Files.** `tests/e2e/test_api.py` (new), `Makefile`, `pytest.ini`, `README.md`

---

## 16. Thin Makefile over Compose

**Problem.** The Makefile had grown to 130 lines: a start and a stop target for every service, its own
copy of the Compose project name and port settings, and a second set of defaults to keep in step with
`compose.yaml`. The README described the same steps separately, so a reader could not see which command
each target ran.

**Change.**
- **`Makefile` rewritten** with 13 targets, each one or two commands over Compose, pytest and Python:
  `up`/`down` (whole stack), `install`/`test`/`run`, `services`/`run-prod`/`services-down`/`services-reset`
  (development services), `test-integration`, `call` and `clean`. `make` on its own lists them.
- **Settings pass straight through.** Make passes variables given on the command line to the commands it
  runs, so `make up COUNT_REPO=postgres` reaches Compose and `make services TFS_PORT=8502` reaches
  `compose.dev.yaml`. The Makefile builds `POSTGRES_DSN` from `POSTGRES_PORT`, so changing that port is
  one setting, not two.
- **`make install`** picks the first Python 3.10 or newer on `PATH` (or `PYTHON=...`) and reinstalls
  only when `requirements.txt` changes.
- **`make test-integration`** starts only MongoDB and PostgreSQL before running the tests: they do not
  need TF Serving, so the model download is skipped.
- **README**: a new "Tasks" section lists every target next to the plain command it runs, so the
  commands are visible and also work without Make (e.g. on Windows). The Docker and local-development
  sections, cleaning up, debug images and troubleshooting use the targets.

**Decisions.**
- **Compose owns the services; the Makefile only names commands.** Service definitions, ports and
  defaults live in the Compose files, and `pytest.ini` chooses unit or integration tests, so the
  Makefile has almost nothing to keep in step. It is 81 lines, down from 130, with no per-service
  targets.
- **GNU Make 3.81 compatible** (the version macOS ships): no newer features.

**Verification.**
- `make help` lists the 13 targets; `make test`: 142 passed.
- `make services`, then `make test-integration`: 10 passed.
- `make run-prod COUNT_REPO=postgres API_PORT=5055`, then `make call` to both endpoints: the real model
  answered and the counts appeared in the `object_counts` table, showing the settings reached the API.
- `make -n` with `POSTGRES_PORT=5434` shows the new port in `POSTGRES_DSN` for `run-prod` and
  `test-integration`.
- `make up`, `make call URL=http://localhost:8080`, `make down`: the whole stack built, answered and
  stopped. `make clean` deleted the caches.

**Files.** `Makefile`, `README.md`

---

## 15. Standalone `compose.dev.yaml`; `pytest` runs the unit tests by default

**Problem.** Starting the development services took
`docker compose -p object-counter-dev -f compose.yaml -f compose.dev.yaml up -d --wait tfserving mongo postgres`.
The integration tests needed the database addresses passed in, and skipped when a database could not
be reached, which looks like a pass.

**Change.**
- **`compose.dev.yaml` is a standalone file.** Each service `extends` the same service in
  `compose.yaml` and adds its port, and the file sets the project name `object-counter-dev`. Starting
  the development services is `docker compose -f compose.dev.yaml up -d --wait`. The services are
  still defined only in `compose.yaml`.
- **`pytest` runs the unit tests by default** (`addopts = -m "not integration"` in `pytest.ini`);
  `pytest -m integration` runs the integration tests.
- **The integration tests find the development services by themselves.** They default to
  `localhost:27017` and `postgresql://counter:counter@localhost:5433/counter` (the ports of
  `compose.dev.yaml`). `POSTGRES_TEST_DSN`, `MONGO_TEST_HOST` and `MONGO_TEST_PORT` still override them.
- **They fail instead of skipping** when a database cannot be reached, with the command that starts it.
  Asking for `-m integration` and getting skipped tests would look like a pass.
- **README**: "Running everything in Docker" and "Developing locally" in numbered steps (set up Python,
  unit tests, API with fakes, real model and databases, integration tests), plus cleaning up. The
  Windows differences (`.venv\Scripts\` and how to set an environment variable) are noted.

**Verification.**
- Both Compose files validate. `compose.dev.yaml` took over the running development containers and
  their data volumes unchanged (same project and volume names).
- Following the README in a fresh copy of the repository with a new virtualenv: unit tests 142
  passed; the API with fakes answers; with `ENV=prod` it counts with the real model into MongoDB, and
  with `COUNT_REPO=postgres` into PostgreSQL; `pytest -m integration` 10 passed.
- With the databases unreachable, the 10 integration tests error with "cannot reach MongoDB/PostgreSQL"
  and the command that starts them.

**Files.** `compose.dev.yaml`, `compose.yaml`, `pytest.ini`, `scripts/download-model.sh`,
`tests/adapters/test_count_postgres_repo.py`, `tests/adapters/test_count_mongo_repo_integration.py`,
`README.md`

---

## 14. `make services` runs on Compose; TF Serving warm-up

**Problems.**
1. **The services were defined twice.** `make services` started TF Serving, MongoDB and PostgreSQL
   with its own `docker run` commands, and `compose.yaml` defined them again. The two had already
   drifted apart:

   | | `make services` | `compose.yaml` |
   |---|---|---|
   | Images | `tensorflow/serving` and `mongo:latest`, unpinned | pinned 2.21.0, 9.0, 17 |
   | Stored totals | lost when the containers stop (`--rm`) | kept in volumes |
   | Readiness | MongoDB and PostgreSQL only | health checks on all services |
   | Published on | all interfaces (`0.0.0.0`) | `127.0.0.1` only |

2. **The first prediction could time out.** A freshly started TF Serving took about 8 s to answer its
   first prediction and 0.7 s after that. With the CPU busy (three TF Serving containers running), the
   first request through `make up` took more than the API's 10 s `TFS_TIMEOUT` and got `502`. The
   health check only tested that the REST port was open, which happens before that warm-up.

**Change.**
- **`compose.dev.yaml`** (new): an overlay that publishes `tfserving`, `mongo` and `postgres` on
  `127.0.0.1` at `TFS_PORT` (8501), `MONGO_PORT` (27017) and `POSTGRES_PORT` (5433).
- **Makefile:** `services-up`, `tfserving-up`, `mongo-up` and `postgres-up` now run
  `docker compose -p object-counter-dev -f compose.yaml -f compose.dev.yaml up -d --wait <services>`;
  the `-down` targets stop them. New `services-reset` deletes their stored totals. About 40 lines of
  `docker run` commands, the readiness loops, the container-name and image variables, `NUM_CORES`,
  `MODEL_NAME` and the `make model` target are gone. `POSTGRES_DSN` is built from `POSTGRES_PASSWORD`
  and `POSTGRES_PORT`.
- **The model volume has a fixed name**, `object-counter-model`, so `make up` and `make services`
  share one download.
- **TF Serving warm-up health check** (`scripts/tfserving-healthcheck.sh`): the service is healthy
  once a 1×1-pixel prediction returns `200`. The image has no curl, wget or Python, so the script
  speaks HTTP from bash. During start-up it runs every 2 s for up to 3 minutes, then every 30 s.

**Decisions.**
- **A separate Compose project for development** (`object-counter-dev`). The services keep their
  own containers and volumes, so `make services` and `make up` can run together and development
  totals never mix with the full stack's.
- **Warm-up in the health check, not a longer timeout.** Raising `TFS_TIMEOUT` would hide real hangs
  for every request to fix a one-time cost. The 1×1 prediction pays that cost before anything
  depends on TF Serving, and later checks take milliseconds.
- **`NUM_CORES` dropped.** It set `OMP_NUM_THREADS` and `TENSORFLOW_INTRA_OP_PARALLELISM` to the CPU
  count, which is TensorFlow's default anyway.

**Verification.**
- Both Compose configurations validate.
- On spare ports (`TFS_PORT=18501 MONGO_PORT=27018 POSTGRES_PORT=15433`, because the containers
  started by the previous Makefile held the defaults): `make services` downloaded the model and
  reported all three healthy in 27 s, published on `127.0.0.1` only.
- `make test-integration`: 10 passed against them.
- `make run-prod` with `COUNT_REPO=mongo` and with `COUNT_REPO=postgres`: two requests count 1 then 2
  cats in each.
- `make up` ran at the same time as `make services` without conflicts.
- Warm-up: before, the first request after restarting TF Serving took 7.9 s, and 502 when the CPU
  was busy. After, 0.39 s through `make up` and 0.46 s through `make run-prod`. The health check
  exits 1 for a model that does not exist and 0 for the real one.
- `make services-down` then `make services`: the PostgreSQL totals are still there.
  `make services-reset` deletes them.
- `make test`: 142 passed.

**Migration.** The containers started by the previous Makefile (`tfserving`, `test-mongo`,
`counter-postgres`) hold ports 8501, 27017 and 5433, so `make services` on the default ports fails
until they are stopped: `docker stop tfserving test-mongo counter-postgres` (they were started with
`--rm`, so their stored totals are deleted). `tmp/model` is no longer used and can be deleted.

**Files.** `compose.dev.yaml` (new), `scripts/tfserving-healthcheck.sh` (new), `compose.yaml`,
`Makefile`, `README.md`

---

## 13. Docker Compose for the whole stack; verified model download

**Problems.**
1. **Running with the real model took several tools and steps.** Python 3.10+, Make, bash, Docker
   and curl, then `make services` and `make run-prod` in two terminals. On Windows, Make and bash
   need WSL or Git Bash.
2. **The API only ran on Flask's development server**, which warns against production use.
3. **The model was downloaded over plain HTTP with no checksum.** `download.tensorflow.org` has no
   valid HTTPS certificate (curl: "no alternative certificate subject name matches"), so the archive
   could be altered in transit without anyone noticing.

**Change.**
- **`compose.yaml`** with five services:
  - `model`: runs the download script into a `model` volume, then exits;
  - `tfserving`: `tensorflow/serving:2.21.0`, starts after the download succeeded;
  - `mongo`: `mongo:9.0`, data in a volume;
  - `postgres`: `postgres:17`, table created from `db/postgres/`, data in a volume;
  - `api`: built from the new `Dockerfile`, starts once TF Serving and both databases are healthy.

  Every service has a health check, so `docker compose up --wait` returns only when the API answers.
  Settings: `API_PORT` (default 8080), `COUNT_REPO` (default `mongo`), `DEBUG` (default `false`),
  `MAX_UPLOAD_MB`, `TFS_TIMEOUT`.
- **`Dockerfile`** for the API: `python:3.11-slim`, dependencies from `requirements.txt`, the
  `counter/` package only (`.dockerignore`), run as an unprivileged user, served by **gunicorn**
  (2 workers × 4 threads, 60 s worker timeout). `gunicorn==27.0.1` is added to `requirements.txt`.
- **`scripts/download-model.sh`**, used by both `make model` and the `model` service: downloads the
  same archive over **HTTPS** from `storage.googleapis.com/download.tensorflow.org/...` (the Cloud
  Storage bucket behind `download.tensorflow.org`), checks its **SHA-256**, and does nothing if the
  model is already there. The Makefile's own download steps and `MODEL_URL` are replaced by it.
- **`make up` / `make down`** wrap `docker compose up -d --build --wait` and `docker compose down`.

**Decisions.**
- **Only the API is published, and only on `127.0.0.1`.** TF Serving and the databases are reachable
  from the `api` container only. Nothing outside the machine can reach the stack, and it runs next to
  the `make services` containers (ports 8501, 27017, 5433) without clashing.
- **Port 8080, not 5000.** On macOS, port 5000 is usually taken by AirPlay Receiver.
- **Pinned image versions**, the ones the stack was tested with (TF Serving 2.21.0, MongoDB 9.0,
  PostgreSQL 17), so a new `latest` cannot change behaviour.
- **gunicorn without `--preload`.** Each worker builds its own app after the fork, so the MongoDB
  client and the PostgreSQL pool are never shared across `fork()` (see change 8).
- **The model in a named volume, not `tmp/model`.** A bind mount would leave root-owned files in the
  working copy on Linux. The cost is one extra 180 MB download the first time.
- **The checksum is of the downloaded archive.** Over HTTP and HTTPS the archive is byte-for-byte the
  same (SHA-256 `b9380178…`), and the `saved_model.pb` inside matches the one already in use.
- **The PostgreSQL password** is the same throwaway local value as in the Makefile, overridable with
  `POSTGRES_PASSWORD`; the database is not published outside the Docker network.

**Verification.**
- `docker compose config` validates the file. A first `docker compose up -d --build --wait`
  (model download included) took 76 seconds; all services healthy.
- `POST /object-count` twice counts 1 then 2 cats; `POST /predictions` returns the real model's
  boxes; an invalid threshold gets `400`.
- Ports: only `127.0.0.1:<API_PORT>` is published; the API does not answer on the machine's LAN
  address. gunicorn runs as user `app`.
- Totals survive restarting the `api` and `mongo` containers (3 cats after the third request).
- `COUNT_REPO=postgres`: two requests add up to 2 bowls, 2 cups and 6 dining tables, matching the
  `object_counts` table.
- `DEBUG=true`: both debug images are written in the `api` container.
- Stopping `tfserving` gives `502` with the reason in the `api` log.
- A second start logs "Model already present" and does not download again.
- `make up`, a request on port 8080, and `make down` work. The containers started by `make services`
  kept running throughout.
- Download script: a fresh download gives the `saved_model.pb` already in use (SHA-256 `41ab77e1…`);
  a second run skips; a wrong expected checksum stops with "Checksum mismatch" and leaves nothing
  behind. `make model` with the model present does nothing.
- `make test`: 142 passed.

**Not changed.** `make services` still starts `tensorflow/serving` and `mongo:latest` without a
version, and with `--rm`, so its totals are lost when the containers stop. The `tensorflow/serving`
image is amd64 only; on Apple Silicon it runs under emulation, which was not tested. The API in
Docker has no TLS; put it behind a reverse proxy before exposing it.

**Files.** `compose.yaml`, `Dockerfile`, `.dockerignore`, `scripts/download-model.sh` (all new),
`Makefile`, `requirements.txt`, `README.md`

---

## 12. Accept any image mode; 20× faster pixel conversion

**Problems.**
1. **Only RGB images worked with the real model.** `TFSObjectDetector` turned the image into pixels
   with `np.array(image.getdata()).reshape((height, width, 3))`, which assumes three values per
   pixel. Every other mode crashed with `ValueError: cannot reshape array`. Tested on `cat.jpg`
   saved in 9 modes: only RGB worked; greyscale (`L`), black and white (`1`), palette (`P`, with and
   without transparency), `RGBA`, `LA`, `CMYK` and 16-bit greyscale (`I;16`) all failed. PNGs with
   transparency and greyscale JPEGs are common uploads.
2. **The conversion was slow.** `getdata()` builds a Python tuple per pixel before numpy sees them:
   124 ms for `cat.jpg` (640×361) and 200 ms for `food.jpg`, on every request.
3. **Debug images crashed on transparent images** (`OSError: cannot write mode RGBA as JPEG`). Until
   problem 1 was fixed this only showed with the fake detector; with it fixed, a transparent PNG in
   dev would have got past the model and then crashed here.

**Change.**
- **New helper `to_rgb`** (`counter/adapters/images.py`) returns any Pillow image as 8-bit RGB:
  - RGB images are returned as they are;
  - transparent images (`RGBA`, `LA`, `PA`, or a palette with a transparent colour) are laid over a
    white background, then converted;
  - 16- and 32-bit greyscale is scaled to 8 bits first, because a plain conversion clips every value
    above 255 to white;
  - every other mode uses Pillow's `convert('RGB')`.
- **`TFSObjectDetector`** decodes with `np.asarray(to_rgb(image), dtype=np.uint8)`, which builds the
  array from Pillow's buffer in one step, and closes the image afterwards.
- **`PillowDebugImageWriter`** draws on `to_rgb(image)`, so transparent images are saved as JPEG.

**Decisions.**
- **Transparent areas become white, not black.** Dropping the alpha channel would expose whatever
  colour the transparent pixels happen to store, usually black. White matches how the image looks
  in a browser or document, which is what the user meant to send.
- **Conversion stays in the adapters.** What the model needs (8-bit RGB, height × width × 3) is a
  property of this model, not of the domain. `to_rgb` is in its own module because both
  Pillow-based adapters need it.
- **RGB input is unchanged.** For the three sample images, the new arrays are identical to the old
  ones (same shape, type and every pixel value), so predictions for RGB images do not change.

**Verification.**
- Before and after, measured on the same machine:

  | | Before | After |
  |---|---|---|
  | Image modes that work (of 9) | 1 | 9 |
  | `cat.jpg` conversion | 124 ms | 6 ms |
  | `food.jpg` conversion | 200 ms | 11 ms |

- `tests/adapters/test_images.py` (new, 14 tests): RGB returned as is; `L`, `1`, `CMYK`, `RGBA`, `LA`
  and palette images give the right RGB colour; transparent pixels become white and half-transparent
  ones are blended; a transparent palette colour becomes white; 16-bit values 0, 32768 and 65535
  become 0, 128 and 255.
- `tests/adapters/test_tfs_object_detector.py`: 8 image modes are sent to TF Serving as 1 × 361 ×
  640 × 3 values between 0 and 255; RGB pixel values are sent unchanged.
- `tests/adapters/test_debug_image_writer.py`: a transparent PNG is saved as an RGB JPEG.
- `tests/entrypoints/test_webapp.py`: greyscale JPEG, transparent PNG and palette PNG uploads return
  200 with debug images on, and both debug images are written.
- 11 of the new tests fail against the previous code. `make test`: 142 passed.
- Against TF Serving with the CLI: `cat.jpg` saved as RGBA PNG, palette PNG and CMYK JPEG gives the
  same counts as the original (1 cat, 1 car). The greyscale version gives 1 cat and 2 cars, because the
  colour information is gone, not because of the conversion. The previous code crashed on all four.

**Not changed.** EXIF orientation is not applied, so a phone photo stored sideways is sent to the
model sideways. The image is still sent to TF Serving as a JSON list of pixel values.

**Files.** `counter/adapters/images.py` (new), `counter/adapters/object_detector.py`,
`counter/adapters/debug_image_writer.py`, `tests/adapters/test_images.py` (new),
`tests/adapters/test_tfs_object_detector.py`, `tests/adapters/test_debug_image_writer.py`,
`tests/entrypoints/test_webapp.py`, `README.md`

---

## 11. API security: local bind, no debugger, upload limit, TF Serving timeout

**Problems.**
1. **Open to the network with the debugger on.** `python -m counter.entrypoints.webapp` (used by
   `make run` and `make run-prod`) called `app.run('0.0.0.0', debug=True)`. The server listened on
   every network interface, with Werkzeug's interactive debugger active. The debugger lets anyone who
   can reach the server and get past its PIN run Python on it; Flask's documentation says never to
   use it where others can reach it.
2. **No upload limit.** Any request size was accepted and read into memory, and the image is then
   expanded about 35× into JSON for TF Serving. A byte limit alone is not enough: a 24 KB PNG can
   declare 200 million pixels. Pillow refused that one, but the API answered `500`; between about
   89 and 179 million pixels Pillow only warns and decodes the whole image.
3. **No timeout on TF Serving.** `requests.post` had no timeout, so a hung TF Serving held a request
   (and a server thread) indefinitely.
4. **No status check on TF Serving.** An error reply (for example 404 for an unknown model) was
   parsed as if it held predictions and failed with a `KeyError`, giving a 500 with no useful message.

**Change.**
- **Server address and debugger** (`webapp.py`): new `run()` reads `API_HOST` (default
  `127.0.0.1`) and `API_PORT` (default `5000`) and calls `app.run(host, port)` with no `debug`
  argument. Flask's debugger is then off unless `FLASK_DEBUG=1`, which Flask itself reads.
- **Upload limit:** `MAX_CONTENT_LENGTH` is set from `MAX_UPLOAD_MB` (default 10). Larger requests
  get `413` with a JSON error. An invalid `MAX_UPLOAD_MB` stops startup.
- **Pixel limit:** the shared image check (`validation.py`, used by the API and the CLI) rejects
  images above Pillow's `MAX_IMAGE_PIXELS` (about 89 million) with "image has too many pixels",
  before decoding them: `400` from the API, exit status 2 from the CLI.
- **TF Serving call:** `requests.post(..., timeout=TFS_TIMEOUT)` (default 10 s, applied to the
  connection and to the reply) followed by `raise_for_status()`. An invalid `TFS_TIMEOUT` stops
  startup.
- **New domain error `ObjectDetectorError`** (`counter/domain/ports.py`). `TFSObjectDetector` raises
  it for a timeout, an unreachable server, an error status, or a reply without predictions, with a
  message saying which. The entrypoints handle it without knowing about `requests` or TF Serving:
  - API: `502` with `{"error": "the object detector is unavailable, try again later"}`; the details
    go to the server log.
  - CLI: `object detector error: <details>` on stderr, exit status 1. Change 6 had left detector
    errors as tracebacks; this replaces that for model failures only.

**Decisions.**
- **`127.0.0.1` by default, `0.0.0.0` by choice.** A developer's API should not be reachable from the
  café Wi-Fi. A container needs `API_HOST=0.0.0.0`, and that should be a deliberate setting.
- **`FLASK_DEBUG` rather than our `DEBUG`.** `DEBUG` (change 10) only saves debug images and is on in
  dev by default. The interactive debugger is far riskier, so it gets its own opt-in, using the
  variable Flask already understands.
- **10 MB default.** The sample images are 90–190 KB, and photos from phones are usually under
  10 MB. Raise it with `MAX_UPLOAD_MB` if needed.
- **One timeout value, 10 s.** CPU inference on the sample images takes well under a second; 10 s
  leaves room for a cold model without letting requests pile up.
- **502 with a generic message.** The failure is upstream, not in the client's request. The internal
  URL and TF Serving's error text are logged, not returned to the client.
- **Still a development server.** `app.run` is Flask's development server (it prints a warning).
  Production should run the app with a WSGI server such as gunicorn; that is not part of this change.

**Verification.**
- `tests/adapters/test_tfs_object_detector.py` (new, 11 tests, `requests.post` replaced): a reply
  is parsed, the request has the configured timeout, error statuses 400/404/500/503, a timeout, a
  connection failure and three kinds of malformed reply each raise `ObjectDetectorError`.
- `tests/entrypoints/test_webapp.py`: 413 for an upload over the limit on both endpoints, the 10 MB
  default, uploads under the limit accepted, invalid `MAX_UPLOAD_MB` stops startup, small PNGs
  declaring 100 and 200 million pixels get `400` (both fail against the previous check), a detector
  failure gives 502 without the internal URL, and `run()` passes `127.0.0.1:5000` and no `debug`
  (and honours `API_HOST`/`API_PORT`).
- `tests/entrypoints/test_main.py`: a detector failure exits 1 with a one-line message.
- `tests/test_config.py`: `TFS_TIMEOUT` default, override and invalid values.
- Mutation checks, each fix undone in turn: no timeout fails 1 test; no status check fails 4; no
  upload limit fails 3; restoring `'0.0.0.0'` with `debug=True` fails 2.
- `make test`: 115 passed.
- Against a running server on TF Serving: it listens only on `127.0.0.1` and logs `Debug mode: off`;
  a normal request returns predictions; a 12 MB upload gets `413`; `TFS_TIMEOUT=0.001` and
  `MODEL_NAME=no_such_model` (TF Serving answers 404) each get `502` with the reason in the log;
  `FLASK_DEBUG=1` logs `Debugger is active!`. With the CLI, `TFS_TIMEOUT=0.05` reports "did not answer
  within 0.05 s". A 1 ms timeout reports "cannot reach ... timed out", because requests reports a
  timeout while sending the body as a connection error.

**Also fixed.** In the README, the `MODEL_NAME` row of the environment-variable table had ended up
below the table, outside it.

**Files.** `counter/domain/ports.py`, `counter/adapters/object_detector.py`, `counter/config.py`,
`counter/entrypoints/webapp.py`, `counter/entrypoints/main.py`, `counter/entrypoints/validation.py`,
`tests/adapters/test_tfs_object_detector.py` (new), `tests/entrypoints/test_webapp.py`,
`tests/entrypoints/test_main.py`, `tests/test_config.py`, `README.md`

---

## 10. Debug mode: on in dev, off in prod

**Problem.** Debug images were written on every request, in every environment. The use case checked
`__debug__`, which is `True` unless Python runs with `-O`, and nobody runs Flask with `-O`. So in
production every uploaded image was saved twice to `tmp/debug/`: extra disk writes on every request,
and users' images kept on disk. The domain also imported Pillow and `counter/debug.py`, breaking the
rule that the domain depends on no library or infrastructure, and it checked `image is not None` only
so that unit tests passing `None` would not crash.

**Change.**
- **New port `DebugImageWriter`** (`counter/domain/ports.py`) with one method,
  `write(image, predictions, name)`.
- **New adapter `PillowDebugImageWriter`** (`counter/adapters/debug_image_writer.py`): opens the image
  with Pillow, calls `counter/debug.py` to draw and save it, and rewinds the image.
- **The use cases take an optional writer.** `FindDetectedObjects` and `CountDetectedObjects` accept
  `debug_image_writer` (default `None`) and call it only when it is set. `counter/domain/actions.py` no
  longer imports Pillow or `debug.py`, and the `__debug__` and `image is not None` checks are gone.
- **New setting `DEBUG`** in `config.py`, chosen like `OBJECT_DETECTOR` and `COUNT_REPO`: `ENV=dev`
  defaults to `true`, `ENV=prod` to `false`, and an explicit value overrides either. Accepted values:
  `true`/`false`, `1`/`0`, `on`/`off`, `yes`/`no`, case-insensitive; anything else stops startup with
  the list. `make run DEBUG=false` and `make run-prod DEBUG=true` pass it through.
- **Two fixes in `debug.py`**, needed for debug mode to work outside the repo root:
  - the font was opened as `counter/resources/arial.ttf` relative to the working directory; it is now
    found next to `debug.py`;
  - `os.mkdir('tmp/debug')` inside `except OSError: pass` failed silently when `tmp/` did not exist
    (the save then crashed); it is now `os.makedirs('tmp/debug', exist_ok=True)`.
- The API and CLI test fixtures set `DEBUG=false`, so `make test` no longer writes images into the
  repository's `tmp/debug/`.

**Decisions.**
- **A port, not a flag inside the domain.** The domain says "if there is a debug writer, use it"; which
  writer, and whether there is one, is decided in `config.py` like every other adapter. Another
  implementation (for example, uploading to a bucket, or logging the predictions as JSON) is another
  class, with no change to the use cases.
- **Off in prod by default.** Debug images write users' uploads to disk, so production must opt in.
- **Separate from Flask's `debug=True`.** `webapp.py` still starts Flask's development server with
  `debug=True` when run directly. That is Flask's interactive debugger, a different and more serious
  issue (it can run code on the server), and is not changed here.

**Verification.**
- `tests/domain/test_actions.py`: with a writer, `FindDetectedObjects` writes the image twice (all
  predictions, then those kept, with the expected names); without one, nothing is drawn;
  `CountDetectedObjects` passes the writer through.
- `tests/test_config.py`: on by default in dev, off in prod, every accepted spelling overrides both
  ways, unknown values are rejected, and an end-to-end check through `config` that `tmp/debug/` is
  created with `DEBUG=true` and not with `DEBUG=false`.
- `tests/adapters/test_debug_image_writer.py`: from an empty folder, writes a JPEG of the original size
  under `tmp/debug/` and leaves the image rewound. It fails without the two `debug.py` fixes.
- Mutation checks: making prod default to `true` fails 1 test; never calling the writer fails 3.
- `make test`: 83 passed. The repository's `tmp/debug/` is not touched by the test run.
- Against TF Serving with the CLI: `ENV=dev` writes both images and `ENV=dev DEBUG=false` writes none;
  `ENV=prod` (memory and MongoDB) writes none and `ENV=prod DEBUG=true` writes them.

**Not changed.** The other `debug.py` problems remain: label placement uses the text width as a
height, transparent PNGs crash the JPEG save (now only in debug mode), and fixed file names mean
concurrent requests overwrite each other's images. The TF Serving adapter still opens its label map
with a path relative to the working directory, so `ENV=prod` only runs from the repository root.

**Files.** `counter/domain/ports.py`, `counter/domain/actions.py`,
`counter/adapters/debug_image_writer.py` (new), `counter/config.py`, `counter/debug.py`,
`tests/domain/test_actions.py`, `tests/test_config.py`, `tests/adapters/test_debug_image_writer.py`
(new), `tests/entrypoints/test_webapp.py`, `tests/entrypoints/test_main.py`, `README.md`

---

## 9. MongoDB: one round trip per update

**Problem.** `CountMongoDBRepo.update_values` sent one `update_one` per class, so a request that
found 10 classes made 10 round trips to MongoDB. Measured with a pymongo command listener against
the local MongoDB: updating 10 classes sent **10** `update` commands.

**Change.**
- `update_values` builds one `UpdateOne` upsert per class and sends them all with **one
  unordered `bulk_write`**. Measured again: **1** `update` command for 10 classes.
- Counts for the same class in one call are summed first, so each class is one upsert. Classes are
  sent in sorted order, as in the PostgreSQL adapter.
- An empty list sends nothing (`bulk_write` rejects an empty list).
- **Retry after a lost insert race, now per upsert.** If the bulk write fails only with duplicate
  key errors (code 11000), just the failed upserts are resent, once. The write is unordered, so the
  other upserts were already applied and are not resent (resending them would count twice). Any
  other write error, a write-concern error, or a second failure is raised.

**PostgreSQL was already one round trip.** `CountPostgresRepo` uses psycopg's `executemany`, which
sends all the upserts in pipeline mode when libpq supports it. The bundled libpq is 18 and
`psycopg.Pipeline.is_supported()` is `True`, so nothing changed there except a docstring saying so.

**Decisions.**
- **Unordered.** The upserts are independent, so the server may apply them in any order and keeps
  going after a failure; the error then lists exactly which ones failed, which is what makes the
  targeted retry possible.
- **Not one transaction.** Unlike the PostgreSQL adapter, a failure can leave some classes updated
  and others not. A multi-document transaction would need a replica set (the local MongoDB is a
  single server) and the MongoDB docs exclude transactions from the server-side upsert retry.

**Verification.**
- `tests/adapters/test_count_mongo_repo.py`: 12 unit tests (6 new or rewritten): all classes in one
  `bulk_write`, same-class counts summed, empty list sends nothing, only upserts that lost an insert
  race are retried, a second failure is raised, other write errors are raised without retry.
  6 fail against the previous code.
- `tests/adapters/test_count_mongo_repo_integration.py`: new test that counts the commands sent to a
  real MongoDB; updating 10 classes must send exactly one `update`. Fails against the previous code.
  The concurrent-insert race test still passes (200 documents for 200 classes, no duplicates).
- `make test`: 64 passed. `make test-integration`: 10 passed.
- Against the real services: `ENV=prod` CLI with TF Serving and MongoDB gives the same counts.

**Files.** `counter/adapters/count_repo.py`, `tests/adapters/test_count_mongo_repo.py`,
`tests/adapters/test_count_mongo_repo_integration.py`

---

## 8. MongoDB: reuse one client, one document per class

**Problems.**
1. **A new client on every call.** `CountMongoDBRepo` created a new `MongoClient` on every call, so
   twice per request, and never closed it. Each client opens its own connection pool and monitoring
   connections. Measured against the local MongoDB: 50 repository calls created **153** server
   connections.
2. **Duplicate documents.** There was no unique index on `object_class`. When two requests added the
   same new class at the same moment, both upserts found no document and both inserted one. Reads
   then returned the class twice, each with part of the total. Reproduced with 16 concurrent writers
   adding the same 200 new classes: **24 to 32 classes** ended up with duplicate documents per run.

**Change.**
- **One client per repository**, created in `__init__` and reused by every call, with a new
  `close()` method as `CountPostgresRepo` has. 50 calls now create **3** connections (one pooled
  connection and the client's two monitoring connections).
- **`timeout_seconds`** (default 5), passed as `serverSelectionTimeoutMS`. If MongoDB is unreachable,
  a call fails after 5 seconds instead of pymongo's default 30, matching the PostgreSQL adapter.
- **Unique index on `object_class`**, created on the first read or update (`create_index` does
  nothing if the index exists). The same race test now gives **0** duplicates.
- **One client-side retry** if an upsert still fails with `DuplicateKeyError`: the competing insert
  has created the document by then, so the retry is a plain update.
- `make mongo-up` waits until MongoDB answers a ping (as `postgres-up` already does), and
  `make test-integration` now starts MongoDB as well and runs its integration tests.

**Decisions.**
- **One client per process.** `MongoClient` is thread-safe and holds its own connection pool, and
  pymongo's documentation recommends creating it once per process. `create_app()` builds the
  repository once, so the API uses one client for its lifetime.
- **Startup does not wait for MongoDB.** The client connects in the background and the index is
  created on first use, not in `__init__`, so the app still starts if MongoDB is briefly down. The
  error shows up on the first request instead.
- **The client retry is a fallback.** MongoDB 4.2 and later retry this kind of upsert on the server
  (equality match on the uniquely indexed field, and the update does not change that field); with
  the client retry disabled, the race test still passed against MongoDB 9.0.8. The retry is kept
  because the server retry has documented exclusions (for example, multi-document transactions) and
  later fixes, and it costs nothing when unused.
- **Existing duplicates are not merged automatically.** If a collection already holds duplicate
  classes, creating the index fails with `DuplicateKeyError` and every call fails until they are
  merged by hand. The local `prod_counter` collection had none.
- **Not fork-safe.** pymongo clients must not be shared across `fork()`. That matters only if a
  pre-forking server (for example gunicorn with `--preload`) is added later; then the app should be
  created in each worker.

**Verification.**
- `tests/adapters/test_count_mongo_repo.py` (new, 8 unit tests, `MongoClient` mocked so no server is
  needed): one client reused by every call; host, port and timeout passed through; calls go to the
  configured database's `counter` collection; the index is not created at startup and is created
  once on first use; a `DuplicateKeyError` is retried once and a second one is raised; `close()`
  closes the client. 6 of the 8 fail against the previous code.
- `tests/adapters/test_count_mongo_repo_integration.py` (new, 2 integration tests against a real
  MongoDB, each in a throwaway database): counts add up across updates, and the 16-writer race above
  leaves exactly one document per class with the right total. The race test fails against the
  previous code with "duplicate documents for some classes".
- `make test`: 60 passed. `make test-integration`: 9 passed (2 MongoDB, 7 PostgreSQL).
- Against the real services: the `ENV=prod` CLI with TF Serving and MongoDB gives the same counts as
  before and created the unique index on `prod_counter.counter`; with MongoDB on a closed port, the
  call fails with `ServerSelectionTimeoutError` after about 5 seconds.

**Not changed.** Each class was still a separate `update_one` round trip; fixed in change 9.

**Files.** `counter/adapters/count_repo.py`, `tests/adapters/test_count_mongo_repo.py` (new),
`tests/adapters/test_count_mongo_repo_integration.py` (new), `Makefile`, `README.md`

**Sources.** [Retryable writes: upserts and duplicate key errors](https://www.mongodb.com/docs/manual/core/retryable-writes/),
[`db.collection.update()` upsert behaviour](https://docs.mongodb.com/v4.2/reference/method/db.collection.update)

---

## 7. Docstrings for every class and function

**Problem.** Most classes and functions in `counter/` had no docstring, so a reader had to read the
body to learn what a class is for or what a function takes and returns.

**Change.** Every function in `counter/` (50 in total, including the Flask route handlers and the
private helpers) now has a two-line docstring: what it does, then `In:` and `Out:`, with the errors it
raises. The four functions that already had a docstring were rewritten in the same form.

Every class (13) has a docstring in the style `CountPostgresRepo` already used: one line saying what
it is, then where it is used and any limits worth knowing (for example, `CountMongoDBRepo` has no
unique index on `object_class`, so concurrent first inserts of a class can create duplicates).

No code changed.

**Verification.** `make test`: 52 passed, unchanged.

**Files.** every module in `counter/` that defines a class or function

---

## 6. Validate command-line runner input

**Problem.** `counter/entrypoints/main.py` read `sys.argv` directly and checked nothing. Change 4
validated input for the API only, so the two entrypoints disagreed. Found by running the CLI against
TF Serving, MongoDB and PostgreSQL:

| Input | Before | After (exit status) |
|---|---|---|
| No arguments | `IndexError` traceback | usage message (2) |
| Threshold `abc` | `ValueError` traceback | `threshold must be a number, got 'abc'` (2) |
| Threshold `5`, `-0.1`, `nan` | **no error, silently empty or wrong counts** | `threshold must be between 0 and 1, got '5'` (2) |
| Missing file | `FileNotFoundError` traceback | `cannot read image 'nope.jpg': No such file or directory` (2) |
| Non-image file | `PIL.UnidentifiedImageError` traceback | `'README.md': file is not a valid image` (2) |
| `ENV=staging` | `ValueError` traceback | `configuration error: Unknown ENV 'staging'. ...` (1) |

**Change.**
- **New module `counter/entrypoints/validation.py`** with `parse_threshold` and `ensure_is_image`.
  They raise `ValueError` with a message for the user; each entrypoint turns that into its own error.
- **`webapp.py`** uses them and turns `ValueError` into `400`. Responses and messages are unchanged.
- **`main.py`** uses `argparse` (arguments, `--help`, exit status 2 on bad input), reads the image
  into memory and verifies it before calling the model, and reports configuration errors on stderr
  with exit status 1. The logic is in `main(argv)`, so tests can call it directly.

**Decisions.**
- **One copy of the rules.** The threshold and image checks live in the entrypoints layer, not the
  domain, because they are about parsing user input. Both entrypoints share them, so the API and the
  CLI cannot drift apart again.
- **Only configuration errors are caught.** Errors from the detector or repository (for example
  TF Serving being down) still raise, so they are not hidden behind a generic message.
- **Exit status 2 for bad arguments** follows the `argparse`/Unix convention; 1 is for everything else.

**Verification.**
- `tests/entrypoints/test_main.py`: 12 tests covering a valid image, the threshold bounds 0 and 1, each
  invalid threshold, missing arguments, a missing file, a non-image file and an invalid `ENV`.
- The existing API validation tests pass unchanged against the shared module.
- Mutation check: disabling the range check in `parse_threshold` makes 3 CLI and 6 API tests fail.
- `make test`: 52 passed. Every row of the table above was re-run by hand, and the CLI was run
  against TF Serving with the in-memory, MongoDB and PostgreSQL repositories.

**Not changed.** `current_objects` lists classes in detection order while the order of `total_objects`
depends on the repository (PostgreSQL sorts by class, MongoDB does not). Cosmetic, left as is.

**Files.** `counter/entrypoints/validation.py` (new), `counter/entrypoints/main.py`,
`counter/entrypoints/webapp.py`, `tests/entrypoints/test_main.py` (new), `README.md`

---

## 5. PostgreSQL adapter for `ObjectCountRepo`

**Task.** Add an adapter for `ObjectCountRepo` that stores the counts in a relational database.

**Change.**
- **Table** `object_counts (object_class TEXT PRIMARY KEY, count BIGINT NOT NULL CHECK (count >= 0))`
  in `db/postgres/001_create_object_counts.sql`.
- **Adapter `CountPostgresRepo`** (`counter/adapters/count_repo.py`), using psycopg 3 and its
  connection pool:
  - `update_values`: one upsert per class, all in **one transaction**:
    ```sql
    INSERT INTO object_counts (object_class, count) VALUES (%s, %s)
    ON CONFLICT (object_class) DO UPDATE SET count = object_counts.count + EXCLUDED.count
    ```
  - `read_values()`: all classes. `read_values([...])`: only those classes, with unknown classes
    omitted. `read_values([])`: nothing. Results are ordered by class name.
- **Configuration:** `COUNT_REPO=postgres` with `POSTGRES_DSN` (required, no default).
- **Local database:** `make postgres-up` starts `postgres:17` on port 5433. The image runs the SQL in
  `db/postgres/` on first start, and the target waits until the server accepts TCP connections.
  `make services` now includes it, and `make run-prod COUNT_REPO=postgres` uses it.
- **Tests:**
  - `make test` runs unit tests only.
  - `make test-integration` starts PostgreSQL and runs the tests marked `integration`.
  - New `pytest.ini` sets `pythonpath = .`, so a plain `pytest` works without `PYTHONPATH`, and
    registers the `integration` marker.
- `requirements.txt` adds `psycopg[binary]==3.3.10` and `psycopg-pool==3.3.4`.

**Decisions.**
- **PostgreSQL over MySQL.** `INSERT ... ON CONFLICT` expresses "add to the count, or create it" in
  one statement, and psycopg 3 includes a connection pool. MySQL would also work
  (`INSERT ... ON DUPLICATE KEY UPDATE`).
- **The database does the addition.** Reading the count, adding in Python and writing it back would
  lose updates when two requests change the same class at the same time. The upsert is atomic per row.
- **The primary key prevents duplicate classes.** The MongoDB adapter has no unique index, so two
  concurrent first inserts of a class can create two documents. Here the second insert becomes an update.
- **Rows are upserted in sorted order.** One request updates several classes in one transaction. If
  two transactions lock the same rows in different orders, PostgreSQL can deadlock. Sorting gives every
  transaction the same order.
- **One connection pool per repository**, created once. The MongoDB adapter creates a new client on
  every call. The pool connects in the background, so the application starts even if the database
  is briefly unavailable. A request waits at most 5 seconds for a connection.
- **No credentials in the code.** `POSTGRES_DSN` has no default, and a missing value stops startup with
  an example. The `counter`/`counter` credentials exist only in the Makefile, for the throwaway local
  container.
- **Port 5433 for the local container**, because 5432 is often taken by a locally installed
  PostgreSQL. This happened on the development machine.
- **`BIGINT` for counts**: running totals only grow, and `INTEGER` stops at about 2.1 billion.
- **Schema as a plain SQL file**, run by the official image on first start. No migration tool was
  added for one table. With more schema changes, a tool such as Alembic or Flyway would track which
  migrations have been applied.
- **`ENV=prod` still defaults to MongoDB**, to keep the original behaviour. PostgreSQL is opt-in.

**Verification.**
- 7 integration tests (`tests/adapters/test_count_postgres_repo.py`) against a real PostgreSQL 17:
  - empty reads, new counts, adding to existing counts, filtered reads, unknown classes, `[]`, and
    empty updates
  - **200 concurrent requests on 16 threads**, each updating 5 classes in random order: every count
    is exactly 200, with no lost updates or deadlocks
- Each test creates and drops its own schema, so tests never touch application data.
- With the upsert changed to overwrite instead of add, 2 tests fail: adding to existing counts, and
  the concurrency test.
- 2 new unit tests in `tests/test_config.py` check that `COUNT_REPO=postgres` builds the repository
  from `POSTGRES_DSN`, and that a missing DSN is rejected.
- **End to end with the real model**: `ENV=prod COUNT_REPO=postgres` against TensorFlow Serving.
  `cat.jpg`, `boy.jpg` and `food.jpg` were sent to `/object-count`, and the rows in `object_counts` matched
  the returned totals. A `/predictions` call afterwards left the totals unchanged.
- The MongoDB path was also run end to end with `MONGO_PORT` set, confirming fix #2.

**Not changed.** The existing adapters still disagree on edge cases. For unknown classes,
`CountInMemoryRepo` returns `None` while the others omit them. For `[]`, `CountMongoDBRepo` returns all
classes while the others return none. This will be addressed with shared contract tests for all
repositories.

**Files.** `db/postgres/001_create_object_counts.sql`, `counter/adapters/count_repo.py`,
`counter/config.py`, `tests/adapters/test_count_postgres_repo.py`, `tests/adapters/__init__.py`,
`tests/test_config.py`, `pytest.ini`, `requirements.txt`, `Makefile`, `README.md`

---

## 4. `POST /predictions` endpoint and request validation

**Task.** Add an endpoint that receives an image and a threshold and returns the predictions
(class, score, box) that pass the threshold.

**Change.**
- **New use case `FindDetectedObjects`** (`counter/domain/actions.py`): detect, then keep predictions
  scoring at or above the threshold. It depends only on an `ObjectDetector`.
- **`CountDetectedObjects` now uses `FindDetectedObjects`** instead of repeating detect and filter.
  Its constructor and behaviour are unchanged.
- **`config.get_find_action()`** builds the new use case from the configured detector.
- **New route `POST /predictions`** returns `{"predictions": [{"class_name", "score", "box"}, ...]}`.
- **Shared request parsing for both endpoints**, rejecting invalid input with `400` and a JSON
  error instead of `500` or a silent empty result:

  | Input | Before | After |
  |---|---|---|
  | `threshold=abc` or empty | 500 | 400 `threshold must be a number, got 'abc'` |
  | `threshold=1.5`, `-0.1` | 200, silently empty or everything | 400 `threshold must be between 0 and 1, got '1.5'` |
  | `threshold=nan` | 200, silently empty | 400 (NaN fails every comparison, so the range check rejects it) |
  | Missing `file` | 400 HTML page | 400 `an image must be uploaded in the 'file' field` |
  | Non-image file | 500 | 400 `file is not a valid image` |

- **All HTTP errors return JSON** (including 404 and 405), through one error handler.
- The handler for `/object-count` was renamed from `object_detection` to `count_objects` to match its route.
- `make call` takes `ENDPOINT=object-count|predictions`, and no longer prints curl's progress bar.

**Decisions.**
- **`/predictions` does not update the stored counts.** It answers "what is in this image?" and has no
  side effects. If it also counted, a client calling both endpoints for one image would count it twice.
  The use case therefore gets no repository.
- **Composition, not inheritance**, to share detect-and-filter. Counting is "find, then count", so
  `CountDetectedObjects` holds a `FindDetectedObjects`.
- **The predictions list is wrapped in an object** (`{"predictions": [...]}`), not returned as a bare
  JSON array. Fields such as the model name or the threshold used can then be added later without
  breaking clients.
- **Threshold is inclusive (`score >= threshold`).** The assignment says predictions that *exceed*
  the threshold, which strictly means `>`. The existing behaviour and its test use `>=`, and both
  endpoints share it, so it was kept. The difference only matters for a score exactly equal to the
  threshold.

**Verification.**
- `tests/domain/test_actions.py`: 3 new tests for `FindDetectedObjects`. The detector mock now uses
  `spec=ObjectDetector`, so it rejects methods the port does not define.
- `tests/entrypoints/test_webapp.py` was rewritten (1 test → 20):
  - The old test asserted only `response != None`. It now checks the exact response body.
  - Covers both endpoints, `/predictions` not changing the totals, the default threshold, and every
    invalid input above on both endpoints.
  - The client fixture sets `ENV=dev`, so the tests no longer depend on the developer's shell.
- Run against the previous `webapp.py`, 17 of the 20 web tests fail. One test still passed for the
  wrong reason (the missing route returned 404, so nothing was counted), and was fixed to assert that
  the `/predictions` call succeeds.
- Both endpoints were called over real HTTP with `make call` against a running dev server.
- Later run against the real model (`ENV=prod`); see change #5.

**Files.** `counter/domain/actions.py`, `counter/config.py`, `counter/entrypoints/webapp.py`,
`tests/domain/test_actions.py`, `tests/entrypoints/test_webapp.py`, `Makefile`, `README.md`

---

## 3. Choose the object detector and the count repository independently

**Problem.** `config.py` selected the adapters by building a function name from `ENV` and looking
it up with `globals()[f"{env}_count_action"]`:

| `ENV` | Result |
|---|---|
| `staging` | `KeyError: 'staging_count_action'`, with no list of valid values |
| `Prod` | `KeyError: 'Prod_count_action'` (case-sensitive) |
| `get` | `RecursionError`: resolves to `get_count_action`, which calls itself |

`ENV` also switched both adapters together. There was no way to run the real model without MongoDB,
and every new adapter (such as a relational repository) would have needed another copy of the
`*_count_action` functions.

**Change.**
- Explicit registries map names to adapters:
  - `OBJECT_DETECTORS`: `fake`, `tfs`
  - `COUNT_REPOS`: `memory`, `mongo`
- `OBJECT_DETECTOR` and `COUNT_REPO` select each adapter. `ENV` (`dev` | `prod`, case-insensitive)
  only provides their defaults.
- Unknown values stop the application at startup, for example:
  `ValueError: Unknown ENV 'staging'. Expected one of: dev, prod`.
- The public entry point `get_count_action()` is unchanged, so `webapp.py` and `main.py` did not change.

**Example.** `ENV=prod COUNT_REPO=memory` runs the real model with in-memory storage.

**Verification.**
- New `tests/test_config.py` (11 tests) covers defaults, overrides, case-insensitivity, values
  read from the environment, invalid values and invalid ports. Each test clears the configuration
  variables, so results do not depend on the developer's shell.
- Run against the previous `config.py`, the tests fail. The `staging` and `get` cases fail with
  `KeyError` and `RecursionError`, the bugs described above.

**Files.** `counter/config.py`, `tests/test_config.py`, `README.md`

---

## 2. Fix crash when a port is set through the environment

**Problem.** Environment variables are strings, and `config.py` passed `MONGO_PORT` to `MongoClient`
unchanged. MongoClient rejects string ports:

```
TypeError: port must be an instance of int, not <class 'str'>
```

The client is created lazily, so the application started normally and then failed on the first
request. This affected any deployment that set `MONGO_PORT`, including `make run-prod`. No test
covered the production configuration, so the bug was not caught.

**Change.** `TFS_PORT` and `MONGO_PORT` are converted with `int(...)` when the configuration is read.
A non-numeric port now fails at startup instead of on the first request.

**Verification.** Reproduced the `TypeError` with `MongoClient('localhost', '27017')`. After the fix,
the repository built by the production configuration receives an `int` port. This is covered by
`test_non_numeric_port_fails_at_startup` in `tests/test_config.py`.

**Files.** `counter/config.py`

---

## 1. Automated setup: Makefile and README

**Problem.**
- Setup required copying about six blocks of shell commands from the README.
- The CPU count command (`lscpu`) does not exist on macOS.
- The model folder was made world-writable (`chmod -R 777`).
- The README linked a Kaggle *OpenImages* model, but the commands download the *COCO* model.
- The README did not say that the default `python3` may be older than the required 3.10.

**Change.**
- Added a `Makefile`. `make help` lists all targets:

  | Target | Purpose |
  |---|---|
  | `install` | Create `.venv` with the first Python ≥ 3.10 found; reinstall only when `requirements.txt` changes |
  | `test` | Run the tests |
  | `run` / `run-prod` | Run the API with fakes / with TF Serving and MongoDB |
  | `call` | Send `IMAGE` with `THRESHOLD` to the running API |
  | `model` | Download the model; skipped if already present; `curl -f` stops on HTTP errors |
  | `services` / `services-down` | Start / stop TF Serving and MongoDB in Docker; safe to run twice |
  | `clean` / `clean-all` | Remove caches and debug images / also the virtualenv and model |

- The CPU count uses `getconf _NPROCESSORS_ONLN` (Linux and macOS) and can be overridden with
  `NUM_CORES`. It counts logical CPUs.
- The model folder is made readable (`chmod -R a+rX`) instead of world-writable.
- Rewrote the README around the `make` targets, corrected the model reference, and documented
  prerequisites, configuration, the API, the CLI, debug images and troubleshooting.
- Added `.DS_Store`, `.pytest_cache` and `__pycache__/` to `.gitignore`.

**Verification.**
- `make install` and `make test` were run in a clean copy of the repository: Python 3.11 was
  selected automatically over the system Python 3.9 and all tests passed.
- The `model`, `services` and `run-prod` targets were first checked with a dry run (`make -n`) only.
  The model and containers have since been running, and `run-prod` was used against them; see change #5.

**Files.** `Makefile`, `README.md`, `.gitignore`

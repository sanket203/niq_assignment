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
  `ObjectDetector` and `ObjectCountRepo`, and does not depend on any external service.
- **adapters** (`counter/adapters`): implementations of the ports that talk to external services,
  translating between domain objects and each service's format.
  - Object detectors: `TFSObjectDetector` (TensorFlow Serving) and `FakeObjectDetector`.
  - Count repositories: `CountMongoDBRepo` (MongoDB) and `CountInMemoryRepo`.
- **entrypoints** (`counter/entrypoints`): the Flask API (`webapp.py`) and a command-line runner
  (`main.py`). They receive requests, call the domain, and return responses.

`counter/config.py` is the only module that knows the concrete adapters. The object detector and the
count repository are chosen independently, through `OBJECT_DETECTOR` and `COUNT_REPO`. `ENV` is a
shortcut that sets defaults for both:

| `ENV`           | `OBJECT_DETECTOR` default         | `COUNT_REPO` default           | External services needed |
|-----------------|-----------------------------------|--------------------------------|--------------------------|
| `dev` (default) | `fake` (`FakeObjectDetector`)     | `memory` (`CountInMemoryRepo`) | None                     |
| `prod`          | `tfs` (`TFSObjectDetector`)       | `mongo` (`CountMongoDBRepo`)   | TensorFlow Serving, MongoDB |

An explicit value overrides the `ENV` default. For example, `ENV=prod COUNT_REPO=memory` uses the real
model without MongoDB. Unknown values stop the application at startup with a message listing the valid ones.

The model is **SSD MobileNet v2 trained on COCO** (`ssd_mobilenet_v2_coco_2018_03_29`) from the
[TensorFlow 1 Detection Model Zoo](https://github.com/tensorflow/models/blob/master/research/object_detection/g3doc/tf1_detection_zoo.md).
Class IDs are mapped to names using `counter/adapters/mscoco_label_map.json`.

## Prerequisites

- **Python 3.10 or newer**
- **GNU Make** and a **bash** shell (on Windows, use WSL or Git Bash)
- **Docker**, only needed to run against the real services (`ENV=prod`)
- **curl**, to download the model and call the API

## Quick start

All tasks are run through the `Makefile`. Run `make help` to list them.

```bash
make test        # create the virtualenv, install dependencies, run the tests
make run         # start the API on http://localhost:5000 using fakes (no Docker needed)
```

In another terminal:

```bash
make call IMAGE=resources/images/cat.jpg THRESHOLD=0.9
```

## Running with the real model and database

```bash
make services    # download the model (first run only) and start TensorFlow Serving + MongoDB
make run-prod    # start the API with ENV=prod
make call IMAGE=resources/images/boy.jpg THRESHOLD=0.9   # in another terminal
make services-down   # stop the containers when done
```

`make services` downloads the model into `tmp/model/ssd_mobilenet_v2/1/saved_model.pb`, starts
`tensorflow/serving` on port 8501 and `mongo:latest` on port 27017. Running it again is safe: an
existing model is not downloaded again and running containers are left as they are.

## Make targets

| Target | Description |
|---|---|
| `make install` | Create `.venv` and install `requirements.txt`. Re-runs only when `requirements.txt` changes. |
| `make test` | Run the test suite with pytest. |
| `make run` | Run the API with fakes (`ENV=dev`). |
| `make run-prod` | Run the API against TensorFlow Serving and MongoDB (`ENV=prod`). |
| `make call` | Send `IMAGE` with `THRESHOLD` to `ENDPOINT` (`object-count` or `predictions`) of the running API. |
| `make model` | Download the model into `tmp/model`. |
| `make services` / `make services-up` | Start TensorFlow Serving and MongoDB in Docker. |
| `make services-down` | Stop both containers. |
| `make tfserving-up` / `make tfserving-down` | Start / stop only TensorFlow Serving. |
| `make mongo-up` / `make mongo-down` | Start / stop only MongoDB. |
| `make clean` | Remove caches and debug images (`tmp/debug`). |
| `make clean-all` | `clean`, plus remove the virtualenv and the downloaded model. |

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
| `TFS_PORT` | `8501` | `tfserving-up`, `run-prod` |
| `MONGO_PORT` | `27017` | `mongo-up`, `run-prod` |
| `NUM_CORES` | Number of CPUs (`getconf _NPROCESSORS_ONLN`) | `tfserving-up` (TensorFlow thread count) |
| `MODEL_NAME` | `ssd_mobilenet_v2` | `model`, `tfserving-up` |

The application itself reads these environment variables (see `counter/config.py`):

| Variable | Default |
|---|---|
| `ENV` | `dev` (`dev` or `prod`, case-insensitive) |
| `OBJECT_DETECTOR` | From `ENV` (`fake` or `tfs`) |
| `COUNT_REPO` | From `ENV` (`memory` or `mongo`) |
| `TFS_HOST` / `TFS_PORT` | `localhost` / `8501` |
| `MONGO_HOST` / `MONGO_PORT` / `MONGO_DB` | `localhost` / `27017` / `prod_counter` |
| `MODEL_NAME` | `ssd_mobilenet_v2` |

## API

Both endpoints take the same multipart form fields:

| Field | Required | Description |
|---|---|---|
| `file` | yes | The image to analyse (JPEG, RGB). |
| `threshold` | no | Minimum confidence score, between 0 and 1 inclusive. Defaults to `0.5`. Predictions scoring at or above it are kept. |

Invalid requests get a `400` with a JSON error, for example:

```json
{"error": "threshold must be between 0 and 1, got '1.5'"}
```

A request is invalid when `file` is missing or is not an image, or when `threshold` is not a number
between 0 and 1.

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
PYTHONPATH=. .venv/bin/python -m counter.entrypoints.main resources/images/cat.jpg 0.9
```

## Debug images

While Python runs without the `-O` flag, every request writes two annotated images to `tmp/debug/`:
all predictions, and the predictions over the threshold. `make clean` removes them.

## Troubleshooting

- **`Python >= 3.10 not found`**: install a newer Python or pass `PYTHON=/path/to/python` to `make install`.
- **Connection errors on Windows**: replace `localhost` with `127.0.0.1`, e.g. `make call HOST=127.0.0.1`.
- **Port already in use**: change it, e.g. `make services TFS_PORT=8502` and then `make run-prod TFS_PORT=8502`.

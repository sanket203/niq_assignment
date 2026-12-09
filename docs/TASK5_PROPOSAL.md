# Serving several models, by task (Task 5)

This document describes what I would change in this repository, setup and code, if it had to serve
several models, some of them trained internally and not public. Nothing here is implemented yet.

It is the repository half of a larger design. The platform around it (training and import pipelines,
the evaluation gate, the model registry and the serving cluster) is described in the separate
high-level design (HLD). This document covers what changes in `object-counter` so that it fits into that
platform, and in what order.

## 1. Assumptions

The platform serves models **by task**. A client asks for a task, and optionally for a specific model,
and the API routes the request to the model that currently serves that task. Two tasks and four models
to start, three of them trained internally:

| Model | Task | Origin | Public? | Enters the platform through |
|---|---|---|---|---|
| `shelf_products` | Object detection (default) | YOLO fine-tuned on NIQ's labelled shelf images; classes are product SKUs | **No** | Training pipeline, then the evaluation gate |
| `price_tags` | Object detection | YOLO fine-tuned on NIQ's labelled images of shelf-edge price labels | **No** | Training pipeline, then the evaluation gate |
| `image_quality` | Image classification | Public pretrained backbone fine-tuned on NIQ images labelled `usable`, `blurred`, `obstructed`, `not_a_shelf` | **No** | Training pipeline, then the evaluation gate |
| `image_classifier` | Image classification (default) | Pretrained classifier (for example an ImageNet model from torchvision or timm) | Yes | Import pipeline, then the evaluation gate |

Several private models, and two models per task, change what "the model" means everywhere in the
code:

- **A request names a task, a model, or both.** Each task has one default (`shelf_products`,
  `image_classifier`); the others are asked for by name, for example `model=price_tags`.
- **Each model has its own label map.** `shelf_products` and `price_tags` both return class ids from 0,
  meaning different things; the labels travel with each model's version, never in the code.
- **Each model has its own totals.** Counting price tags must not add to product counts, so totals are
  keyed by model (section 4.5).
- **Each model has its own versions, owner and evaluation criteria**, and is rolled out and rolled back
  on its own, by moving its alias in the registry.
- **A new model of an existing kind needs no new code.** `price_tags` reuses the YOLO encoder and
  decoder of `shelf_products`, and `image_quality` the classifier's. Adding one is a registered version
  plus a line in `models.yaml` (section 3.2).

The current model, SSD MobileNet v2 (COCO, TensorFlow), stays as a second detector during the
migration. It keeps the end-to-end tests meaningful, and running it beside the YOLO model proves that
two frameworks can serve the same task.

Every model reaches this repository the same way: as a **registered version that passed the evaluation
gate**, made of an ONNX (or SavedModel) artifact, a label map and a manifest. The repository never
trains, evaluates or registers a model; it reads registered versions and serves them.

**Licence.** Ultralytics distributes YOLOv5, YOLOv8 and YOLO11 under AGPL-3.0, and that covers fine-tuned
models too: using them without open-sourcing the whole project needs a paid Enterprise Licence. Either
that licence or a detector under a permissive licence must be chosen before the fine-tuned detector is
deployed. The manifest records the licence of every model.

## 2. What the current code assumes

| Assumption | Where | What breaks with the models above |
|---|---|---|
| One model, named by `MODEL_NAME` | `config.py`, `compose.yaml`, `scripts/tfserving-healthcheck.sh` | No way to choose the YOLO model or the classifier |
| One label map, the 80 COCO classes | `TFSObjectDetector.__build_classes_dict` | The YOLO model's class 17 is a product SKU, not "cat" |
| One input format: raw 8-bit RGB pixels, any size | `TFSObjectDetector.__to_np_array` | YOLO expects 640×640 letterboxed float32 in NCHW; the classifier 224×224 normalised float32 |
| One output format: the TF Object Detection API tensors | `TFSObjectDetector.__raw_predictions_to_domain` | YOLO returns one `[1, 4 + classes, anchors]` tensor without NMS; the classifier returns logits |
| One task | `ObjectDetector` is the only model port | Classification has no port, use case or endpoint |
| One runtime: TF Serving REST `:predict` | `TFSObjectDetector.predict` | ONNX models cannot be served by TF Serving |
| Totals keyed by class only | `object_counts(object_class)`, MongoDB index on `object_class` | Totals from different detectors are added together |
| The model is a public download | `scripts/download-model.sh` | Internal models need credentials and a registry |

## 3. Setup changes

### 3.1 Where models come from

- **Artifacts stay in private storage**, never in this repository and never at a public URL: the model
  registry (MLflow) with its artifact store, a private, versioned S3 bucket. A registered version is
  never overwritten.
- **Credentials come from the environment, never from the repository.** In the cloud the sync job runs
  with its own role (an IAM role, so there is no key at all). Locally, developers who may use internal
  models use their own AWS profile. Nothing secret goes into `compose.yaml`, the Makefile or a committed
  `.env` file.
- **`scripts/download-model.sh` becomes `scripts/sync-models.py`.** For each entry of `models.yaml`
  (below) it resolves the alias to a version in the registry, downloads that version's files from S3,
  checks the manifest's `sha256`, and writes them in the layout Triton expects, with a generated
  `config.pbtxt`. The public COCO model keeps its current download with its pinned checksum, so the repo
  still runs with no credentials at all.

### 3.2 One index file in the repository

`models.yaml` is committed and says which model serves each task. It names models and aliases only:
the artifacts and their per-version manifests live in the registry.

```yaml
# models.yaml: which registered model serves each task, and which are loaded.
tasks:
  object_detection: shelf_products        # default model for the task
  image_classification: image_classifier
models:
  - name: shelf_products                  # fine-tuned YOLO, internal: product SKUs
    alias: champion
  - name: price_tags                      # fine-tuned YOLO, internal: shelf-edge price labels
    alias: champion
  - name: image_quality                   # fine-tuned classifier, internal: is the photo usable?
    alias: champion
  - name: image_classifier                # public pretrained classifier, imported
    alias: champion
  - name: ssd_mobilenet_v2                # today's public model
    source: public                        # downloaded as today, no registry needed
```

Each registered version carries its own `model.yaml` manifest, written by the training or import
pipeline. The app reads the fields it needs to call the model and decode the answer; the rest records
where the model came from. A trained model:

```yaml
name: shelf_products
version: 7
task: object_detection
source:
  kind: trained                   # trained | imported
  base_weights: <pretrained YOLO checkpoint it was fine-tuned from>
  license: <recorded and approved>
format: onnx
runtime: triton
sha256: 3f1c...                   # of the artifact, checked on download and on load
input:  {encoding: rgb_float32_nchw, size: [640, 640], resize: letterbox, scale: 255}
output: {schema: yolo_v8, box_format: xywh_pixels, nms_iou: 0.45}
labels: labels.json               # product SKUs, inside the package
lineage: {dataset: s3://niq-datasets/shelf/v12, run_id: 8d1e..., git_sha: a1b2c3d}
metrics: {map50: 0.81, p95_latency_ms: 14}   # written by the evaluation gate
owner: shelf-vision-team
```

An imported public model uses the same fields and differs in `source`, `input` and `output`:

```yaml
name: image_classifier
version: 1
task: image_classification
source:
  kind: imported
  origin: torchvision             # or timm, Hugging Face ...
  upstream: efficientnet_b0 / IMAGENET1K_V1
  upstream_sha256: 7f5d...        # pinned; a changed upstream file is a new version
  license: <recorded and approved>
format: onnx
runtime: triton
sha256: 91ac...
input:
  encoding: rgb_float32_nchw
  size: [224, 224]
  resize: resize_then_center_crop
  normalise: {mean: [0.485, 0.456, 0.406], std: [0.229, 0.224, 0.225]}   # ImageNet
output: {schema: softmax_logits, top_k: 5}
labels: labels.json               # the upstream label set
metrics: {top1_niq_golden: 0.0}   # written by the evaluation gate on NIQ images, not taken from upstream
owner: platform-team
```

`price_tags` has the same shape as `shelf_products`, and `image_quality` the same `input` and `output`
as `image_classifier` with `source.kind: trained`.

### 3.3 Docker Compose

| Service | Today | Proposed |
|---|---|---|
| `model` | Downloads the COCO model with curl | `model-sync`: runs `sync-models.py` into the `models` volume. Gets `AWS_PROFILE` (with `~/.aws` mounted read-only) or role credentials from the environment. With no credentials it syncs only `source: public` models and says so. |
| `tfserving` | TF Serving 2.21 with one model | `triton`: NVIDIA Triton (Dynamo-Triton) with the `models` volume as model repository, serving ONNX and the TF SavedModel side by side. HTTP 8000, gRPC 8001. |
| health check | 1×1 prediction on one model | `GET /v2/models/<name>/ready` for every model in `models.yaml`, then one warm-up inference each |
| `api` | `TFS_HOST`, `MODEL_NAME` | `INFERENCE=triton`, `TRITON_URL=triton:8001`, `MODEL_INDEX=/models/models.yaml`; the `models` volume mounted read-only, so the API reads labels and manifests from the same files Triton serves |

During the migration both runtimes can run together. `INFERENCE=tfserving` keeps today's path.

### 3.4 Makefile

| Target | Runs |
|---|---|
| `make models` | `.venv/bin/python scripts/sync-models.py --index models.yaml --out <models volume>` |
| `make models PUBLIC_ONLY=1` | the same, public models only (no credentials) |
| `make test-models` | inference contract tests against the synced models (section 5) |
| `make db-migrate` | applies the numbered SQL files in `db/postgres/` that are not yet recorded (section 4.5) |

## 4. Code changes

The hexagonal split stays as it is. The domain still knows nothing about Triton, ONNX or YOLO; the
changes add a task (classification), make the model a parameter, and split today's TF Serving adapter
into parts that the manifest selects.

### 4.1 `counter/domain/models.py`

```python
@dataclass(frozen=True)
class ModelInfo:
    """Which model answered: name, version and task. Returned with every result."""
    name: str
    version: str
    task: str                       # "object_detection" | "image_classification"


@dataclass
class Classification:
    """One class an image classifier assigns to the whole image, with its score (0 to 1)."""
    class_name: str
    score: float


@dataclass
class CountResponse:
    model: ModelInfo                # new
    current_objects: List[ObjectCount]
    total_objects: List[ObjectCount]
```

`Box`, `Prediction` and `ObjectCount` do not change.

### 4.2 `counter/domain/ports.py`

```python
class ModelNotFound(ValueError):
    """The requested model does not exist, or does not serve the requested task."""


class ObjectDetector(ABC):          # existing port, now knows which model it is
    info: ModelInfo

    @abstractmethod
    def predict(self, image: BinaryIO) -> List[Prediction]: ...


class ImageClassifier(ABC):         # new port
    info: ModelInfo

    @abstractmethod
    def classify(self, image: BinaryIO) -> List[Classification]: ...


class ModelCatalog(ABC):
    """Resolves a model name, or the task's default when None, to a ready model of that task."""

    @abstractmethod
    def detector(self, name: Optional[str] = None) -> ObjectDetector: ...

    @abstractmethod
    def classifier(self, name: Optional[str] = None) -> ImageClassifier: ...

    @abstractmethod
    def models(self) -> List[ModelInfo]: ...


class ObjectCountRepo(ABC):         # totals are kept per model
    @abstractmethod
    def read_values(self, model: str, object_classes: Optional[List[str]] = None) -> List[ObjectCount]: ...

    @abstractmethod
    def update_values(self, model: str, new_values: List[ObjectCount]) -> None: ...


class CountRepoUnavailable(Exception):
    """The repository could not be reached. Entrypoints answer 503 instead of a generic 500."""
```

`ObjectDetectorError` becomes `ModelUnavailable` (same meaning, now for every task). `DebugImageWriter`
does not change.

### 4.3 `counter/domain/actions.py`

The use cases take the catalog instead of one detector, and an optional model name per call:

```python
class FindDetectedObjects:
    def __init__(self, catalog: ModelCatalog, debug_image_writer: Optional[DebugImageWriter] = None): ...

    def execute(self, image, threshold, model: Optional[str] = None) -> Tuple[ModelInfo, List[Prediction]]:
        detector = self.__catalog.detector(model)
        predictions = detector.predict(image)
        ...                                            # debug images and threshold as today
        return detector.info, valid_predictions


class CountDetectedObjects:
    def execute(self, image, threshold, model: Optional[str] = None) -> CountResponse:
        info, predictions = self.__find_detected_objects.execute(image, threshold, model)
        object_counts = count(predictions)
        self.__repo.update_values(info.name, object_counts)
        totals = self.__repo.read_values(info.name, [c.object_class for c in object_counts])
        return CountResponse(model=info, current_objects=object_counts, total_objects=totals)


class ClassifyImage:                                   # new use case
    def __init__(self, catalog: ModelCatalog): ...

    def execute(self, image, top_k: int = 5, model: Optional[str] = None) -> Tuple[ModelInfo, List[Classification]]:
        classifier = self.__catalog.classifier(model)
        return classifier.info, classifier.classify(image)[:top_k]
```

`CountDetectedObjects` now reads the totals of this image's classes only, not every stored class
(open finding 3 in `REVIEW.md`). That changes the response, so it goes in the same release as the new
`model` field and is announced to API consumers.

### 4.4 Adapters: `TFSObjectDetector` splits into four parts

Today one class does the transport, the input encoding, the output parsing and the label lookup, for
one model. Each becomes its own small, separately tested piece, chosen per model from its manifest:

```
counter/adapters/inference/
    manifest.py      ModelManifest dataclass; load(path) validates the fields the app needs
    clients.py       InferenceClient: infer(model, version, inputs) -> outputs
                       TritonGrpcClient      Open Inference Protocol (KServe V2) over gRPC
                       TfServingRestClient   today's call, kept for INFERENCE=tfserving
    encoders.py      encode(image, input_spec) -> (tensor, transform)
                       RgbUint8Encoder       today's to_rgb + np.asarray (SSD)
                       LetterboxEncoder      YOLO: resize keeping aspect, pad to 640x640, /255, NCHW
                       CenterCropEncoder     classifier: resize, centre crop 224, ImageNet mean/std
    decoders.py      decode(outputs, output_spec, labels, transform) -> domain objects
                       TfOdApiDecoder        today's parser, moved unchanged
                       YoloDecoder           YOLOv8 output: scores, NMS, undo the letterbox
                       SoftmaxDecoder        classifier logits -> Classifications, best first
    models.py        CodecDetector(ObjectDetector), CodecClassifier(ImageClassifier):
                       encoder + client + decoder + labels + ModelInfo
    catalog.py       ManifestModelCatalog(ModelCatalog): reads models.yaml and each manifest,
                       builds and caches one CodecDetector or CodecClassifier per model
    fakes.py         FakeModelCatalog with FakeObjectDetector and FakeImageClassifier (dev, tests)
```

The `transform` returned by the encoder records the scale and padding applied, so the decoder can map
YOLO's boxes back to fractions of the **original** image, which is what `Box` promises today.

`YoloDecoder` is the only new numerical code. Its core:

```python
def decode(self, outputs, spec, labels, transform) -> List[Prediction]:
    raw = outputs["output0"][0].T                        # [anchors, 4 + classes]
    boxes_xywh, class_scores = raw[:, :4], raw[:, 4:]
    class_ids = class_scores.argmax(axis=1)
    scores = class_scores.max(axis=1)
    keep = scores >= spec.min_score                      # a low floor; the user's threshold is applied in the domain
    boxes = xywh_to_xyxy(boxes_xywh[keep])
    kept = non_max_suppression(boxes, scores[keep], class_ids[keep], iou=spec.nms_iou)
    return [Prediction(class_name=labels[int(class_ids[keep][i])],
                       score=float(scores[keep][i]),
                       box=transform.to_original_fraction(boxes[i]))
            for i in kept]
```

Two details carry over from today's adapter:

- **Parsing happens inside the error handling.** Today `__raw_predictions_to_domain` runs outside the
  `try` in `TFSObjectDetector.predict`, so a malformed reply or an unknown class id gives a 500 instead
  of a 502. `CodecDetector.predict` wraps client, decoder and label lookup, and raises `ModelUnavailable`
  for any of them.
- **Labels are found next to the manifest**, not through a path relative to the working directory
  (open finding 6 in `REVIEW.md`).

New dependencies: `tritonclient[grpc]` for the client, and nothing else; NMS and the letterbox are a
few lines of numpy.

### 4.5 `counter/adapters/count_repo.py` and the database

Totals are keyed by `(model, object_class)` in all three repositories.

- **In memory:** the dict key becomes `(model, object_class)`, and a lock guards updates (open finding 13).
- **MongoDB:** documents gain a `model` field. The unique index becomes `(model, object_class)`, and
  existing documents are backfilled with the model that produced them:

  ```python
  collection.update_many({"model": {"$exists": False}}, {"$set": {"model": "ssd_mobilenet_v2"}})
  collection.drop_index("object_class_1")
  collection.create_index([("model", 1), ("object_class", 1)], unique=True)
  ```

- **PostgreSQL:** a second migration file. Existing rows were all produced by the COCO model, so they
  are kept and labelled with it:

  ```sql
  -- db/postgres/002_totals_per_model.sql
  ALTER TABLE object_counts ADD COLUMN model TEXT NOT NULL DEFAULT 'ssd_mobilenet_v2';
  ALTER TABLE object_counts ALTER COLUMN model DROP DEFAULT;
  ALTER TABLE object_counts DROP CONSTRAINT object_counts_pkey;
  ALTER TABLE object_counts ADD PRIMARY KEY (model, object_class);
  ```

Today the SQL files run only when the PostgreSQL volume is empty, so an existing database would never
get the second file. `make db-migrate` applies the files not yet recorded in a `schema_migrations`
table. A tool (Alembic, Flyway or yoyo-migrations) does the same, and is worth it once there are more
than a few migrations.

Each repository also turns its driver's connection errors into `CountRepoUnavailable`, so a database
outage gets a `503` with a JSON error instead of today's generic 500.

### 4.6 `counter/config.py`

```python
ENV_DEFAULTS = {
    "dev":  {"INFERENCE": "fake",   "COUNT_REPO": "memory", "DEBUG": "true"},
    "prod": {"INFERENCE": "triton", "COUNT_REPO": "mongo",  "DEBUG": "false"},
}

INFERENCE = {
    "fake":      FakeModelCatalog,
    "tfserving": lambda: ManifestModelCatalog(_model_index(), TfServingRestClient(...)),
    "triton":    lambda: ManifestModelCatalog(_model_index(), TritonGrpcClient(_triton_url(), _timeout())),
}
```

`OBJECT_DETECTOR` is replaced by `INFERENCE`; the old value `tfs` is still accepted for one release and
mapped to `tfserving` with a warning. New settings: `MODEL_INDEX` (path to `models.yaml`),
`TRITON_URL`, and `INFERENCE_TIMEOUT` (today's `TFS_TIMEOUT`, which stays as an alias). An unknown
model name in `models.yaml`, a missing manifest or a manifest whose task does not match the index stops
the application at startup, as invalid settings do today.

### 4.7 `counter/entrypoints/webapp.py`

| Route | Status | Body |
|---|---|---|
| `GET /v1/models` | new | `{"models": [{"name", "version", "task"}], "defaults": {"object_detection": "shelf_products", ...}}` |
| `POST /v1/tasks/object-detection` | new | form `file`, `threshold`, optional `model` (for example `price_tags`) → `{"model": {...}, "predictions": [...]}` |
| `POST /v1/tasks/image-classification` | new | form `file`, optional `top_k` (default 5), optional `model` → `{"model": {...}, "classifications": [...]}` |
| `POST /predictions` | kept | same as `/v1/tasks/object-detection`; the added `model` field does not break clients, because the response is already an object |
| `POST /object-count` | kept | optional `model`; the response gains `model`, and `total_objects` lists this image's classes only |
| `GET /health`, `GET /ready` | new | process up; catalog loaded, Triton and the repository reachable. Replaces the "GET / answers 404" health check |

Errors: unknown model, or a model that does not serve the route's task, gives `400` with the available
names; `ModelUnavailable` gives `502` as today; `CountRepoUnavailable` gives `503`. `parse_top_k` joins
`parse_threshold` in `validation.py`.

### 4.8 `counter/entrypoints/main.py`

Adds `--model NAME` and `--task {object-detection,image-classification,object-count}` (default
`object-count`, so today's command line works unchanged).

## 5. Tests

| Level | What | Needs |
|---|---|---|
| Unit | Encoders: shapes, dtype, letterbox padding and its inverse | nothing |
| Unit | Decoders against **recorded replies** for each output schema (one per model, saved under `tests/data/replies/`): known boxes, classes and scores come out | nothing |
| Unit | `ManifestModelCatalog`: default per task, unknown model, task mismatch, invalid manifest stops startup | nothing |
| Unit | Use cases and routes with `FakeModelCatalog`, including `/v1/models`, both task routes and the error codes | nothing |
| Contract | One suite run against all three repositories: per-model totals, unknown classes omitted, `[]` returns nothing (closes open finding 2) | MongoDB, PostgreSQL |
| Integration | The two migrations on a database holding today's data: rows kept and labelled `ssd_mobilenet_v2` | PostgreSQL, MongoDB |
| Model (`make test-models`) | Each synced model answers through Triton with the expected output shape, and its decoder output matches the recorded reply for the sample images | Triton and the synced models |
| End-to-end | Today's 17 tests on `ssd_mobilenet_v2` unchanged, plus classification and model selection | The whole stack |

Tests that need internal models run only where the credentials are (a protected CI job). Everything
else, the end-to-end tests on the public COCO model included, runs without them, so a new developer or
an outside reviewer can still run every target in the README.

## 6. Order of work

Each step is one pull request, keeps the existing tests green, and can ship on its own.

| # | Change | Proves |
|---|---|---|
| 1 | Split `TFSObjectDetector` into `TfServingRestClient`, `RgbUint8Encoder`, `TfOdApiDecoder`; parsing inside the error handling; labels next to the model | Same e2e results; a malformed reply now gives 502 |
| 2 | `ModelInfo`, `ModelCatalog`, `ManifestModelCatalog` on TF Serving; `models.yaml`; `model` in every response; `GET /v1/models` | The app is driven by the index, with one model |
| 3 | Totals per model in all three repositories; migrations and `make db-migrate`; repository contract tests; `CountRepoUnavailable` → 503 | Existing totals survive the upgrade |
| 4 | Triton in Compose; `TritonGrpcClient`; SSD served from Triton's TensorFlow backend | Same e2e results on the new runtime |
| 5 | Image classification: port, `ClassifyImage`, `CenterCropEncoder`, `SoftmaxDecoder`, route; the public classifier synced as a public model | A second task, no credentials needed |
| 6 | Internal models: `sync-models.py` against the registry and S3; credentials from the environment; `LetterboxEncoder`, `YoloDecoder`; `shelf_products`, `price_tags` and `image_quality` synced, and `shelf_products` becomes the default for object detection | Three internal models served next to the public ones, two of them for the same task, with separate totals |
| 7 | Move the HTTP layer from Flask to FastAPI: the routes of section 4.7 as FastAPI routes with typed request and response models; async calls to Triton and the count store; image decoding in a thread pool; uvicorn workers instead of gunicorn threads | Same tests above the HTTP layer pass unchanged; more requests in flight per worker; an OpenAPI spec for clients |

Steps 1 to 5 need no access to internal models, so they can be built and reviewed by anyone.

**Why FastAPI, and why last.** The gateway spends most of each request waiting on Triton and the count
store. An async framework keeps many such requests open per worker, where Flask holds one per thread
(2 workers × 4 threads today). Typed models also replace the hand-written checks in `validation.py` and
publish an OpenAPI spec for client teams. The gain needs async clients all the way down (the Triton
gRPC client, the database drivers), and CPU-bound image decoding must run off the event loop. It comes
last because the current load does not need it, and thanks to the hexagonal design only
`counter/entrypoints/` changes: the domain, the adapters' logic and their tests stay as they are.

## 7. Out of scope for this repository

Training and fine-tuning, importing public models, the evaluation gate, the model registry and its
promotion rules, and the production serving cluster (KServe, autoscaling, canary) belong to the
platform described in the high-level design (HLD). This repository depends on one contract with them: a
registered version that passed the evaluation gate, with an artifact, a label map and a manifest.

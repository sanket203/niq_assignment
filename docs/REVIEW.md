# Code review and proposed improvements (Task 3)

This review covers the supplied code as it was received: the `counter` package, its tests, the README
and the setup scripts. Every module was read, and the application was run against the real model
(TensorFlow Serving) with MongoDB and PostgreSQL. The performance figures below were measured on that
setup. The numbers in the "Change" column refer to the entries of [CHANGES.md](../CHANGES.md), which
give the details and how each fix was verified.

## Summary

The architecture is sound. The domain is separated from the infrastructure by two ports
(`ObjectDetector` and `ObjectCountRepo`), the use case can be tested without TF Serving or a database,
and adding the PostgreSQL adapter (Task 2) did not touch the domain.

The problems were at the edges:

- **Configuration** crashed on common settings and could not combine the real model with in-memory
  storage.
- **Input** was not validated, so bad requests gave `500` errors, or `200` with wrong counts.
- **Adapters** opened a new database connection on every call and could store duplicate rows.
- **Security**: a debugger that can run code was reachable from the network, and users' images were
  written to disk in every environment.
- **Setup** took several manual steps, and the README pointed to the wrong model.

Most of these are fixed. The open findings are listed at the end, with a proposed order.

## Findings that were fixed

### Bugs

| Finding | Impact | Change |
|---|---|---|
| `TFS_PORT` and `MONGO_PORT` read from the environment as strings | `TypeError` from `MongoClient` on the first request whenever the port was set | 2 |
| `config.py` built a function name from `ENV` and looked it up in `globals()` | `ENV=get` recursed forever; an unknown or capitalised `ENV` gave a bare `KeyError`; the detector and the storage could only be switched together | 3 |
| No validation of `threshold` or `file` in the API | `threshold=abc` or a non-image gave `500`; `threshold=5` or `nan` gave `200` with empty or wrong counts | 4 |
| No validation in the command-line runner | Tracebacks for every bad argument; out-of-range thresholds silently accepted | 6 |
| Pixel array built by reshaping to 3 channels | Greyscale, palette, transparent, CMYK and 16-bit images crashed with `cannot reshape` | 12 |
| Debug images saved as JPEG without conversion | Transparent PNGs crashed when saving the debug image | 12 |
| MongoDB upsert without a unique index | Two concurrent requests adding the same new class could create two documents for it | 8 |

### Security and privacy

| Finding | Impact | Change |
|---|---|---|
| Flask development server on `0.0.0.0` with `debug=True` | Anyone who could reach the port and get past the debugger PIN could run code on the server | 11 |
| No upload size limit | Any request size read into memory, then expanded about 35× into JSON for TF Serving | 11 |
| No timeout or status check on the TF Serving call, and no check of the detections in its reply | A hung TF Serving held a request indefinitely; error replies and unreadable detections surfaced as `KeyError` and `500` | 11, 19 |
| Debug images of every upload written to `tmp/debug/` in every environment | Users' images stored on disk in production | 10 |
| Model downloaded over plain HTTP with no checksum | The model could be altered in transit without detection | 13 |

### Performance and reliability

| Finding | Impact | Change |
|---|---|---|
| Pixels converted one by one (`getdata()`) | About 124 ms per request for a 640×361 image; now 20× faster | 12 |
| New `MongoClient` on every call, never closed | Two new connections per request | 8 |
| One database round trip per detected class | Latency grew with the number of classes in an image | 9 |
| Only Flask's development server | Not meant for production; now gunicorn in Docker | 13 |
| First prediction after TF Serving starts took about 8 s | The first request after startup could time out; the health check now waits for a warm-up prediction | 14 |

### Architecture and readability

| Finding | Impact | Change |
|---|---|---|
| The domain imported Pillow and `debug.py`, and checked `__debug__`, which is always true | Broke the hexagonal rule; debug images could not be turned off | 10 |
| Few docstrings | Readers had to read each body to learn what a function takes and returns | 7 |

### Setup and documentation

| Finding | Impact | Change |
|---|---|---|
| No task runner; README linked a different model (Open Images on Kaggle, not COCO); Linux-only `lscpu`; `chmod 777` | Setup was manual and partly wrong | 1, 16 |
| No way to run the whole stack with one command | Several tools and terminals needed; Windows needed WSL | 13, 15 |
| `pytest` ran unit and integration tests together; integration tests skipped silently when a database was down | A skipped run looked like a pass | 15 |

### Tests

| Finding | Impact | Change |
|---|---|---|
| No tests for the real adapters | Database behaviour (upserts, concurrency) was untested | 5, 8 |
| No tests for the command-line runner or the error paths | Bad input was never exercised | 4, 6, 11 |
| `Mock()` without a spec in the use-case tests | A test could call a method the port does not define and still pass | 4 |
| No end-to-end test through API, TF Serving and database | The full path was checked only by hand | 17 |

## Open findings and proposals

Ordered by priority. Effort: **S** is under half a day, **M** is one to two days, **L** is more.

| # | Finding | Why it matters | Proposal | Effort |
|---|---|---|---|---|
| 1 | No CI | Tests and checks run only when someone remembers | GitHub Actions: unit tests and a linter (ruff) on every push; integration tests with service containers; E2E nightly | M |
| 2 | The three repositories disagree on edge cases: for an unknown class `CountInMemoryRepo` returns `None` while the others leave it out; for `read_values([])` MongoDB returns every class while the others return none | Behaviour changes with the storage chosen | Define the semantics in the `ObjectCountRepo` port and run one contract test suite against all three adapters | S |
| 3 | `/object-count` reads every stored total on every request | Fine for 80 COCO classes, but the response and the query grow with the number of classes; a retail catalogue has thousands of products | Return totals only for the classes in this image (`read_values(classes)` already supports it) and add `GET /object-counts` with paging. This changes the API, so agree it with the consumers first | M |
| 4 | The image is sent to TF Serving as a JSON list of pixel values | About 35× the image size (94 KB JPEG → 3.2 MB of JSON), parsed on both sides | Use gRPC with a tensor, or export the model with an encoded-image input and send the JPEG bytes as base64 (`{"b64": ...}`). The current export takes raw pixels only, so the second option needs a re-export | M |
| 5 | No request id in the logs, no metrics, and health checks rely on `GET /` answering 404 (`print()` was replaced by logging in change 18) | Hard to operate and to debug in production | A request id in every log line; latency and error metrics per model; `/health` and `/ready` endpoints | M |
| 6 | The COCO label map is opened with a path relative to the working directory | `ENV=prod` works only when started from the repository root | Resolve it from the module's location, as `debug.py` now does for its font | S |
| 7 | EXIF orientation is ignored | Phone photos stored sideways are sent to the model sideways, which lowers accuracy | Apply `ImageOps.exif_transpose` when decoding | S |
| 8 | `debug.py` places the label using the text width as its height, and uses fixed file names | Labels are misplaced; concurrent requests overwrite each other's debug images | Use `textbbox` for the height; add a request id to the file names | S |
| 9 | `count()` uses `map`/`reduce` with a module-level `__` helper; `over_threshold` returns a lazy `filter` | Harder to read than needed; a lazy result can be consumed only once | `collections.Counter`; return a list | S |
| 10 | Type hints are incomplete (`List[str] = None` instead of `Optional[List[str]]`) and nothing checks them | Type errors are found at run time | Complete the hints; run mypy in CI | S |
| 11 | Test dependencies are in `requirements.txt`, so the production image contains pytest; transitive dependencies are not pinned | Larger image; builds can change without a code change | `requirements-dev.txt` for tests; a lock file with hashes (pip-tools) | S |
| 12 | No authentication, TLS or rate limiting | Acceptable while the API listens on 127.0.0.1 only, but not before exposing it | A reverse proxy or API gateway in front, with TLS, authentication and rate limits | M |
| 13 | `CountInMemoryRepo` is not thread-safe | Lost updates under concurrent requests; it is used only in development and tests | A lock around the update, or document it as single-threaded | S |
| 14 | The threshold is inclusive (`score >= threshold`) while the assignment says "exceed" | Differs only for a score exactly equal to the threshold | Kept as is and documented (change 4); confirm with the product owner | S |
| 15 | The `tensorflow/serving` image is published for amd64 only | Runs under emulation on Apple Silicon, untested | Test on arm64, or document it as unsupported | S |

## Proposed next steps

1. **Make the tests automatic:** contract tests for the repositories (2) and CI (1), which runs the
   unit, integration and end-to-end tests. Everything after this is safer to change.
2. **Make it operable:** logging, metrics and health endpoints (5), and the label map path (6).
3. **Prepare for scale:** the totals API (3) and the image payload (4), together with the move to
   several internal models, which is covered in [TASK5_PROPOSAL.md](TASK5_PROPOSAL.md) (Task 5).
4. **Small fixes** as they come up: 7 to 11, 13 and 15.
5. **Before exposing the API:** authentication, TLS and rate limits (12).

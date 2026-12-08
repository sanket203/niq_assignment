# Changes

What was changed in the supplied code, why, and how each change was verified.
Newest entries first. The baseline is the original `object-counter-main.zip`.

## Overview

| # | Change | Assignment task | Commit |
|---|---|---|---|
| 3 | [Choose the object detector and the count repository independently](#3-choose-the-object-detector-and-the-count-repository-independently) | 4 (improvement) | `ccb1038` |
| 2 | [Fix crash when a port is set through the environment](#2-fix-crash-when-a-port-is-set-through-the-environment) | 4 (improvement) | `fda66b2` |
| 1 | [Automated setup: Makefile and README](#1-automated-setup-makefile-and-readme) | 4 (improvement) | `b71e018` |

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
- The `model`, `services` and `run-prod` targets were checked with a dry run (`make -n`) only.
  They have **not yet been run against real containers**.

**Files.** `Makefile`, `README.md`, `.gitignore`

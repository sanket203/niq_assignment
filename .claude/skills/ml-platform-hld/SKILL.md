---
name: ml-platform-hld
description: Write a high-level design (HLD) for a platform that trains or imports ML models, admits them through an evaluation gate, and serves them by task.
---

# ML platform high-level design

Use this skill to produce a high-level design document for a platform that trains, fine-tunes or imports machine-learning models, accepts only those that meet agreed criteria, and serves them to applications by task. The output is an HLD: components, flows, contracts, data, non-functional requirements and decisions. It contains **no code snippets**; code-level changes belong in a separate low-level design (LLD) that the HLD links to.

## 1. Gather the inputs first

Read whatever the user provides (existing code, docs, reviews) before writing. Then establish, asking only what you cannot find:

- **Current system**: what serves models today, and every place it assumes a single model (model name, label map, input format, output parser, runtime, storage keys).
- **Tasks and models**: for each model, its name, task (object detection, classification, ...), origin (trained, fine-tuned or imported public), whether it is public or internal, and its framework. Aim for at least two tasks, two models on one task, and several internal models, so the design is visibly generic.
- **Cloud and managed services**: which cloud, and which parts the user wants managed (for example "SageMaker only for training"). Respect such scoping exactly.
- **Constraints**: confidentiality, licences, existing team skills, latency and volume expectations.
- **Related documents**: the LLD or repository proposal this HLD will point to for code.

If an input is missing and the user is not available, state the assumption in the Assumptions section and carry on.

## 2. Design principles to apply

These are the backbone of the design. State them in the document and make every section consistent with them.

1. **A model is a package**: artifact + labels + a manifest declaring task, input, output, origin, licence, lineage. Every component reads the manifest; nothing hard-codes a model.
2. **One way into production**: training or import → evaluation gate → registry → alias. Nothing deploys any other way.
3. **The evaluation gate is the only writer to the registry.** It recomputes metrics from the exported artifact (the file that will be served), loads it in the real production runtime, and rejects anything that fails any criterion. Failed candidates are never registered.
4. **Versions are immutable; aliases are the deployment.** Promote and roll back by moving an alias (`champion`, `challenger`); keep the previous version loaded so rollback takes seconds.
5. **Acceptance is not promotion.** The gate applies absolute criteria ("good enough to exist"); promotion compares with the current champion, then canary or shadow, then human approval.
6. **One serving protocol for every framework** (Open Inference Protocol / KServe V2 over gRPC with binary tensors), so clients never change when a framework does.
7. **Serve by task.** Clients name a task and optionally a model; each task has a default model.
8. **Separate everything per model**: labels, versions, evaluation criteria, owner, alerts and any business state (for example running totals keyed by model and class).
9. **Everything traceable**: every response names model and version; every version names its data, code, evaluation and licence.
10. **Training and serving are separated by the registry only**, so each side can change platform without touching the other.

## 3. Document structure (use these sections, in this order)

Title: `<System>: High-Level Design`. Under the title: status, type (HLD), and links to the LLD and any review.

1. **Purpose and scope**: what the platform does; explicit in-scope and out-of-scope lists (out of scope includes class-level design, pointing to the LLD).
2. **Context and assumptions**: today's system and its single-model assumptions; a table of models (model, task, origin, public?); constraints (confidentiality, framework freedom, licences, cloud and managed-service scope).
3. **Design principles**: numbered, from section 2 above.
4. **Architecture overview**: one diagram plus a short paragraph walking through it (see section 4 of this skill).
5. **Components and responsibilities**: one table (component, responsibility, proposed technology). Include at least: data lake, labelling, training pipelines, import pipeline, experiment tracking, evaluation gate, model registry, promotion pipeline, model sync, inference runtime, gateway API, business-state store, async/batch workers, monitoring.
6. **Key flows** as numbered steps: onboarding a model (train or import → gate → register or reject); promotion and rollback; online inference; bulk and batch; feedback and retraining.
7. **Model package contract**: a table of manifest fields (field, what it declares, example). Say that a new model of a known kind needs no code, and a new input or output format needs one new pre/post-processing component. Point to the LLD for example manifests.
8. **Data and storage**: table (data, store, who accesses it, retention). Make explicit that the registry is metadata in a database plus files in a private, versioned object store, accessed through the registry; that golden sets are frozen and excluded from training; and that image bytes never go into logs.
9. **Interfaces**: table of interfaces between components (client API, inference protocol, registry API, model repository, telemetry), described by purpose, not by endpoint code.
10. **Evaluation and acceptance criteria**: one table with a column per model family (overall quality, worst segment, key classes, calibration, latency, memory, package/licence). Mark numbers as placeholders for owners to agree. Explain golden-set handling and acceptance vs promotion.
11. **Non-functional requirements**: table (quality, target, how the design meets it) for availability, latency, scale, isolation, rollback time, traceability, security and privacy, portability, cost. Targets are proposals to agree.
12. **Security and compliance**: one identity per workload with least privilege (who may create candidates, registry versions, alias moves); no secrets in repositories; private encrypted versioned storage; only the gateway exposed (TLS, auth, rate limits); licence check in the gate; audit of registrations and alias moves.
13. **Deployment view**: table of environments (local, staging, production) and what runs where; a paragraph on where training runs and how it is isolated from serving.
14. **Observability and feedback**: per-model metrics and alerts, structured logs with request ids, sampled prediction logging, drift detection, feedback to labelling, health and readiness.
15. **Technology choices and trade-offs**: table (concern, recommended, alternatives, why and cost), then a short build-vs-buy paragraph stating the decision.
16. **References**: vendor documentation for every external claim.

## 4. The architecture diagram

One diagram, read in a glance, title stating the finding (for example "Only models that pass evaluation reach the registry"). Show:

- Top: data and labelling → training/import → **evaluation gate** (accent) with a pass arrow to the registry and a dashed fail arrow back ("not registered, back to owner").
- Middle: model registry with its storage drawn explicitly: metadata database and object-store artifact store.
- Bottom: gateway API → inference runtime (protocol on the arrow), artifact store → runtime labelled "on alias move: synced", gateway → monitoring, monitoring → data ("relabel, retrain"), clients into the gateway.
- Each box: a name and two or three short lines saying what it does. Label edges with what flows on them.

Update the diagram whenever a decision changes a box (for example the training platform).

## 5. Default technology choices

Use these unless the user's context says otherwise, and verify the current state of each with a web search before stating it (products get renamed and licences change):

| Concern | Default | Why |
|---|---|---|
| Model format | ONNX, with an export-parity check | Portable across runtimes |
| Inference runtime | Triton (now NVIDIA Dynamo-Triton) | Many frameworks, dynamic batching, several models per GPU |
| Serving orchestration | KServe | Canary traffic split, autoscaling, Open Inference Protocol |
| Registry and tracking | MLflow with aliases (stages are deprecated) | Open source; metadata in PostgreSQL, files in object storage |
| Training | Managed jobs on the user's cloud (for example SageMaker Training and Processing jobs with Pipelines, own containers, managed spot with checkpoints) | GPUs only while jobs run |
| Gateway framework | Keep the existing framework; propose an async framework (for example FastAPI) for when concurrency requires it | I/O-bound gateway; the move touches only the HTTP layer in a hexagonal design |

Default decision for build vs buy: **managed for training, self-hosted for serving**, with the registry as the only boundary.

## 6. Pitfalls to address explicitly

- **Licences of pretrained models.** Check each model family's licence; some popular detectors are under copyleft licences that cover fine-tuned weights. Record the licence in the manifest and make the gate enforce it. Raise it under Constraints.
- **Public benchmark scores.** Never accept them; evaluate imported models on the user's own golden sets.
- **Export drift.** The served file must be the evaluated file; evaluate in the production runtime.
- **Shared state across models.** Key business state by model; plan a backfill for existing data.
- **Calibration and thresholds.** A single global threshold is meaningless across models; record a recommended default per model.
- **Credentials.** Workload roles and a secret manager; nothing secret in compose files, Makefiles or committed env files.

## 7. Writing rules

- HLD level only: no code blocks, no class or function names except as pointers to the LLD. Use tables for comparisons and numbered lists for flows.
- Keep the same model names, task names and aliases in every section, the diagram and the LLD.
- When a decision changes (a cloud service, a framework, an extra model), update every section it touches: context, components, flows, data, security, deployment, technology table and the diagram.
- State placeholders as placeholders; name assumptions as assumptions.
- Cite vendor documentation for external claims in References.
- Deliver it as a document the user can edit and share, and keep any LLD in the user's repository consistent with it.

## 8. Final check before handing over

- [ ] Every principle in section 3 is reflected in components, flows and security.
- [ ] The gate is the only path into the registry, in text and diagram.
- [ ] Registry storage (database + object store) is explicit.
- [ ] Several internal models, and two models on one task, appear in the assumptions.
- [ ] Managed-service scope matches what the user asked, everywhere.
- [ ] No code snippets; the LLD is referenced for code.
- [ ] Licences (constraints), export drift (evaluation gate) and per-model state (data and storage) are addressed.
- [ ] No roadmap, risks or open-questions sections.
- [ ] NFR targets and evaluation thresholds are marked as proposals.

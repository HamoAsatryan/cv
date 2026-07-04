# STORAGE SYSTEM DESIGN — Event Storage System

> Engineering design document. No code. Design-only.
>
> **Scope**: Persistence for the existing Event System.
> **Status**: Proposed (not yet implemented).
> **Constraints honored**: Preserves the current MVP; SOLID; Clean Architecture; storage is replaceable without changing the Event System; SQLite is the first implementation only; PostgreSQL / ClickHouse / Redis / Kafka are supported through the same abstraction.

---

## 0. Context and Preconditions

### 0.1 What already exists (the Event System)

| Module | Responsibility |
|--------|----------------|
| `event.py` | Immutable `Event` base dataclass. Owns identity (`event_id: UUID`), `timestamp` (UTC), `event_type`, `source`, `payload`, `metadata`. Already provides `to_dict` / `from_dict` / `to_json` / `from_json` and a `validate_payload()` extension hook. |
| `event_types.py` | Concrete events: `EventType` enum (`entry`, `exit`, `purchase`), `CVEvent`, `EntryEvent`, `ExitEvent`, `PurchaseEvent`. |
| `event_bus.py` | `EventBus` abstract interface: `publish`, `subscribe`, `unsubscribe`, `get_subscribers`. |
| `local_event_bus.py` | `LocalEventBus`, in-process, type-keyed dispatch. Swallows subscriber exceptions and logs them. |
| `run_mvp.py` | Composition root. Creates one `LocalEventBus` and injects it into `process_entrance` and `process_indoor`. |

### 0.2 Hard rule

The four Event System modules (`event.py`, `event_types.py`, `event_bus.py`, `local_event_bus.py`) and the CV pipelines are **not modified** by this design. The Storage System attaches to the Event System from the *outside*, as a subscriber, and is wired only at the composition root (`run_mvp.py`) in a later implementation step.

### 0.3 Note

`EVENT_SYSTEM_DESIGN.md` referenced in the task is not present in the repository. This design was therefore derived from the actual source of the Event System plus `PLATFORM_ARCHITECTURE.md`, `RFC-0001-EVENT-MODEL.md`, and `IMPLEMENTATION_PLAN_V2.md`. The RFC defines the event lifecycle stage **"6. Storage: Persisted for historical analysis"** and **"7. Archival"** — this document specifies stage 6 and prepares stage 7.

---

## 1. Overall Architecture

The Storage System is a **Clean Architecture adapter layer** that sits between the Event System and one or more physical databases. It never leaks database concerns into the domain, and it never requires the domain (events) to know that persistence exists.

```
        ┌──────────────────────────────────────────────────────────┐
        │                      EVENT SYSTEM (unchanged)              │
        │                                                            │
        │   Producers ──publish──► EventBus ──dispatch──► Subscribers│
        └───────────────────────────────────────┬──────────────────┘
                                                 │  (Event objects)
                                                 ▼
        ┌──────────────────────────────────────────────────────────┐
        │                 STORAGE SYSTEM (this design)               │
        │                                                            │
        │  ┌──────────────────┐   subscribes to bus, forwards events│
        │  │ PersistenceBridge│───────────────────────────┐         │
        │  └──────────────────┘                            ▼         │
        │                                        ┌────────────────┐  │
        │   DOMAIN PORT (abstraction)            │ EventRepository│  │  ← interface
        │                                        │   (abstract)   │  │
        │                                        └───────┬────────┘  │
        │                                                │           │
        │   ADAPTER (implementation)             ┌───────▼────────┐  │
        │                                        │ SQLiteEvent    │  │  ← first impl
        │                                        │ Repository     │  │
        │                                        └───────┬────────┘  │
        │                                                │           │
        │   INFRASTRUCTURE                       ┌───────▼────────┐  │
        │                                        │ ConnectionMgr, │  │
        │                                        │ Schema, Mapper │  │
        │                                        └───────┬────────┘  │
        └────────────────────────────────────────────────┼──────────┘
                                                          ▼
                                                   events.db (SQLite)
```

**Dependency direction (Clean Architecture):**

```
Event (domain, innermost)
   ▲
   │ depends on
EventRepository port (abstraction)
   ▲
   │ implemented by
SQLiteEventRepository (adapter)
   ▲
   │ uses
SQLite infrastructure (connection, schema, mapper)
```

All arrows point **inward**. Concrete storage depends on the abstraction; the abstraction depends only on the domain `Event`; the domain depends on nothing in the Storage System. This is the Dependency Inversion Principle applied end-to-end.

---

## 2. Responsibilities

### 2.1 Responsibilities the Storage System OWNS

- Durable persistence of every `Event` published on the bus.
- Retrieval of events by id, type, time range, source, and correlation.
- Ordered replay of persisted events back onto an `EventBus`.
- Atomic batch writes with transactional guarantees.
- Idempotent writes (a re-delivered event never duplicates a row).
- Crash recovery to a consistent state.
- Schema creation / migration / versioning for its own tables.
- Backend-agnostic serialization of events.

### 2.2 Responsibilities the Storage System does NOT own (separation of concerns)

- Event definition, validation, dispatch — owned by the Event System.
- Analytics / aggregation — owned by the (future) Analytics Layer, which *reads* from this layer.
- Business rules — owned by the (future) Business Logic Layer.
- Video I/O — owned by the Data Ingestion / Processing Layers.

Each responsibility is a single reason to change → **Single Responsibility Principle**.

---

## 3. Folder Structure

New, self-contained package. Nothing outside it is touched except the composition-root wiring in `run_mvp.py` (later step).

```
storage/
├── __init__.py                 # Public exports only (facade surface)
├── ports/
│   ├── __init__.py
│   ├── event_repository.py     # EventRepository (ABC) — the storage abstraction
│   ├── query.py                # EventQuery, Page, SortOrder value objects
│   └── errors.py               # Storage exception hierarchy (domain-level)
├── serialization/
│   ├── __init__.py
│   ├── serializer.py           # EventSerializer (ABC)
│   └── json_serializer.py      # JsonEventSerializer (reuses Event.to_dict/from_dict)
├── bridge/
│   ├── __init__.py
│   └── persistence_bridge.py   # PersistenceBridge: EventBus subscriber → repository
├── sqlite/
│   ├── __init__.py
│   ├── connection.py           # SQLiteConnectionManager (pooling, PRAGMAs, threads)
│   ├── schema.py               # DDL + schema_version metadata
│   ├── migrations.py           # Forward-only migration runner
│   ├── mapper.py               # Row ⇄ Event mapping
│   └── sqlite_repository.py    # SQLiteEventRepository (first implementation)
├── factory.py                  # StorageFactory: config → EventRepository
└── README.md                   # Usage + backend matrix

tests/storage/                  # Mirrors the package (see §23)
├── test_event_repository_contract.py
├── test_sqlite_repository.py
├── test_persistence_bridge.py
├── test_serialization.py
├── test_replay.py
├── test_batch_and_tx.py
├── test_recovery.py
└── test_thread_safety.py

# Future adapters slot in as sibling packages, no port changes:
storage/postgres/    storage/clickhouse/    storage/redis/    storage/kafka/
```

**Why this shape:** `ports/` is the stable core (rarely changes); every database is an isolated sibling adapter package (**Open/Closed Principle** — add a backend without editing existing backends or the port).

---

## 4. Public Interfaces

Interfaces are described as contracts (names, inputs, outputs, semantics). No code.

### 4.1 `EventRepository` (the storage abstraction / port)

| Operation | Inputs | Output | Semantics |
|-----------|--------|--------|-----------|
| `save` | one `Event` | persisted id | Idempotent single write. |
| `save_many` | iterable of `Event` | count written | Atomic batch; all-or-nothing per transaction. |
| `get` | `event_id` | `Event` or none | Point lookup by primary identity. |
| `exists` | `event_id` | boolean | Cheap idempotency probe. |
| `query` | `EventQuery` | `Page[Event]` | Filtered, ordered, paginated read. |
| `stream` | `EventQuery` | lazy iterator of `Event` | Bounded-memory scan for replay / export. |
| `count` | `EventQuery` | integer | Aggregate count for a filter. |
| `replay` | `EventQuery`, target `EventBus`, optional rate control | count replayed | Re-publish persisted events in timestamp order (see §13). |
| `health_check` | — | status | Liveness/connectivity probe. |
| `close` | — | — | Release resources; flush pending writes. |

The repository also supports the **context-manager / lifecycle** contract (open → use → close) so wiring at the composition root is deterministic.

### 4.2 `EventQuery` (value object)

Immutable filter specification: `event_types`, `sources`, `time_from`, `time_to`, `correlation_id` (from `metadata`), `limit`, `offset`, `sort` (ascending/descending by timestamp then id). Backends translate this uniformly; callers never write SQL.

### 4.3 `EventSerializer` (port)

| Operation | Inputs | Output |
|-----------|--------|--------|
| `serialize` | `Event` | backend-neutral record (id, type, source, timestamp, payload-blob, metadata-blob, schema fields) |
| `deserialize` | stored record | `Event` (correct concrete subclass) |

### 4.4 `PersistenceBridge` (integration adapter)

Subscribes to the `EventBus` for the configured event types and forwards each received `Event` to an `EventRepository`. This is the **only** point of contact with the Event System and requires no change to it (§22).

### 4.5 `StorageFactory`

`create(config) -> EventRepository`. Selects the backend by configuration key (`sqlite` | `postgres` | `clickhouse` | `redis` | `kafka`) and returns the abstraction. Callers depend on `EventRepository`, never on a concrete class (**Dependency Inversion**).

---

## 5. Storage Abstraction

The abstraction is `EventRepository` (§4.1). Design principles:

- **Interface Segregation**: reads, writes, and replay are cohesive on one repository, but the interface is intentionally small and free of backend leakage (no cursors, connections, SQL, or driver types in signatures). If a consumer needs only reads, a read-only sub-view can be exposed later without breaking writers.
- **Liskov Substitution**: every backend must satisfy the same behavioral contract — idempotent `save`, atomic `save_many`, timestamp-ordered `replay`, identical `EventQuery` semantics. A shared **contract test suite** (§23) enforces LSP: any repository must pass it unchanged.
- **Backend neutrality**: the abstraction speaks only in domain terms — `Event`, `EventQuery`, `Page`. This is what makes SQLite → PostgreSQL/ClickHouse/Redis/Kafka a drop-in swap (§20, §21).
- **No hidden globals**: a repository instance is created by the factory and injected. No module-level singletons, so tests and multiple stores coexist.

---

## 6. SQLite Implementation

`SQLiteEventRepository` is the **first and only** concrete implementation delivered initially.

Composed of small infrastructure collaborators (SRP):

- **`SQLiteConnectionManager`** — owns connections, applies PRAGMAs, enforces the threading model (§19), exposes short-lived transactional scopes.
- **`Schema` + `migrations`** — creates tables/indexes on first use, tracks `schema_version` (§8–§10).
- **`Mapper`** — converts a DB row to an `Event` and back, via the `EventSerializer` (§11).
- **`SQLiteEventRepository`** — implements `EventRepository` on top of the above.

Key SQLite configuration decisions:

| PRAGMA / setting | Value | Reason |
|------------------|-------|--------|
| `journal_mode` | `WAL` | Concurrent readers during writes; better crash recovery (§17). |
| `synchronous` | `NORMAL` (WAL) | Durability/throughput balance; safe under WAL. |
| `foreign_keys` | `ON` | Referential integrity for future child tables. |
| `busy_timeout` | e.g. 5000 ms | Absorbs writer contention instead of failing instantly. |
| `temp_store` | `MEMORY` | Faster sorts for `query`/`replay`. |

Positioning: SQLite covers the MVP and single-node deployments. It is explicitly a **starting point** behind the abstraction, not the long-term production backend.

---

## 7. Event Repository

The `EventRepository` (port in §4.1, SQLite adapter in §6) is the single seam through which the rest of the platform persists and retrieves events.

- **Producers** never call it directly — they only publish on the bus. The `PersistenceBridge` performs writes. This keeps producers ignorant of storage (loose coupling, MVP preserved).
- **Consumers** (future Analytics, replay tooling, admin/export) depend on the `EventRepository` abstraction for reads.
- The repository translates between the **domain model** (`Event` subclasses) and the **persistence model** (rows / records), so neither side is coupled to the other's representation.

---

## 8. Database Schema

Logical schema (SQLite first; portable to other backends). Versioned via a `schema_version` metadata table so migrations are explicit and forward-only.

Design intent:
- One canonical **`events`** table stores the full event; typed payload/metadata are kept as JSON documents so **new event types require no DDL** (Open/Closed at the data layer, and consistent with the existing `Event.to_dict()` shape).
- Denormalized, indexed columns (`event_type`, `source`, `timestamp`) are duplicated out of the JSON for fast filtering.
- A separate **`schema_version`** table enables safe migrations and PostgreSQL portability (§20).

---

## 9. Tables

### 9.1 `events`

| Column | Type (SQLite) | Nullable | Notes |
|--------|---------------|----------|-------|
| `event_id` | TEXT (UUID) | no | **Primary key**. Enables idempotency (§12) and point lookups. |
| `event_type` | TEXT | no | Denormalized from event; indexed. Matches `EventType` values. |
| `source` | TEXT | no | Producer identity (e.g. `entrance_camera`); indexed. |
| `timestamp_utc` | TEXT (ISO-8601) | no | Event occurrence time (UTC); indexed for range/replay ordering. |
| `payload` | TEXT (JSON) | no | Serialized `payload` dict. |
| `metadata` | TEXT (JSON) | no | Serialized `metadata` dict (holds camera, video, future `correlation_id`). |
| `schema_version` | INTEGER | no | Version of the storage schema that wrote the row. |
| `ingested_at_utc` | TEXT (ISO-8601) | no | When the Storage System persisted it (write-time clock, distinct from event time). |
| `sequence` | INTEGER | yes | Monotonic write order (rowid-backed); stable tiebreaker for replay. |

> ISO-8601 text timestamps match the existing `Event.timestamp.isoformat()` output and sort lexicographically for UTC — no format change to the Event System.

### 9.2 `schema_version`

| Column | Type | Notes |
|--------|------|-------|
| `version` | INTEGER | Current applied migration version. |
| `applied_at_utc` | TEXT | When applied. |
| `description` | TEXT | Human-readable migration note. |

### 9.3 Future / optional tables (reserved, not in first delivery)

- `dead_letter_events` — events that failed persistence or deserialization, kept for recovery (§16–§17).
- `archived_events` — cold storage staging for RFC lifecycle stage 7 (Archival).

No table is invented for a use case that does not yet exist; these are named as **reserved extension points** only (§24), consistent with "never invent database tables" until needed.

---

## 10. Index Strategy

Indexes are chosen from the actual read patterns (query by type, by source, by time window; ordered replay), not speculatively.

| Index | Columns | Serves |
|-------|---------|--------|
| PK | `event_id` | `get`, `exists`, idempotent `save`. |
| `idx_events_timestamp` | `timestamp_utc` | Time-range queries and ordered `replay`/`stream`. |
| `idx_events_type_time` | (`event_type`, `timestamp_utc`) | "all purchases in window" — the dominant analytics access path. |
| `idx_events_source_time` | (`source`, `timestamp_utc`) | Per-camera / per-producer queries. |

Guidelines:
- Composite indexes lead with the equality-filter column and end with the range/sort column (`timestamp_utc`) so a single index satisfies both filter and order.
- Avoid over-indexing: each index taxes write throughput and WAL size. The set above covers `EventQuery` without redundancy.
- `sequence`/rowid provides implicit ordering and a cheap replay tiebreaker without an extra index.

---

## 11. Serialization Format

- **Canonical format: JSON**, produced by reusing the Event System's existing `Event.to_dict()` / `from_dict()` (and `to_json` / `from_json`). The Storage System does **not** invent a second serialization — it delegates to the domain, guaranteeing round-trip fidelity and zero drift.
- **Storage shape**: identity/type/source/timestamp are promoted to typed columns for indexing; `payload` and `metadata` are stored as JSON text documents. This is the "hybrid relational + document" pattern.
- **Type reconstruction**: on read, `event_type` selects the correct concrete class (`EntryEvent` / `ExitEvent` / `PurchaseEvent`, defaulting to base `Event`) via a **type registry** in the serializer, so `deserialize` returns the right subclass and re-runs `validate_payload` semantics.
- **`EventSerializer` is a port** (§4.3): JSON is the first implementation; MessagePack/Avro/Protobuf can be added for other backends (e.g. Avro for Kafka, native JSON for PostgreSQL/ClickHouse) without touching the repository or the events.
- **Schema evolution**: each row carries `schema_version`; the deserializer can up-convert older rows. Unknown extra JSON keys are preserved, never dropped (forward-compatible).

---

## 12. Event Persistence Lifecycle

End-to-end path of one event (maps to RFC lifecycle stage 6):

```
1. Produce    process_entrance / process_indoor create an Event.
2. Publish    Producer calls event_bus.publish(event)   ← unchanged Event System.
3. Dispatch   EventBus delivers to subscribers, including the PersistenceBridge.
4. Serialize  Bridge → EventSerializer.serialize(event) → backend-neutral record.
5. Persist    EventRepository.save / save_many writes within a transaction.
6. Idempotency  Primary key = event_id; a duplicate delivery is a no-op (INSERT OR IGNORE / upsert).
7. Confirm    Write committed (durability per WAL); failures routed per §16.
8. Retrieve   Consumers read via query / get / stream.
9. Replay     replay() re-publishes persisted events onto a bus (§13).
10. Archive   (future) cold-storage move — RFC stage 7 (§24 extension point).
```

**Buffering mode**: the bridge can operate in *immediate* mode (write per event) or *batched* mode (accumulate then flush — §14). Both preserve idempotency because identity is the event's own `event_id`.

**Ordering guarantee**: persisted order is captured by `sequence` + `timestamp_utc`, so replay is deterministic even if writes were batched out of arrival order.

---

## 13. Replay Mechanism

Replay reconstructs system state or re-feeds downstream consumers by re-emitting stored events.

- **Input**: an `EventQuery` (e.g. all events, or `event_type=purchase` in a time window) + a **target `EventBus`**.
- **Order**: strictly by (`timestamp_utc`, `sequence`) ascending — original causal order.
- **Mechanism**: `stream()` lazily yields deserialized `Event` objects; each is `publish`-ed onto the provided bus. Downstream subscribers cannot tell a replayed event from a live one (uniform `Event` type), which is exactly the decoupling benefit.
- **Memory**: streaming/pagination keeps memory bounded regardless of dataset size (no full-table load).
- **Rate control**: optional pacing — as-fast-as-possible (rebuild) or wall-clock-proportional (simulation/debugging).
- **Idempotency for consumers**: replayed events carry their original `event_id`; consumers that persist again hit the idempotent write path (no duplicates).
- **Safety**: replay is a read-only operation against storage; it never mutates stored rows.

Use cases: rebuild analytics after a logic change, debug a production incident, backfill a newly added consumer, migrate data between backends.

---

## 14. Batch Writes

- **Why**: per-event transactions dominate cost under high frame-rate CV load. Batching amortizes transaction/fsync overhead and dramatically raises throughput.
- **Trigger**: flush when *either* a size threshold (e.g. N events) *or* a time threshold (e.g. every T ms) is reached — whichever comes first — plus a forced flush on `close()`.
- **Atomicity**: an entire batch is written in **one transaction** (§15). A batch either fully commits or fully rolls back.
- **Partial-failure policy**: on a constraint conflict within a batch, use conflict-tolerant insert (ignore duplicates by `event_id`) so one re-delivered event never aborts a legitimate batch; genuinely malformed events are diverted to the dead-letter path (§16).
- **Backpressure**: a bounded in-memory buffer; if the writer cannot keep up, apply backpressure (block the bridge briefly) rather than grow memory unbounded.
- **Ordering preserved**: `sequence` is assigned at write time so replay order is stable regardless of batch grouping.

Batching is an internal optimization of the SQLite adapter and bridge; the `EventRepository` contract (`save`, `save_many`) is unchanged, so other backends may batch differently (e.g. Kafka producer batching, ClickHouse block inserts) behind the same interface.

---

## 15. Transactions

- **Unit of atomicity**: one `save` = one implicit transaction; one `save_many` / batch = one explicit transaction.
- **Scope discipline**: transactions are opened as late and closed as early as possible (short critical sections) to minimize lock hold time under WAL.
- **ACID via SQLite + WAL**: atomicity and durability from the WAL journal; isolation is snapshot-based for readers (readers never block the single writer).
- **Repository-owned boundaries**: transaction control lives entirely inside the adapter. Callers never see `begin`/`commit`/`rollback` — the abstraction stays backend-neutral (a Kafka/Redis backend has no SQL transactions, yet honors the same all-or-nothing `save_many` contract via its native mechanism).
- **Failure → rollback**: any exception inside a transactional scope triggers rollback; the batch buffer is retained or dead-lettered per §16, never silently lost.

---

## 16. Error Handling

A dedicated exception hierarchy in `ports/errors.py` keeps storage failures **domain-typed** and backend-agnostic (callers catch `StorageError`, never `sqlite3.Error`).

```
StorageError                     (base — all storage failures)
├── ConnectionError              (cannot reach/open the backend)
├── WriteError                   (insert/commit failed)
│   └── IntegrityError           (constraint/duplicate conflict)
├── ReadError                    (query/get failed)
├── SerializationError           (serialize/deserialize failed)
├── MigrationError               (schema migration failed)
└── TransientError               (retryable: lock timeout, temporary I/O)
```

Policies:
- **Translate at the boundary**: the adapter converts driver exceptions (e.g. `sqlite3.OperationalError`) into this hierarchy. Nothing above the adapter imports a driver.
- **Retry transient errors**: `TransientError` (e.g. `SQLITE_BUSY`) is retried with bounded exponential backoff before surfacing.
- **Never crash the pipeline**: the `PersistenceBridge` catches storage errors so a persistence failure cannot break the CV pipeline. This mirrors `LocalEventBus`, which already isolates subscriber exceptions — the MVP keeps running even if storage is down.
- **Dead-letter**: events that repeatedly fail to persist or deserialize are written to `dead_letter_events` (reserved table, §9.3) with the error reason, so nothing is lost silently.
- **Observability**: every failure is logged with `event_id`, `event_type`, and cause, using the platform's existing `logging`.

---

## 17. Recovery Strategy

- **Crash during write**: WAL guarantees a partially written transaction is rolled back on next open; the DB opens in a consistent state automatically.
- **WAL checkpointing**: periodic and on-close checkpoints fold the WAL back into the main DB to bound WAL growth and speed recovery.
- **Idempotent replay-to-recover**: because `event_id` is the primary key, re-persisting after a crash (e.g. replaying a source log) never duplicates rows.
- **Dead-letter drain**: on restart, a recovery routine can re-attempt dead-lettered events (e.g. after a fix) or export them for inspection.
- **Integrity check**: an optional startup `integrity_check` (SQLite) / connectivity probe (other backends) via `health_check`; a corrupt file is quarantined (renamed) and a fresh DB is created so the pipeline still runs, with a loud log.
- **Backup**: file-copy / SQLite online-backup for point-in-time snapshots (single-file backend advantage). PostgreSQL/ClickHouse recovery uses their native WAL/replication (§20).
- **No data loss target**: committed events survive crash; in-flight buffered events (batch mode) are the only at-risk window — mitigated by the time-based flush threshold (§14) and forced flush on shutdown.

---

## 18. Performance Considerations

| Concern | Approach |
|---------|----------|
| High write rate (per-frame events) | Batch writes (§14); WAL mode; `synchronous=NORMAL`. |
| Read latency for analytics | Purpose-built composite indexes (§10). |
| Large scans / replay | Lazy `stream()` + pagination; never load full table. |
| Lock contention | Single-writer model + `busy_timeout` + short transactions (§15, §19). |
| Memory | Bounded batch buffer with backpressure (§14). |
| Serialization cost | Reuse existing `to_dict`; JSON text columns; option to switch serializer per backend (§11). |
| Startup cost | Schema/migrations run once, guarded by `schema_version`. |
| Hot analytics later | ClickHouse adapter for OLAP; Redis for low-latency recent-event cache (§21) — same interface. |

Explicit non-goals for SQLite: it is not intended for multi-writer, high-concurrency, or petabyte OLAP workloads — those are exactly why the abstraction exists and other backends are planned.

---

## 19. Thread Safety

The CV pipelines and a future async bus may write concurrently, so thread safety is a first-class concern of the adapter, not the caller.

- **SQLite threading model**: one write connection is serialized; SQLite allows a single writer at a time. The `SQLiteConnectionManager` enforces this via either:
  - a **single dedicated writer thread** fed by a thread-safe queue (preferred — turns concurrent producers into a serial, batched write stream), or
  - **connection-per-thread** for reads with a guarded writer.
- **Reads are concurrent**: under WAL, multiple reader connections proceed without blocking the writer.
- **Bridge safety**: the `PersistenceBridge` enqueues events; the queue is the synchronization point, so producers never block on disk I/O.
- **No shared mutable state across threads** except through the queue and the connection manager, both explicitly synchronized.
- **Contract**: `EventRepository` implementations must be safe to call from multiple threads (part of the LSP contract test, §23). Backends achieve it differently (connection pools for PostgreSQL, thread-safe clients for Redis/Kafka) but the guarantee is uniform.

---

## 20. Future PostgreSQL Migration

Enabled with **zero changes** to the Event System or to consumers, because everyone depends on `EventRepository`.

- **New sibling adapter**: `storage/postgres/postgres_repository.py` implements the same port; selected by `StorageFactory` config (`backend: postgres`).
- **Schema portability**: the logical schema (§8–§10) maps directly — `TEXT`→`UUID`/`TIMESTAMPTZ`, JSON text→`JSONB` (indexable with GIN), same index strategy. Migrations reuse the `schema_version` mechanism.
- **Serialization**: JSON serializer reused; `JSONB` gives native querying if desired.
- **Transactions/concurrency**: native MVCC → true multi-writer concurrency (removes the single-writer constraint of §19).
- **Data migration**: use `replay`/`stream` from the SQLite repository into the PostgreSQL repository — idempotent by `event_id`, resumable, and verifiable by `count`.
- **Validation**: the shared contract test suite (§23) must pass against PostgreSQL before cutover, proving Liskov substitutability.
- **Cutover**: switch one config key; optionally dual-write (bridge fans out to both repositories) during a transition window.

---

## 21. Future Distributed Storage Support

The same `EventRepository` abstraction accommodates fundamentally different backends because it is expressed purely in domain terms:

| Backend | Role | How it fits the same interface |
|---------|------|-------------------------------|
| **ClickHouse** | OLAP / analytics at scale | `save_many` → columnar block inserts; `query`/`stream` → analytical scans. Ideal for heatmaps/conversion over huge volumes. |
| **Redis** | Low-latency recent-event cache / hot store | `save` → stream/hash; `get`/`query` on recent window; TTL eviction. Often paired with a durable backend. |
| **Kafka** | Event log / transport + durable append | `save`/`save_many` → produce to a topic (event sourcing); `replay` → consume from an offset. Natural fit for the RFC's message-bus vision. |

Cross-cutting distributed concerns handled behind the interface:
- **Sharding/partitioning** (by `source`, time, or `event_id` hash) is an adapter detail.
- **Ordering** is preserved via `timestamp_utc` + `sequence` (or Kafka partition offsets).
- **Idempotency** remains keyed on `event_id` (dedup on consume).
- **Composite/tiered storage**: a `CompositeEventRepository` (decorator) can fan writes to Redis (hot) + ClickHouse (cold) while still presenting one `EventRepository` — an extension point (§24), no port change.

The platform can therefore evolve MVP → single-node → distributed **without modifying the Event System or event producers/consumers**.

---

## 22. Integration with the Existing Event System

**Guiding rule: attach from the outside, change nothing inside.**

- **Attachment point**: `PersistenceBridge` implements the subscriber signature the bus already expects (a callable taking an `Event`). It is registered on the existing `EventBus` via its existing `subscribe(event_type, callback)` API — no new bus method, no change to `event_bus.py` / `local_event_bus.py`.
- **Type coverage**: because `LocalEventBus` dispatches by exact concrete type, the bridge subscribes to each known event type (`EntryEvent`, `ExitEvent`, `PurchaseEvent`) from a **registry**. Adding a new event type = adding it to the registry (an extension point), not editing storage logic.
- **Wiring location**: only `run_mvp.py` (the composition root) gains a few lines in a *future* implementation step — build the repository via `StorageFactory`, create the `PersistenceBridge`, subscribe it to the same `LocalEventBus` already created there. Producers (`process_entrance`, `process_indoor`) are untouched; they keep publishing exactly as today.
- **MVP preserved**: if storage is disabled in config, `run_mvp.py` simply does not create the bridge — behavior is byte-for-byte the current MVP. Storage is **opt-in and additive**.
- **No reverse dependency**: the Event System never imports the Storage System. The Storage System imports `Event` (and concrete types for the registry) — dependency points inward only (Clean Architecture).
- **Serialization reuse**: persistence uses the events' own `to_dict`/`from_dict`, so the storage layer inherits validation and format from the domain and cannot diverge from it.

Sequence (future wired state):

```
process_* --publish(event)--> LocalEventBus --dispatch--> PersistenceBridge
                                                              │ enqueue
                                                              ▼
                                              EventRepository.save_many (batched, tx)
                                                              ▼
                                                          events.db
```

---

## 23. Testing Strategy

Tests mirror the package (`tests/storage/`) and are layered.

- **Contract / behavioral suite (`test_event_repository_contract.py`)** — the centerpiece. A backend-agnostic suite asserting the `EventRepository` behavior: idempotent `save`, atomic `save_many`, `get`/`exists`, `query` filter/sort/pagination semantics, ordered `replay`. **Every backend (SQLite now; PostgreSQL/etc. later) must pass it unchanged** → enforces Liskov Substitution and guarantees drop-in replaceability.
- **SQLite adapter tests** — schema creation, migrations, PRAGMAs, mapper round-trip, WAL behavior, `busy_timeout` retry.
- **Serialization tests** — `Event ⇄ record` round-trip for every concrete type; subclass reconstruction via the type registry; forward-compat with unknown keys; `schema_version` up-conversion.
- **Bridge tests** — bus subscription, forwarding, storage-failure isolation (pipeline must survive a repository exception), immediate vs batched modes.
- **Batch & transaction tests** — all-or-nothing commit, duplicate-in-batch tolerance, flush-on-size/time/close.
- **Replay tests** — order correctness, streaming memory bounds, consumer idempotency, rate control.
- **Recovery tests** — simulated crash mid-write (WAL rollback to consistency), dead-letter capture and re-drain, corrupt-file quarantine.
- **Thread-safety tests** — concurrent producers via the writer queue; concurrent readers under WAL; no lost/duplicated rows.
- **Isolation**: unit tests use a temp-file or in-memory SQLite; no reliance on real cameras/video. Deterministic, fast, CI-friendly.
- **Alignment with repo conventions**: matches the existing `tests/` unit-test style and the `IMPLEMENTATION_PLAN_V2` acceptance criteria (`test_save_events`, `test_load_events` map onto the contract suite).

---

## 24. Extension Points

Designed-in seams for growth without modifying existing code (Open/Closed):

1. **New backends** — add a sibling adapter package implementing `EventRepository`; register in `StorageFactory`. (PostgreSQL, ClickHouse, Redis, Kafka.)
2. **New serializers** — implement `EventSerializer` (MessagePack, Avro, Protobuf) and select per backend.
3. **Event-type registry** — register new `Event` subclasses so the bridge subscribes and the deserializer reconstructs them; no storage-logic edits.
4. **Composite / tiered repository** — a decorator implementing `EventRepository` that fans out to hot+cold stores or dual-writes during migration.
5. **Repository decorators** — cross-cutting concerns (retry, metrics, caching, encryption-at-rest, tracing) added as `EventRepository` wrappers without touching adapters.
6. **Archival tier** — `archived_events` table / cold-storage mover to implement RFC lifecycle stage 7, driven by a retention policy.
7. **Dead-letter tooling** — inspection/reprocessing utilities over `dead_letter_events`.
8. **Query extension** — `EventQuery` can gain fields (e.g. payload predicates) with backend translators, keeping the caller API stable.
9. **Read-model / projection hooks** — future Analytics Layer plugs in as an `EventRepository` reader or as a replay consumer, no storage change.

---

## 25. SOLID & Clean Architecture Traceability

| Principle | Where satisfied |
|-----------|-----------------|
| **S**ingle Responsibility | §2 (owned vs not-owned); split infra collaborators in §6. |
| **O**pen/Closed | §3 sibling adapters; §24 extension points; JSON payload = no DDL for new types (§8). |
| **L**iskov Substitution | §5 + shared contract test suite (§23); uniform `save_many`/`replay` semantics. |
| **I**nterface Segregation | §4/§5 small, backend-free interface; optional read-only view. |
| **D**ependency Inversion | §1 inward dependencies; factory returns the abstraction (§4.5). |
| Clean Architecture layering | domain `Event` → `ports` → adapters → infrastructure (§1, §3). |
| MVP preservation | opt-in wiring, storage-failure isolation, zero Event-System edits (§22). |

---

*End of STORAGE_SYSTEM_DESIGN.md*

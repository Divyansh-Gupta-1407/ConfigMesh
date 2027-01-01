# ConfigMesh — System Architecture Design

## 1. Introduction

ConfigMesh follows a Control Plane / Data Plane architecture to manage and distribute feature flags and dynamic configurations across independently running applications.

The Control Plane manages configurations, users, permissions and version history. The Data Plane delivers configurations to client applications and supports local feature evaluation.

The initial implementation will use a modular monolithic backend with clearly separated logical components.

## 2. Architectural Style

### 2.1 Control Plane / Data Plane

The system is divided into two logical planes.

**Control Plane:**
- Organization and user management.
- Authentication and authorization.
- Feature flag management.
- Configuration validation.
- Configuration versioning.
- Rollout management.
- Audit logging.

**Data Plane:**
- Configuration snapshot retrieval.
- Configuration distribution.
- Backend-instance synchronization.
- SDK communication.
- Local configuration caching.
- Feature evaluation.
- Recovery and synchronization.

### 2.2 Backend Architecture

The initial backend will follow a Modular Monolith architecture.

It will use one FastAPI application containing logically separated modules:

1. Identity Module.
2. Configuration Module.
3. Rollout Module.
4. Distribution Module.
5. Audit Module.

This approach reduces initial infrastructure complexity while maintaining clear architectural boundaries.

Independent deployment of modules may be considered later if justified by scalability or operational requirements.

## 3. Backend Component Responsibilities

### 3.1 Identity Module

Responsible for authentication, organization management, user memberships, role management and API key validation. See [Security](security.md).

### 3.2 Configuration Module

Responsible for feature flag creation, modification, deletion, configuration validation, snapshot retrieval and immutable configuration versioning.

### 3.3 Rollout Engine

Responsible for Boolean evaluation, deterministic percentage-based rollouts, user targeting and attribute-based evaluation rules.

The evaluation algorithm must be consistent across backend and C++ SDK implementations. It is defined in [Feature Evaluation](evaluation.md).

### 3.4 Distribution Module

Responsible for configuration update events, transactional outbox processing, Redis Pub/Sub integration, SSE notifications and configuration synchronization.

### 3.5 Audit Module

Responsible for recording important platform activities, including configuration modifications, rollbacks, API key operations and permission changes.

## 4. Database Architecture

PostgreSQL will serve as the authoritative source of configuration data.

It will store:
- Organizations.
- Users and memberships.
- Environments.
- API keys.
- Feature flags.
- Flag states for each environment.
- Configuration versions.
- Audit logs.
- Outbox events.

Every successful configuration change must be persisted transactionally with its corresponding outbox event.

Configuration versions must remain immutable.

The implemented schema is described in [Database Design](database-design.md). Outbox events are described in [Configuration Distribution](distribution.md).

## 5. Event Distribution Architecture

This is implemented; [Configuration Distribution](distribution.md) explains how.

The initial implementation will use the following mechanisms:

**Transactional Outbox:**

Stores configuration update events in PostgreSQL within the same transaction as the corresponding configuration change.

**Redis Pub/Sub:**

Distributes notifications between independently running backend instances.

Redis Pub/Sub will not be treated as durable event storage.

**Server-Sent Events (SSE):**

Notifies connected SDK clients when newer configurations become available.

**Periodic Synchronization:**

Allows backend instances and SDK clients to detect missed notifications and retrieve the latest configuration versions.

Kafka was considered in Phase 4 and not adopted: PostgreSQL already stores events durably, and receivers only need the newest version.

## 6. C++ SDK Architecture

The C++17 SDK will provide the interface through which applications consume ConfigMesh configurations.

Its major components will include:

1. HTTP communication using libcurl.
2. JSON parsing using nlohmann/json.
3. Local configuration cache.
4. Feature evaluation engine.
5. SSE update listener.
6. Configuration synchronization.
7. Version validation.
8. Automatic reconnection.
9. Last-known-good configuration handling.

All are implemented; see the [SDK documentation](../../sdk/README.md).

Python applications use the same C++ code through a pybind11 module.

Feature evaluation must happen locally without requiring network communication for every evaluation.

Configuration replacement must be atomic to prevent partially downloaded snapshots from becoming active.

## 7. Configuration Update Workflow

When a configuration is modified:

1. The Dashboard sends an update request to FastAPI.
2. The Identity Module validates user permissions.
3. The Configuration Module validates the requested change.
4. PostgreSQL stores a new immutable configuration version.
5. A corresponding outbox event is stored in the same transaction.
6. The Outbox Publisher publishes the pending event.
7. Redis Pub/Sub notifies connected backend instances.
8. Backend instances note the new version number. They keep no copy of the configuration.
9. SSE notifies connected SDK clients.
10. SDK clients retrieve the latest configuration snapshot.
11. The SDK validates and atomically applies the snapshot.
12. Applications use the updated configuration during local evaluation.

## 8. Technology Stack

| Component | Technology |
|---|---|
| Backend | Python, FastAPI |
| Validation | Pydantic |
| ORM | SQLAlchemy |
| Migrations | Alembic |
| Database | PostgreSQL |
| Cache and Notifications | Redis |
| Client SDK | C++17 |
| HTTP Communication | libcurl |
| JSON Parsing | nlohmann/json |
| SDK Build System | CMake |
| Frontend | React, TypeScript |
| Containerization | Docker |
| Deployment | Docker Compose, on one computer |
| Automatic Checks | GitHub Actions |

### Deployment

ConfigMesh is currently designed to run locally using Docker Compose. AWS deployment is a future enhancement.

```mermaid
flowchart LR
    B[Browser] -- ":8081" --> D[dashboard<br>nginx]
    D -- "/api" --> A[backend<br>FastAPI]
    S[Application with SDK] -- ":8000" --> A
    M[migrate] -- "before the backend starts" --> P[(PostgreSQL)]
    A --> P
    A --> R[(Redis)]
```

- All addresses are reachable only from the same computer. PostgreSQL and Redis are reachable only for the backend, unless `compose.dev.yaml` is added.
- PostgreSQL keeps its data in a Docker volume. Redis keeps nothing, because it only passes messages on.
- All settings are environment variables. No part of the application uses a cloud service, so other ways to run it remain possible.

[Local Deployment](../deployment/local.md) has the details, and [Deployment on AWS](../future/aws-deployment.md) describes the future goal.

## 9. Fault Tolerance

The architecture must support temporary failures without corrupting configuration data. [Reliability and Recovery](reliability.md) describes the implementation.

Expected behaviours:

- PostgreSQL remains the authoritative configuration store.
- Redis failure must not result in lost persisted configuration changes.
- Outbox events remain available for later publishing.
- Missed notifications are recovered through periodic synchronization.
- SDKs continue using their last-known-good configurations during outages.
- Older configuration versions must not overwrite newer versions.
- Partial snapshots must never become active.

## 10. Architectural Decisions

| Decision | Initial Choice | Reason |
|---|---|---|
| Backend architecture | Modular Monolith | Reduce initial complexity |
| Backend framework | FastAPI | Python-based API development |
| Source of truth | PostgreSQL | Reliable persistent storage |
| Notification mechanism | Redis Pub/Sub | Lightweight backend notification |
| Reliable event publishing | Transactional Outbox | Prevent lost events between database updates and publishing |
| Client notification | SSE | Server-to-client updates |
| Client evaluation | Local C++ SDK | Avoid network dependency during evaluation |
| Event streaming | None | Kafka was not justified; see section 5 |

## 11. Architecture Constraints

1. PostgreSQL must remain the authoritative configuration store.
2. Redis Pub/Sub must not be treated as durable storage.
3. Feature evaluation must happen locally inside the SDK.
4. Configuration versions must remain immutable.
5. SDK configuration replacement must be atomic.
6. Missed notifications must be recoverable.
7. The initial backend must maintain logical module boundaries.
8. Unnecessary microservices and infrastructure must be avoided.

## 12. Conclusion

ConfigMesh is designed as a distributed configuration management platform with a centralized Control Plane and a distributed Data Plane.

Its architecture prioritizes reliable configuration distribution, deterministic feature evaluation, immutable version history and fault tolerance.

The initial implementation will focus on a modular backend, PostgreSQL, Redis and a native C++ SDK.

The architecture can evolve as the platform's scalability and operational requirements become clearer.
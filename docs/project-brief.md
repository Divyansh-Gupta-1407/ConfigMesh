# ConfigMesh

## 1. Overview

ConfigMesh is a distributed feature flag and dynamic
configuration management platform.

It allows developers to manage application configurations
centrally and distribute updates to independently deployed
microservices without requiring application redeployment.

## 2. Problem Statement

Managing runtime configuration across multiple microservices
can lead to configuration duplication, inconsistent state,
risky deployments and slow rollback processes.

ConfigMesh aims to provide a centralized control plane and
a distributed data plane for reliable configuration management.

## 3. Primary Users

- Platform Administrators
- Developers
- Release Managers
- Client Applications

## 4. Core Capabilities

- Feature flag management
- Percentage-based rollouts
- User targeting
- Dynamic configuration
- Configuration versioning
- Configuration distribution
- Local SDK evaluation
- Rollback and audit history

## 5. Initial Client SDK

Language: C++
Standard: C++17

The SDK should allow client applications to:
- Initialize a ConfigMesh client
- Retrieve configuration snapshots
- Evaluate feature flags locally
- Receive configuration updates
- Continue operating during temporary outages

## 6. Initial Technology Direction

Backend: Python / FastAPI
Database: PostgreSQL
Cache and messaging: Redis
Frontend: React / TypeScript
Client SDK: C++17
Containers and deployment: Docker Compose, on one computer

## 7. Project Duration

10 weeks

## 8. Project Objective

Build a production-inspired, multi-tenant configuration
management platform demonstrating backend architecture,
distributed systems, fault tolerance and containerized
deployment.

## 9. Current Direction and Future Goals

ConfigMesh is currently designed to run locally using Docker
Compose. AWS deployment is a future enhancement.

The project first planned to deploy on AWS with Terraform. This
was deferred in January 2027; see
[the future goal](future/aws-deployment.md).

	

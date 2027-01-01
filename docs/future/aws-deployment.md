# Future Goal: Deployment on AWS

**ConfigMesh does not support AWS today.** It runs locally with Docker Compose; see [Local deployment](../deployment/local.md). This page keeps what was learned from a first attempt, for whoever continues it.

## Why it was deferred

A deployment was prepared with Terraform in December 2026 and partly created. It was stopped because of:

- restrictions of a new AWS account,
- an account verification that CloudFront required,
- limits of the Free Tier, and
- repeated failures while creating the infrastructure.

None of these concerned ConfigMesh itself, which does not depend on a cloud. A complete deployment was never reached, so **this design is not proven on real AWS**. Its Terraform code was tested only with simulated services, and is not part of this repository.

If you own the account used then, see [Cleaning up AWS](../deployment/aws-cleanup.md).

## The design

```mermaid
flowchart LR
    U[Browser or SDK] -- HTTPS --> C[CloudFront]
    subgraph VPC
      C -- private connection --> L[Load balancer]
      L -- "/api, /docs" --> B[backend<br>Fargate]
      L -- everything else --> D[dashboard<br>Fargate]
      B --> P[(RDS PostgreSQL)]
      B --> R[(ElastiCache Redis)]
    end
    S[Secrets Manager] -. at start .-> B
    B -. logs .-> W[CloudWatch]
```

| AWS service | Purpose | Local equivalent today |
|---|---|---|
| ECS Fargate | Runs the containers | Docker Compose |
| ECR | Stores the images | Images built on your computer |
| RDS PostgreSQL | The database, with backups | Container `postgres` with a volume |
| ElastiCache Redis | Announces changes | Container `redis` |
| Application Load Balancer | Sends requests to the backend or dashboard | nginx in the dashboard passes `/api` on |
| CloudFront | HTTPS without buying a domain | None; only this computer has access |
| VPC and security groups | Separate the databases from everything else | Docker networks |
| Secrets Manager | Database password and encryption key | `.env` |
| IAM, with OIDC for GitHub | Permissions, without stored keys | Not needed |
| CloudWatch and SNS | Logs and alarms | `docker compose logs` and health checks |

### Cost

About **$77 per month** in Mumbai (list prices of 2026-12-31, without tax) for the smallest size: load balancer $17, two containers $19, their public addresses $7, PostgreSQL $18, Redis $15, secrets $1. It is charged even if nobody uses the platform. A NAT gateway would add roughly $35 to $40.

### Decisions worth keeping

| Decision | Reason |
|---|---|
| CloudFront reaches a private load balancer through a VPC origin | One entrance only, and passwords never travel unencrypted over the internet |
| Containers in public subnets, accepting only the load balancer | Saves the NAT gateway |
| Secrets through ephemeral values and write-only arguments (Terraform 1.11 or newer) | They never enter Terraform's state, which is a plain file |
| Terraform creates the infrastructure, a separate script releases versions | A release needs far fewer permissions |
| Migrations run once, as a separate task, before the containers are replaced | The same as in Docker Compose. Several instances must not migrate at the same time |
| ECS returns to the previous version if the new one is not healthy | |
| A parameter group of its own with `rds.force_ssl = 1` | The default group cannot be changed |
| Alarms for unhealthy backend or dashboard, backend errors and memory, database load and storage | The failures that need a person |

## What ConfigMesh already offers

These exist, work without AWS, and are useful for any hosting:

- All settings are environment variables, and images contain no secrets.
- `CONFIGMESH_APP_ENV=staging` or `production` sends login cookies only over HTTPS. `production` also hides `/docs`.
- `rediss://` addresses and `?sslmode=require` encrypt the connections to Redis and PostgreSQL.
- `FORWARDED_ALLOW_IPS` makes uvicorn trust a proxy, so that login limits see the real address.
- Several backend instances can run at the same time.
- Connected SDKs receive a heartbeat every 15 seconds. A proxy must allow silent connections for longer than that, and must not buffer `/api/v1/sdk/events`.

## What would have to be done

1. Settle the account first: complete AWS's verification, check what the Free Plan allows, and set a budget alert.
2. Write the infrastructure code again for the design above, or a simpler one. A single virtual server with Docker Compose and an HTTPS proxy would be cheaper and much easier to start with.
3. Write a release process that builds images, migrates the database and replaces containers.
4. Allow GitHub to sign in with OIDC instead of stored keys. Repositories created after July 15, 2026 have numeric IDs in the token's subject: `repo:OWNER@ID/REPO@ID:environment:NAME`.
5. Test on real AWS, in particular live updates to SDKs through CloudFront, a failed release, and restoring a backup.
6. Decide how to verify the database server's certificate, and whether a web application firewall is worth its price.

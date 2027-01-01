# Cleaning up AWS

ConfigMesh once tried a deployment on AWS, which was stopped before it was complete. This guide helps the account's owner check that nothing is left that costs money. **You do not need it to use ConfigMesh.**

> Deleting Terraform files, or this repository, does **not** delete anything on AWS.

## Where things stand

| Date | Event |
|---|---|
| 2026-12-31 to 2027-01-01 | Terraform created a part of the infrastructure, in Mumbai (`ap-south-1`) unless another region was set |
| 2027-01-01 | Terraform's state file became empty, which suggests that `terraform destroy` removed everything it knew about |

An empty state is a good sign, but not proof. It cannot show what Terraform never recorded, or what AWS created by itself. **Only your AWS account can confirm it.** Until you have gone through the check below, treat the resources as possibly still there.

## What was created

The lists come from the resource names in Terraform's state before the cleanup. Prices are list prices for Mumbai from 2026-12-31, without tax.

### Known to have been created

| Resource | Name | Cost while it exists |
|---|---|---|
| **Application Load Balancer**, with two target groups | `configmesh` | **About $17 per month, even without visitors** |
| **ElastiCache Redis** | `configmesh` | **About $15 per month, even if unused** |
| **Secrets Manager**, three secrets | `configmesh/...` | $0.40 each per month |
| ECS cluster | `configmesh` | Free |
| ECS service for the dashboard | `dashboard` | About $13 per month for each running container; none were started by Terraform |
| ECR, two image repositories | `configmesh/backend`, `configmesh/dashboard` | $0.10 per GB and month |
| CloudWatch, two log groups | `/configmesh/backend`, `/configmesh/dashboard` | Cents |
| CloudFront VPC origin | `configmesh` | Free |
| SNS topic | `configmesh-alarms` | Free |
| IAM, four roles | `configmesh-backend-...`, `configmesh-dashboard-...` | Free |
| VPC with subnets, route tables, internet gateway and security groups | `configmesh` | Free |
| RDS parameter group and subnet group | `configmesh-postgres17`, `configmesh` | Free |

### Planned, but not recorded as created

Creation failed or was never attempted. Something may still exist if AWS created it but Terraform was interrupted, so check these too.

| Resource | Cost if it exists |
|---|---|
| **RDS PostgreSQL database** `configmesh` | **About $18 per month** |
| CloudFront distribution | None without visitors |
| ECS service `backend` | About $13 per month for each running container |
| CloudWatch alarms and dashboard | Normally free at this number |

### Unknown

| Resource | When it could exist |
|---|---|
| **NAT gateway and Elastic IP** | Only if `nat_gateway` was set to `true`. **Roughly $35 to $40 per month** |
| GitHub's identity provider and the role `configmesh-github-deployment` | Only if `github_repository` was set. Free |
| Snapshots of the database or Redis | Only if they were made during deletion. Charged per GB |
| Security group `CloudFront-VPCOrigins-Service-SG` | CloudFront creates it by itself. Free, but it can prevent the VPC from being deleted |
| Anything created by hand in the console | |

## Check what is left

Sign in to the [AWS console](https://console.aws.amazon.com/). **Choose the region at the top right first**, because each region shows only its own resources. Search for each service by name:

- [ ] **EC2 > Load Balancers** and **Target Groups**: nothing called `configmesh`
- [ ] **ElastiCache > Redis OSS caches**, and **Backups**
- [ ] **RDS > Databases**, and **Snapshots**
- [ ] **VPC > NAT gateways**, **Elastic IPs**, and **Your VPCs**. A VPC marked as default is not from ConfigMesh
- [ ] **ECS > Clusters**
- [ ] **ECR > Repositories**
- [ ] **Secrets Manager**. Secrets planned for deletion are hidden by default and cost nothing
- [ ] **CloudFront > Distributions** and **VPC origins**. CloudFront is global and has no region
- [ ] **CloudWatch > Log groups** and **Alarms**
- [ ] **SNS > Topics**
- [ ] **IAM > Roles**, search for `configmesh`

If you have the AWS CLI, this command also lists resources with ConfigMesh's tag. It only reads. Recently deleted resources can appear for a while, and some types are never listed, so the console decides:

```bash
aws resourcegroupstaggingapi get-resources --region ap-south-1 \
  --tag-filters Key=Project,Values=configmesh \
  --query 'ResourceTagMappingList[].ResourceARN' --output table
```

Use `--region us-east-1` as well, for CloudFront.

Finally, open **Billing and Cost Management > Bills** and **Cost Explorer**. Costs appear with a delay of up to a day or two. After that, the daily cost must be zero.

**If everything is gone, go to [Afterwards](#afterwards).**

## Delete what is left

Delete only what belongs to ConfigMesh. The order matters: AWS refuses to delete something that another resource still uses. **Deleting cannot be undone.**

If Terraform's state were not empty, `terraform destroy` would do these steps. With an empty state it does nothing, so use the console. Never run `terraform apply` for this: it would create everything again.

Parts that cost money come first where the order allows it.

1. **ECS.** In the cluster `configmesh`, set the desired tasks of each service to 0, then delete the services, then the cluster.
2. **RDS database**, if there is one.
   - Deletion protection is switched on by default. Choose **Modify**, switch **Deletion protection** off and apply it immediately.
   - Delete the database. Without need for its data, do not create a final snapshot and do not keep automated backups, because both can cost money.
3. **ElastiCache.** Delete the cache `configmesh` without a final backup. This takes some minutes.
4. **CloudFront.** Disable the distribution, wait until it is deployed, then delete it. After that, delete the VPC origin `configmesh`, which can also take some minutes.
5. **Load balancer.** Delete it, then the two target groups. It cannot be deleted while the VPC origin uses it.
6. **NAT gateway**, if there is one. Delete it, wait until it is gone, then release its Elastic IP. An unused Elastic IP still costs money.
7. **Secrets Manager.** Delete the three secrets. AWS keeps them for a waiting period of 7 to 30 days, without charge.
8. **ECR.** Delete both repositories, including their images.
9. **Leftovers of the databases.** Delete the RDS and ElastiCache subnet groups, and the parameter group `configmesh-postgres17`.
10. **CloudWatch and SNS.** Delete the log groups, alarms, dashboard and topic.
11. **VPC.** Choose the VPC `configmesh`, then **Actions > Delete VPC**, which also deletes its subnets, route tables, internet gateway and security groups.
12. **IAM.** Delete the roles that start with `configmesh-`. Delete the identity provider `token.actions.githubusercontent.com` only if no other project uses it.

Do not delete roles that start with `AWSServiceRoleFor`. AWS made them for the whole account, and they are free.

### If something cannot be deleted

| Message | Reason and solution |
|---|---|
| `deletion protection` | Switch it off first; see step 2 |
| The VPC `has dependencies` | Something still uses it. Look under **EC2 > Network Interfaces** and filter by the VPC; the description names the owner. Often waiting 15 minutes is enough |
| A security group is `referenced` by another | Delete the rules in both groups first, then the groups |
| The load balancer is `in use` | The VPC origin of step 4 still exists |

## Afterwards

- [ ] Look at the costs again after two days, and once more when the monthly bill arrives.
- [ ] Keep your budget alert, if you have one. It costs nothing.
- [ ] Remove access that you no longer need, such as access keys or users created only for ConfigMesh.
- [ ] On GitHub, delete the environment `aws` with its variables, if you created it.
- [ ] **Only after all checks:** delete the folder `infrastructure/` on your computer. Git ignores it. Until then, keep it, and do not run `git clean` with `-x`, which would delete it.

Never share or commit `terraform.tfstate`, its backup or saved plans. They can contain details of your account.

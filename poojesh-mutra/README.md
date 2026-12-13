# Azure infrastructure with Terraform

This configuration provisions a small Linux workload environment:

- Resource group and uniquely named general-purpose v2 Storage Account.
- Private Blob Storage container with public blob access disabled and HTTPS/TLS 1.2 enforced.
- Virtual network, workload subnet, and Network Security Group.
- Ubuntu 22.04 LTS Gen2 Linux VM with SSH-key authentication and a system-assigned managed identity.
- Optional static public IP. It is disabled by default; when enabled, inbound SSH is limited to one specified CIDR.

## Prerequisites

- Terraform 1.5 or later.
- Azure CLI and an Azure subscription with permission to create resource groups, networking, storage, and virtual machines (typically Contributor or equivalent).
- An SSH key pair. The public key is supplied to Terraform; keep the private key secure.

Sign in and select the intended subscription before running Terraform:

```powershell
az login
az account set --subscription "<subscription-id-or-name>"
$env:ARM_SUBSCRIPTION_ID = "<subscription-id>"
```

Generate an SSH key if needed:

```powershell
ssh-keygen -t ed25519 -f "$HOME/.ssh/id_ed25519"
```

## Initialize and deploy

From the `poojesh-mutra` folder, make a local copy of `terraform.tfvars.example` as `terraform.tfvars` and adjust the region, resource names, and VM sizing as needed. Supply the public key without checking it into source control:

```powershell
$env:TF_VAR_admin_ssh_public_key = (Get-Content "$HOME/.ssh/id_ed25519.pub" -Raw).Trim()
terraform init
terraform validate
terraform plan -out=tfplan
terraform apply tfplan
```

The VM has no public IP by default. To enable direct SSH, set `enable_public_ip = true` and `admin_ssh_cidr` in the local `terraform.tfvars` to your own trusted public IP in CIDR notation (usually `/32`). Do not use `0.0.0.0/0`. Private networking or Azure Bastion is preferable for production access. The VM's subnet NSG has no broad inbound allow rule; with public IP enabled, only the configured SSH source is allowed.

Useful values are printed after deployment, including the storage account, private container, and VM IP addresses. The Storage Account has a public service endpoint, but the container itself is private and does not allow anonymous blob access. Apply appropriate Azure RBAC before accessing blob data.

## Costs and cleanup

A running VM, public IP, storage, and network resources can incur charges. Review the plan and your subscription’s pricing/quotas before applying. When finished, remove the resources with:

```powershell
terraform destroy
```

Terraform state can contain infrastructure metadata. Keep it private, do not commit state files or the generated `tfplan`, and configure an Azure Storage remote backend with state locking for shared or production deployments. This sample intentionally does not create resources when you initialize or validate it.

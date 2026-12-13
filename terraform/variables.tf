variable "location" {
  description = "Azure region for the resource group and resources."
  type        = string
  default     = "eastus"
}

variable "resource_group_name" {
  description = "Name of the resource group to create."
  type        = string
  default     = "rg-azure-demo"
}

variable "admin_username" {
  description = "Linux administrator account name for the virtual machine."
  type        = string
  default     = "azureuser"
}

variable "admin_ssh_public_key" {
  description = "Public SSH key installed for the VM administrator. Keep the matching private key secure."
  type        = string
  sensitive   = true
}

variable "vm_size" {
  description = "Azure VM size. Availability and pricing vary by region and subscription."
  type        = string
  default     = "Standard_B2s"
}

variable "enable_public_ip" {
  description = "Create a public IP and allow SSH only from admin_ssh_cidr. Keep false unless remote SSH is required."
  type        = bool
  default     = false
}

variable "admin_ssh_cidr" {
  description = "Single trusted IPv4/IPv6 CIDR allowed to SSH when enable_public_ip is true, for example 203.0.113.10/32."
  type        = string
  default     = null
  nullable    = true

  validation {
    condition     = var.admin_ssh_cidr == null || can(cidrhost(var.admin_ssh_cidr, 0))
    error_message = "admin_ssh_cidr must be a valid CIDR range or null."
  }
}

variable "container_name" {
  description = "Private Blob Storage container name."
  type        = string
  default     = "app-data"

  validation {
    condition     = can(regex("^[a-z0-9](?:[a-z0-9-]{1,61}[a-z0-9])$", var.container_name))
    error_message = "container_name must be 3-63 lowercase letters, numbers, or hyphens, and cannot start or end with a hyphen."
  }
}

variable "tags" {
  description = "Tags applied to Azure resources."
  type        = map(string)
  default = {
    environment = "development"
    managed_by  = "terraform"
  }
}

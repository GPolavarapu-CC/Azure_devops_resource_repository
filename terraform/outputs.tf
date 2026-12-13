output "resource_group_name" {
  description = "Resource group containing this deployment."
  value       = azurerm_resource_group.main.name
}

output "storage_account_name" {
  description = "Globally unique storage account name."
  value       = azurerm_storage_account.main.name
}

output "storage_container_name" {
  description = "Private Blob Storage container name."
  value       = azurerm_storage_container.app_data.name
}

output "storage_blob_endpoint" {
  description = "Blob service endpoint for the storage account."
  value       = azurerm_storage_account.main.primary_blob_endpoint
}

output "vm_private_ip_address" {
  description = "Private IPv4 address assigned to the Linux VM."
  value       = azurerm_network_interface.vm.private_ip_address
}

output "vm_public_ip_address" {
  description = "Public IP address, or null when public access is disabled."
  value       = var.enable_public_ip ? azurerm_public_ip.vm[0].ip_address : null
}

output "vm_ssh_command" {
  description = "SSH command when a public IP is enabled; otherwise use private connectivity or Azure Bastion."
  value       = var.enable_public_ip ? "ssh ${var.admin_username}@${azurerm_public_ip.vm[0].ip_address}" : "Public IP disabled; connect through private networking or Azure Bastion."
}

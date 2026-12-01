# Valid Azure Terraform - standalone fixture exceptions are documented inline
# Fixture for testing that clean code produces exit 0 from all hooks

terraform {
  required_version = ">= 1.0.0"
  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = ">= 3.0.0"
    }
  }
}

provider "azurerm" {
  features {}
}

# --- Resource Group ---

resource "azurerm_resource_group" "secure" {
  name     = "test-secure-rg"
  location = "uksouth"

  tags = {
    Environment = "dev"
    Owner       = "security-team"
  }
}

# --- Storage Account ---

resource "azurerm_storage_account" "secure" {
  # checkov:skip=CKV2_AZURE_33:Standalone account fixture has no private endpoint infrastructure.
  # checkov:skip=CKV2_AZURE_1:Standalone account fixture uses platform encryption without a Key Vault.
  name                            = "testsecurestorage"
  resource_group_name             = azurerm_resource_group.secure.name
  location                        = azurerm_resource_group.secure.location
  account_tier                    = "Standard"
  account_replication_type        = "GRS"
  min_tls_version                 = "TLS1_2"
  https_traffic_only_enabled      = true
  public_network_access_enabled   = false
  allow_nested_items_to_be_public = false
  shared_access_key_enabled       = false

  queue_properties {
    logging {
      delete                = true
      read                  = true
      write                 = true
      version               = "1.0"
      retention_policy_days = 7
    }
  }

  blob_properties {
    versioning_enabled = true
    delete_retention_policy {
      days = 7
    }
  }

  network_rules {
    default_action = "Deny"
  }

  tags = {
    Environment = "dev"
    Owner       = "security-team"
  }
}

# --- Network Security Group (restricted) ---

resource "azurerm_network_security_group" "secure" {
  name                = "test-secure-nsg"
  location            = azurerm_resource_group.secure.location
  resource_group_name = azurerm_resource_group.secure.name

  security_rule {
    name                       = "allow-https-internal"
    priority                   = 100
    direction                  = "Inbound"
    access                     = "Allow"
    protocol                   = "Tcp"
    source_port_range          = "*"
    destination_port_range     = "443"
    source_address_prefix      = "10.0.0.0/8"
    destination_address_prefix = "VirtualNetwork"
  }

  security_rule {
    name                       = "deny-all-inbound"
    priority                   = 4096
    direction                  = "Inbound"
    access                     = "Deny"
    protocol                   = "*"
    source_port_range          = "*"
    destination_port_range     = "*"
    source_address_prefix      = "*"
    destination_address_prefix = "*"
  }

  tags = {
    Environment = "dev"
    Owner       = "security-team"
  }
}

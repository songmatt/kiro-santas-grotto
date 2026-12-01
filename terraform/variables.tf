variable "region" {
  description = "AWS region provided by the workshop account. No default on purpose."
  type        = string
}

variable "team" {
  description = "Team name, used for the team tag and resource names"
  type        = string

  validation {
    condition     = can(regex("^[a-z0-9-]{1,24}$", var.team))
    error_message = "team must be 1-24 lowercase letters, digits or hyphens."
  }
}

# Registry details arrive from Team Registry and are passed in a git-ignored
# terraform.tfvars. An empty registry_url keeps the Lambda on the mock Registry.
variable "registry_url" {
  description = "Base URL of the Registry Signals API (no trailing slash). Empty means use the mock."
  type        = string
  default     = ""
}

variable "registry_token_url" {
  description = "OAuth 2.0 token URL of the Registry"
  type        = string
  default     = ""
}

variable "mulled_wine_stall_client_id" {
  description = "Registry client ID for the mulled-wine-stall shop"
  type        = string
  default     = ""
}

variable "mulled_wine_stall_client_secret" {
  description = "Registry client secret for the mulled-wine-stall shop"
  type        = string
  default     = ""
  sensitive   = true
}

variable "santas_grotto_client_id" {
  description = "Registry client ID for the santas-grotto shop"
  type        = string
  default     = ""
}

variable "santas_grotto_client_secret" {
  description = "Registry client secret for the santas-grotto shop"
  type        = string
  default     = ""
  sensitive   = true
}

# Permanent password for the five synthetic shoppers. Passed in the git-ignored
# terraform.tfvars. Without it the shoppers are created with no usable password
# (invitations are suppressed), so nobody could sign in.
variable "shopper_password" {
  description = "Password for shopper1..5@example.com (synthetic accounts). Must meet the Cognito default policy."
  type        = string
  default     = null
  sensitive   = true
}

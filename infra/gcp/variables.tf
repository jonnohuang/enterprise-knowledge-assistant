variable "project_id" {
  type        = string
  description = "New dedicated EKA project ID."
  validation {
    condition     = can(regex("^eka-[a-z0-9-]{2,25}[a-z0-9]$", var.project_id))
    error_message = "Use a dedicated eka-prefixed GCP project ID."
  }
}

variable "billing_account" {
  type        = string
  description = "Approved billing account ID without the billingAccounts/ prefix."
}

variable "folder_id" {
  type        = string
  description = "Approved parent folder ID. Null uses the authenticated owner's default project context."
  default     = null
}

variable "github_repository_id" {
  type        = string
  description = "Immutable numeric GitHub repository ID."
  validation {
    condition     = can(regex("^[0-9]+$", var.github_repository_id))
    error_message = "Use a numeric GitHub repository ID."
  }
}

variable "invokers" {
  type        = set(string)
  default     = []
  description = "Named owner or reviewer user/group members."
  validation {
    condition     = alltrue([for member in var.invokers : can(regex("^(user|group):[^ @]+@[^ @]+$", member))])
    error_message = "Cloud Run invokers must be named users or groups."
  }
}

variable "bootstrap_image" {
  type        = string
  default     = null
  description = "Exact reviewed image digest. Null prepares the registry and IAM only."
  validation {
    condition = var.bootstrap_image == null ? true : can(regex(
      "^us-central1-docker\\.pkg\\.dev/${var.project_id}/eka/desk@sha256:[0-9a-f]{64}$",
      var.bootstrap_image,
    ))
    error_message = "Use a digest in this project's EKA registry."
  }
}

variable "demo_secret_version" {
  type        = number
  default     = null
  description = "Approved positive Secret Manager version. Values stay out of Terraform."
  validation {
    condition     = var.demo_secret_version == null ? true : var.demo_secret_version > 0 && floor(var.demo_secret_version) == var.demo_secret_version
    error_message = "Use a numbered Secret Manager version."
  }
}

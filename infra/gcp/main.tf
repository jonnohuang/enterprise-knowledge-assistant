locals {
  region  = "us-central1"
  service = "eka"
  apis = toset([
    "artifactregistry.googleapis.com",
    "cloudresourcemanager.googleapis.com",
    "iam.googleapis.com",
    "iamcredentials.googleapis.com",
    "logging.googleapis.com",
    "run.googleapis.com",
    "secretmanager.googleapis.com",
    "serviceusage.googleapis.com",
    "sts.googleapis.com",
  ])
}

resource "google_project" "eka" {
  name                = "EKA Evidence Desk"
  project_id          = var.project_id
  folder_id           = var.folder_id
  billing_account     = var.billing_account
  auto_create_network = false
  deletion_policy     = "PREVENT"
}

resource "google_project_service" "eka" {
  for_each           = local.apis
  project            = google_project.eka.project_id
  service            = each.key
  disable_on_destroy = false
}

resource "google_artifact_registry_repository" "eka" {
  project       = google_project.eka.project_id
  repository_id = "eka"
  location      = local.region
  format        = "DOCKER"
  docker_config {
    immutable_tags = true
  }
  depends_on = [google_project_service.eka]
}

resource "google_service_account" "runtime" {
  project      = google_project.eka.project_id
  account_id   = "eka-runtime"
  display_name = "EKA offline runtime"
  depends_on   = [google_project_service.eka]
}

resource "google_service_account" "release" {
  project      = google_project.eka.project_id
  account_id   = "eka-release"
  display_name = "EKA release CI"
  depends_on   = [google_project_service.eka]
}

resource "google_iam_workload_identity_pool" "release" {
  project                   = google_project.eka.project_id
  workload_identity_pool_id = "eka-release"
  depends_on                = [google_project_service.eka]
}

resource "google_iam_workload_identity_pool_provider" "github" {
  project                            = google_project.eka.project_id
  workload_identity_pool_id          = google_iam_workload_identity_pool.release.workload_identity_pool_id
  workload_identity_pool_provider_id = "github"
  attribute_mapping = {
    "google.subject"          = "assertion.sub"
    "attribute.repository_id" = "assertion.repository_id"
  }
  attribute_condition = "assertion.repository_id == '${var.github_repository_id}' && assertion.ref == 'refs/heads/codex/eka-4-portfolio-release' && assertion.environment == 'eka-cloud-release' && assertion.event_name == 'workflow_dispatch' && assertion.workflow_ref.endsWith('/.github/workflows/cloud-release.yml@refs/heads/codex/eka-4-portfolio-release')"
  oidc {
    issuer_uri = "https://token.actions.githubusercontent.com"
  }
}

resource "google_service_account_iam_member" "federation" {
  service_account_id = google_service_account.release.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principalSet://iam.googleapis.com/${google_iam_workload_identity_pool.release.name}/attribute.repository_id/${var.github_repository_id}"
}

resource "google_artifact_registry_repository_iam_member" "publish" {
  project    = google_project.eka.project_id
  location   = local.region
  repository = google_artifact_registry_repository.eka.repository_id
  role       = "roles/artifactregistry.writer"
  member     = google_service_account.release.member
}

resource "google_secret_manager_secret" "demo_access" {
  project   = google_project.eka.project_id
  secret_id = "eka-demo-token"
  replication {
    user_managed {
      replicas {
        location = local.region
      }
    }
  }
  depends_on = [google_project_service.eka]
}

resource "google_secret_manager_secret_iam_member" "demo_access" {
  project   = google_project.eka.project_id
  secret_id = google_secret_manager_secret.demo_access.secret_id
  role      = "roles/secretmanager.secretAccessor"
  member    = google_service_account.runtime.member
}

resource "google_cloud_run_v2_service" "desk" {
  count                = var.bootstrap_image == null ? 0 : 1
  project              = google_project.eka.project_id
  name                 = local.service
  location             = local.region
  ingress              = "INGRESS_TRAFFIC_ALL"
  invoker_iam_disabled = false
  deletion_protection  = true

  scaling {
    max_instance_count = 1
  }
  template {
    service_account                  = google_service_account.runtime.email
    timeout                          = "30s"
    max_instance_request_concurrency = 2
    scaling {
      min_instance_count = 0
      max_instance_count = 1
    }
    containers {
      image = var.bootstrap_image
      args  = ["serve-cloud"]
      ports {
        container_port = 8080
      }
      resources {
        limits   = { cpu = "1", memory = "512Mi" }
        cpu_idle = true
      }
      env {
        name  = "EKA_CLOUD_HOST"
        value = "${local.service}-${google_project.eka.number}.${local.region}.run.app"
      }
      env {
        name = "EKA_DEMO_TOKEN"
        value_source {
          secret_key_ref {
            secret  = google_secret_manager_secret.demo_access.secret_id
            version = tostring(var.demo_secret_version)
          }
        }
      }
    }
  }

  # Terraform owns infrastructure and revision settings. The release job sends
  # only an image digest after bootstrap.
  lifecycle {
    ignore_changes = [template[0].containers[0].image]
    precondition {
      condition     = var.demo_secret_version != null
      error_message = "Create an approved secret version before the first revision."
    }
  }
  depends_on = [google_secret_manager_secret_iam_member.demo_access]
}

resource "google_cloud_run_v2_service_iam_member" "invoker" {
  for_each = var.bootstrap_image == null ? toset([]) : var.invokers
  project  = google_project.eka.project_id
  location = local.region
  name     = google_cloud_run_v2_service.desk[0].name
  role     = "roles/run.invoker"
  member   = each.value
}

resource "google_cloud_run_v2_service_iam_member" "revisions" {
  count    = var.bootstrap_image == null ? 0 : 1
  project  = google_project.eka.project_id
  location = local.region
  name     = google_cloud_run_v2_service.desk[0].name
  role     = "roles/run.developer"
  member   = google_service_account.release.member
}

resource "google_service_account_iam_member" "act_as_runtime" {
  count              = var.bootstrap_image == null ? 0 : 1
  service_account_id = google_service_account.runtime.name
  role               = "roles/iam.serviceAccountUser"
  member             = google_service_account.release.member
}

resource "google_billing_budget" "eka" {
  billing_account = var.billing_account
  display_name    = "EKA infrastructure $5 monthly"
  budget_filter {
    projects = ["projects/${google_project.eka.number}"]
  }
  amount {
    specified_amount {
      currency_code = "USD"
      units         = "5"
    }
  }
  threshold_rules {
    threshold_percent = 0.2
  }
  threshold_rules {
    threshold_percent = 0.6
    spend_basis       = "FORECASTED_SPEND"
  }
  threshold_rules {
    threshold_percent = 1
  }
}

output "workload_identity_provider" {
  value = google_iam_workload_identity_pool_provider.github.name
}

output "release_service_account" {
  value = google_service_account.release.email
}

output "service_uri" {
  value = try(google_cloud_run_v2_service.desk[0].uri, null)
}

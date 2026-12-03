# restore-test.tf - the account the yearly backup restore test acts as
#
# Once a year, .github/workflows/restore-test.yml restores the newest
# backup of the core database into a throwaway instance, checks it with
# the admin job's restore-check action, and deletes it. This file makes the
# account that workflow signs in as, and grants it the least it needs.
#
# The throwaway instance itself is not here. It lives for one run, is made
# and destroyed by the workflow, and the workflow file is its record. This
# account is standing infrastructure, so it is in Terraform.
#
# The danger is a restore aimed at the live instance, which would overwrite
# it. So the account may administer only instances whose name starts
# `quill-restore-test-`, by an IAM condition, and the workflow checks that
# the condition holds before it restores anything. See
# docs/docs/plans/2026-12-03-yearly-backup-restore-test-plan.md.

locals {
  # Every throwaway instance's name starts with this. The workflow refuses
  # any other name, and the condition below refuses the account any other
  # instance.
  restore_test_prefix = "quill-restore-test-"

  restore_test_instances = "projects/${var.project_id}/instances/${local.restore_test_prefix}"

  # The subject GitHub gives a job running in the `restore-test`
  # environment. Only such a job may act as the account. The environment
  # takes `main` only and waits for Mark's approval (infra/github).
  restore_test_subject = "repo:bailey-medics/quillmedical:environment:restore-test"
}

resource "google_service_account" "restore_test" {
  project      = var.project_id
  account_id   = "restore-test"
  display_name = "Yearly backup restore test"
  description  = "Restores a backup into a throwaway instance, checks it and deletes it. Made by infra/restore-test.tf."
}

# Only a job in the `restore-test` environment may sign in as it.
resource "google_service_account_iam_member" "restore_test_from_github" {
  service_account_id = google_service_account.restore_test.name
  role               = "roles/iam.workloadIdentityUser"
  member             = "principal://iam.googleapis.com/projects/${data.google_project.project.number}/locations/global/workloadIdentityPools/${google_iam_workload_identity_pool.github.workload_identity_pool_id}/subject/${local.restore_test_subject}"
}

# Make, restore into and delete throwaway instances, and nothing else. The
# condition keeps the live instance, quill-core-app, out of reach: this
# account cannot restore over it, change it or delete it.
resource "google_project_iam_member" "restore_test_admin_of_test_instances" {
  project = var.project_id
  role    = "roles/cloudsql.admin"
  member  = "serviceAccount:${google_service_account.restore_test.email}"

  condition {
    title       = "throwaway-restore-instances-only"
    description = "Only instances whose name starts ${local.restore_test_prefix}"
    expression  = "resource.name.startsWith(\"${local.restore_test_instances}\")"
  }
}

# Read the live instance and list its backups, to find the newest one.
# A viewer changes nothing.
resource "google_project_iam_member" "restore_test_reads_instances" {
  project = var.project_id
  role    = "roles/cloudsql.viewer"
  member  = "serviceAccount:${google_service_account.restore_test.email}"
}

# Read the network, to give the throwaway instance a private address on
# it. A viewer changes nothing.
resource "google_project_iam_member" "restore_test_reads_network" {
  project = var.project_id
  role    = "roles/compute.networkViewer"
  member  = "serviceAccount:${google_service_account.restore_test.email}"
}

# Run the admin job with ADMIN_ACTION=restore-check and RESTORE_DB_HOST
# set, which needs running with overrides, and read the execution to wait
# for it. On the admin job alone.
resource "google_cloud_run_v2_job_iam_member" "restore_test_runs_admin_job" {
  project  = var.project_id
  location = var.region
  name     = module.cloud_run_admin_job.job_name
  role     = "roles/run.jobsExecutorWithOverrides"
  member   = "serviceAccount:${google_service_account.restore_test.email}"
}

resource "google_cloud_run_v2_job_iam_member" "restore_test_reads_admin_job" {
  project  = var.project_id
  location = var.region
  name     = module.cloud_run_admin_job.job_name
  role     = "roles/run.viewer"
  member   = "serviceAccount:${google_service_account.restore_test.email}"
}

# The file restore test writes a canary under restore-test/ in the
# passports bucket, overwrites it, deletes it and brings it back from its
# versions. The condition keeps every real passport out of reach: only
# objects under that folder.
resource "google_storage_bucket_iam_member" "restore_test_canary_in_passports" {
  bucket = module.passport_storage.bucket_name
  role   = "roles/storage.objectAdmin"
  member = "serviceAccount:${google_service_account.restore_test.email}"

  condition {
    title       = "restore-test-folder-only"
    description = "Only objects under restore-test/"
    expression  = "resource.name.startsWith(\"projects/_/buckets/${module.passport_storage.bucket_name}/objects/restore-test/\")"
  }
}

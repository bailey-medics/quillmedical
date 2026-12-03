# modules/teaching-video-pipeline/main.tf - hosted video for the learning centre
#
# Two buckets and a CDN-backed path on the existing load balancer. The access
# decision stays in FastAPI: it mints a Cloud CDN signed cookie scoped to one
# module's URL prefix, and the edge validates that cookie before any origin
# fetch. Neither bucket is ever public.
#
# See docs/docs/plans/2026-08-31-gcp-video-auth-gate-plan.md, Phase 1. Phase 0
# proved the mechanism this module relies on - that Cloud CDN can serve a
# private bucket through the load balancer via the fill service account.

# ---------- Source bucket: raw uploads ----------
# Written by the backend, which mints resumable upload URLs for the admin UI.
# Nothing reads it but the transcode job, so objects are transient: once
# renditions exist in the processed bucket, the original has no further use.
resource "google_storage_bucket" "source" {
  project  = var.project_id
  name     = "quill-teaching-videos-source-${var.environment}"
  location = var.region

  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  # Soft delete off. Expiring is this bucket's job, so an expired object
  # should be gone, not held for a week more.
  soft_delete_policy {
    retention_duration_seconds = 0
  }

  # No versioning: a raw upload that is replaced is simply a new upload.
  lifecycle_rule {
    condition {
      age = var.source_retention_days
    }
    action {
      type = "Delete"
    }
  }

  # The browser uploads straight here rather than through Cloud Run, so
  # the request is cross-origin from the app and the browser sends a
  # preflight first. A bucket with no CORS policy refuses that, and the
  # upload fails before a byte is sent - with nothing in our logs, since
  # the request never reaches us.
  #
  # POST begins a resumable upload and PUT sends the chunks to the
  # session URL it returns; both are needed. Location carries that
  # session URL back to the browser, and without it the first step
  # succeeds and the second has nowhere to go.
  #
  # Range is how the browser resumes. After each chunk, and when asked
  # after a dropped connection, GCS answers 308 with Range saying how
  # many bytes it holds. A header not exposed here is hidden from the
  # page, which could then only start again from nothing.
  #
  # x-goog-if-generation-match is sent by the browser on the POST, and
  # the upload URL is signed with it, so the upload finishes only while
  # nothing is stored at the key: a file cannot be replaced after its
  # malware scan. Listed here so the preflight allows it.
  cors {
    origin          = [var.app_origin]
    method          = ["POST", "PUT", "OPTIONS"]
    response_header = ["Content-Type", "Location", "Range", "x-goog-resumable", "x-goog-if-generation-match"]
    max_age_seconds = 3600
  }
}

# ---------- Processed bucket: what learners are served ----------
# Renditions, poster frames and WebVTT captions. Versioned, and that matters
# more since the source retention came down to a day: losing a rendition means
# re-running a job over a source that has almost certainly gone, so the old
# version here is the only thing standing between a mistake and a re-upload.
resource "google_storage_bucket" "processed" {
  project  = var.project_id
  name     = "quill-teaching-videos-processed-${var.environment}"
  location = var.region

  uniform_bucket_level_access = true
  public_access_prevention    = "enforced"

  # Soft delete: a deleted object can be brought back for 7 days. Set here
  # rather than left to Google's default, so the recovery page in
  # docs/docs/infrastructure/backup-and-restore.md can state it.
  soft_delete_policy {
    retention_duration_seconds = 604800
  }

  versioning {
    enabled = true
  }
}

# ---------- Cloud CDN reads the processed bucket ----------
# The grant that makes a private-bucket origin work at all. Proven in Phase 0.
resource "google_storage_bucket_iam_member" "cdn_fill" {
  bucket = google_storage_bucket.processed.name
  role   = "roles/storage.objectViewer"
  member = "serviceAccount:service-${var.project_number}@cloud-cdn-fill.iam.gserviceaccount.com"
}

# ---------- Who writes and reads the two buckets ----------
# Granted in infra/runtime-identities.tf, to each workload's own service
# account: the backend and the transcode job on the source bucket, and the
# backend, transcode and caption jobs on the processed one. They used to be
# granted here to the default Compute Engine account, which every workload
# once shared.

# ---------- Backend bucket with CDN ----------
resource "google_compute_backend_bucket" "videos" {
  project     = var.project_id
  name        = "quill-teaching-videos-${var.environment}"
  bucket_name = google_storage_bucket.processed.name
  enable_cdn  = true

  cdn_policy {
    cache_mode  = "CACHE_ALL_STATIC"
    default_ttl = 86400
  }

  # Security headers for everything under `/videos/*`.
  #
  # These responses come straight from the bucket through the load balancer
  # and never pass through Caddy, and Cloud Storage cannot set headers of
  # this kind itself, so this is the only place they can be added. The API's
  # backend service and the landing site's backend bucket in
  # `modules/load-balancer/main.tf` carry theirs the same way.
  #
  # `DENY` is safe here where the API needed `SAMEORIGIN`: the player loads
  # these files through a `video` element and its own requests, and nothing
  # puts one in a frame.
  #
  # No Content-Security-Policy. These are media and caption files, which
  # load nothing, so a policy on them would do nothing.
  #
  # Strict-Transport-Security is the value Caddy already sends for this
  # hostname, so it makes no new promise.
  custom_response_headers = [
    "Strict-Transport-Security: max-age=63072000; includeSubDomains",
    "X-Content-Type-Options: nosniff",
    "Referrer-Policy: strict-origin-when-cross-origin",
    "X-Frame-Options: DENY",
  ]
}

# A backend bucket is not immediately referenceable by a URL map - Phase 0 hit
# `resourceNotReady` doing exactly that, and Terraform's graph does not model
# the wait. The URL map consumes the output below rather than the resource, so
# this sits between them.
resource "time_sleep" "wait_for_backend_bucket" {
  depends_on      = [google_compute_backend_bucket.videos]
  create_duration = "60s"
}

# ---------- Signing key, shared between the edge and the backend ----------
# One key, two consumers: the load balancer validates cookies with it, and
# the backend mints them with it, so the two must hold the same bytes. Set by
# hand on both, because the CDN key takes its value only as a plain argument,
# which Terraform would keep a copy of in its state. Terraform names the key
# for the backend and does nothing else with it.
#
# To set or replace it, 16 random bytes in base64url (Cloud CDN's encoding),
# put on the backend bucket and in the secret from one file:
#
#   head -c 16 /dev/urandom | base64 | tr '+/' '-_' | tr -d '=\n' > key
#   gcloud compute backend-buckets delete-signed-url-key <backend bucket> \
#     --key-name=teaching-video-key
#   gcloud compute backend-buckets add-signed-url-key <backend bucket> \
#     --key-name=teaching-video-key --key-file=key
#   gcloud secrets versions add teaching-video-signing-key --data-file=key
#   shred -u key
#
# then run the deploy, so the backend reads the new version. Cookies minted
# with the old key stop working, and a viewer reloads the page.
locals {
  signing_key_name = "teaching-video-key"
}

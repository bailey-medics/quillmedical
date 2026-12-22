# modules/load-balancer/main.tf - Global HTTPS Load Balancer with Cloud Run NEGs
#
# Enterprise-grade external Application Load Balancer per environment:
#   - Path-based routing: /api/* → backend Cloud Run, /* → frontend Cloud Run
#   - Google-managed SSL certificate (auto-renewing)
#   - HTTP → HTTPS redirect
#   - Cloud Armor rate limiting
#   - Full request logging

# ---------- Static IP ----------
resource "google_compute_global_address" "lb_ip" {
  project = var.project_id
  name    = "quill-lb-ip-${var.environment}"
}

# ---------- Cloud Armor security policy ----------
resource "google_compute_security_policy" "waf" {
  project = var.project_id
  name    = "quill-waf-${var.environment}"

  # Nothing under /api/ci/ is for the internet. Those routes are the Cloud
  # Run jobs' reports (transcode, caption, no-speech, poster, virus scan),
  # which reach the backend's own run.app address over the VPC and prove
  # themselves with an identity token. 404 rather than 403, as the app's
  # own guards answer, so the prefix is not advertised. Ahead of the
  # throttle, so a refused request is not also counted against anyone.
  # The teaching pipeline once called /api/ci/teaching/sync from GitHub over
  # this domain; it starts a job now, and that route is gone. See
  # docs/docs/plans/2026-10-17-job-callbacks-off-the-internet-plan.md.
  rule {
    action   = "deny(404)"
    priority = 900

    match {
      expr {
        expression = "request.path.startsWith('/api/ci/')"
      }
    }

    description = "Job callbacks are not reachable from the internet"
  }

  # Rate limiting: 500 requests/min per IP
  rule {
    action   = "throttle"
    priority = 1000

    match {
      versioned_expr = "SRC_IPS_V1"
      config {
        src_ip_ranges = ["*"]
      }
    }

    rate_limit_options {
      rate_limit_threshold {
        count        = 500
        interval_sec = 60
      }
      conform_action = "allow"
      exceed_action  = "deny(429)"
    }

    description = "Rate limit: 500 req/min per IP"
  }

  # Default: allow all traffic
  rule {
    action   = "allow"
    priority = 2147483647

    match {
      versioned_expr = "SRC_IPS_V1"
      config {
        src_ip_ranges = ["*"]
      }
    }

    description = "Default: allow all traffic"
  }
}

# ---------- Serverless NEGs (Cloud Run) ----------
resource "google_compute_region_network_endpoint_group" "backend" {
  project               = var.project_id
  name                  = "quill-neg-backend-${var.environment}"
  region                = var.region
  network_endpoint_type = "SERVERLESS"

  cloud_run {
    service = var.backend_service_name
  }
}

resource "google_compute_region_network_endpoint_group" "frontend" {
  project               = var.project_id
  name                  = "quill-neg-frontend-${var.environment}"
  region                = var.region
  network_endpoint_type = "SERVERLESS"

  cloud_run {
    service = var.frontend_service_name
  }
}

# ---------- Backend services ----------
resource "google_compute_backend_service" "backend" {
  project         = var.project_id
  name            = "quill-bs-backend-${var.environment}"
  protocol        = "HTTP"
  timeout_sec     = 30
  security_policy = google_compute_security_policy.waf.id

  # Pinned to what is live. Provider v8 changed the default to
  # EXTERNAL_MANAGED, and Google refuses that change on a backend service in
  # use until its staged migration has reached TEST_ALL_TRAFFIC, so leaving
  # it unset failed every apply. Moving to EXTERNAL_MANAGED is its own piece
  # of work, done through that migration, not a side effect of a bump.
  load_balancing_scheme = "EXTERNAL"

  backend {
    group = google_compute_region_network_endpoint_group.backend.id
  }

  log_config {
    enable      = true
    sample_rate = var.log_sample_rate
  }

  # The address that opened the connection, for the backend's rate limits
  # and access log. A header the load balancer adds overwrites one of the
  # same name the client sent, so unlike X-Forwarded-For, whose leading
  # entries the client writes, this cannot be forged. The backend reads it
  # through TRUSTED_CLIENT_IP_HEADER, set beside it in infra/main.tf; the
  # two names must match. See backend/app/client_address.py.
  custom_request_headers = [
    "X-Quill-Client-IP: {client_ip_address}",
  ]

  # Security headers for every API response.
  #
  # `/api/*` is routed straight to the backend service and never passes
  # through Caddy, which is where the application's pages get theirs, so
  # until now these responses went out with none. Setting them here rather
  # than in a FastAPI middleware covers every route, including ones not
  # written yet. The frontend service below is deliberately left alone:
  # Caddy already sets its headers.
  #
  # The load balancer overwrites a header of the same name that the backend
  # sent, so a route cannot loosen or tighten any of these for itself, and
  # none of them is sent twice. That is why the framing rule below has to
  # suit every route at once.
  #
  # Framing is allowed from this origin and no other: `SAMEORIGIN` and
  # `frame-ancestors 'self'`, not `DENY` and `'none'`. The certificate page
  # shows a PDF by handing an `/api/passport/…/attachments/…` URL to an
  # iframe (`components/documents/Document.tsx`), and with `DENY` Chrome
  # and Firefox both refuse to draw it. Another site still cannot frame an
  # API response, which is what the header is for.
  #
  # `default-src 'none'` is far tighter than the application's policy,
  # because an API response should load nothing at all. Chrome 154 and
  # Firefox 154 both draw a framed PDF under it in their built-in viewers.
  #
  # Strict-Transport-Security is the value Caddy already sends for this
  # hostname, so it makes no new promise. No `preload` token, for the
  # reason given in `caddy/prod/Caddyfile`.
  custom_response_headers = [
    "Content-Security-Policy: default-src 'none'; frame-ancestors 'self'",
    "Strict-Transport-Security: max-age=63072000; includeSubDomains",
    "X-Content-Type-Options: nosniff",
    "Referrer-Policy: strict-origin-when-cross-origin",
    "X-Frame-Options: SAMEORIGIN",
  ]
}

resource "google_compute_backend_service" "frontend" {
  project         = var.project_id
  name            = "quill-bs-frontend-${var.environment}"
  protocol        = "HTTP"
  timeout_sec     = 30
  security_policy = google_compute_security_policy.waf.id

  # Pinned to what is live; see the backend service above.
  load_balancing_scheme = "EXTERNAL"

  backend {
    group = google_compute_region_network_endpoint_group.frontend.id
  }

  log_config {
    enable      = true
    sample_rate = var.log_sample_rate
  }
}

# ---------- URL map (path-based routing) ----------
resource "google_compute_url_map" "https" {
  project         = var.project_id
  name            = "quill-url-map-${var.environment}"
  default_service = google_compute_backend_service.frontend.id

  host_rule {
    hosts        = var.domains
    path_matcher = "quill-paths"
  }

  path_matcher {
    name            = "quill-paths"
    default_service = google_compute_backend_service.frontend.id

    # One dynamic block over one list, never a static rule plus a dynamic one
    # beside it: the dynamic block replaces the whole set rather than appending,
    # so the pair would plan `/api/*` -> null and take the API down. Learned the
    # hard way in the Phase 0 spike; see that plan's findings.
    dynamic "path_rule" {
      for_each = concat(
        [{
          paths   = ["/api", "/api/*"]
          service = google_compute_backend_service.backend.id
          # The API is proxied as-is: FastAPI routes on the full path.
          rewrite = null
        }],
        # Absent outside teaching, so prod and staging render the same single
        # rule they always have.
        var.videos_backend_bucket_id != null ? [{
          paths   = ["/videos/*"]
          service = var.videos_backend_bucket_id
          # A backend bucket does not strip the matched prefix: without
          # this, `/videos/1/mod/x.mp4` asks the bucket for the object key
          # `videos/1/mod/x.mp4`, and the transcode job writes
          # `1/mod/x.mp4`. The mismatch presents as a 404 on a file
          # plainly in the bucket - a black player and a dead play
          # button, with nothing to say why.
          #
          # Rewriting to `/` makes the key the path after `/videos/`,
          # which is what `media_object_path` produces.
          #
          # The signed cookie is unaffected. Its `URLPrefix` covers the
          # request URL - `.../videos/{org}/{module}/` - and Cloud CDN
          # checks that before this rewrite, so the module boundary is
          # exactly where it was.
          rewrite = "/"
        }] : [],
        # Screenshots for the in-app guides, public and unsigned. Rewritten
        # to `/` for the reason above: the workflow uploads
        # `<guide>/<name>.png`, and without the rewrite the bucket would be
        # asked for `guide-assets/<guide>/<name>.png`.
        var.guide_assets_backend_bucket_id != null ? [{
          paths   = ["/guide-assets/*"]
          service = var.guide_assets_backend_bucket_id
          rewrite = "/"
        }] : []
      )
      content {
        paths   = path_rule.value.paths
        service = path_rule.value.service

        # Rendered only for a rule that asks for one, so the API rule is
        # byte-for-byte what it was.
        dynamic "route_action" {
          for_each = path_rule.value.rewrite != null ? [path_rule.value.rewrite] : []
          content {
            url_rewrite {
              path_prefix_rewrite = route_action.value
            }
          }
        }
      }
    }
  }

  # Landing page host rule (when landing_domain is set)
  dynamic "host_rule" {
    for_each = var.landing_domain != null ? [var.landing_domain] : []
    content {
      hosts        = [host_rule.value, "www.${host_rule.value}"]
      path_matcher = "landing"
    }
  }

  dynamic "path_matcher" {
    for_each = var.landing_domain != null ? [1] : []
    content {
      name            = "landing"
      default_service = google_compute_backend_bucket.landing[0].id
    }
  }
}

# ---------- Landing page: GCS bucket + backend bucket ----------
# In London, like every other bucket in the project. It replaced a bucket
# in the `EU` multi-region: a bucket's location is fixed when it is made, so
# the site was moved by filling this one, serving from it, then removing the
# old one - see docs/docs/plans/2026-11-01-landing-bucket-uk-plan.md. The
# `-uk` name stays because bucket names are global, and the old name could
# only be reused by moving the site a second time.
resource "google_storage_bucket" "landing_uk" {
  count    = var.landing_domain != null ? 1 : 0
  project  = var.project_id
  name     = "${var.project_id}-landing-uk"
  location = "europe-west2"

  website {
    main_page_suffix = "index.html"
    not_found_page   = "not-found.html"
  }

  uniform_bucket_level_access = true
  force_destroy               = true

  # Soft delete: a deleted object can be brought back for 7 days. Set here
  # rather than left to Google's default, so the recovery page in
  # docs/docs/infrastructure/backup-and-restore.md can state it.
  soft_delete_policy {
    retention_duration_seconds = 604800
  }
}

resource "google_storage_bucket_iam_member" "landing_uk_public" {
  count  = var.landing_domain != null ? 1 : 0
  bucket = google_storage_bucket.landing_uk[0].name
  role   = "roles/storage.objectViewer"
  member = "allUsers"
}

resource "google_compute_backend_bucket" "landing" {
  count       = var.landing_domain != null ? 1 : 0
  project     = var.project_id
  name        = "quill-landing-${var.environment}"
  bucket_name = google_storage_bucket.landing_uk[0].name
  enable_cdn  = true

  # The CDN obeys each object's own Cache-Control, which
  # `.github/scripts/public-site/deploy-to-gcs.sh` sets per file type: a
  # year for hashed assets, a day for email images, 30 days for other static
  # files and no-cache for HTML. That script is then the one place cache
  # lifetimes are decided.
  #
  # This is not a default to tidy away. Without it Cloud CDN uses
  # CACHE_ALL_STATIC with a client TTL of an hour, and cuts the year-long
  # max-age on hashed assets down to `max-age=3600` on the way to the
  # browser.
  #
  # In this mode a response with no Cache-Control is not cached at all,
  # which is safe because the deploy gives every object one. The TTL fields
  # (`client_ttl`, `default_ttl`, `max_ttl`) must be left unset alongside it.
  #
  # `request_coalescing` is written out because the provider does not keep
  # Google's value for it: left out of the block, every plan sets it to null.
  # On, the CDN answers identical requests that arrive together with one
  # fetch from the bucket.
  cdn_policy {
    cache_mode         = "USE_ORIGIN_HEADERS"
    request_coalescing = true
  }

  # Security headers for the marketing site.
  #
  # They have to be set here rather than in `caddy/prod/Caddyfile`, which
  # carries the equivalent set for the application: this site is served
  # straight from the bucket through the load balancer and never passes
  # through Caddy, so until now it went out with no security headers at all.
  # Cloud Storage cannot set them either - it serves a fixed set of its own -
  # so the load balancer is the only place left.
  #
  # The policy is stricter than the application's, because the site earns it.
  # Checked against the built output rather than the source: it emits no
  # inline script, no iframe, no form, no `data:` URI and no request to any
  # other host. `script-src 'self'` therefore needs no `'unsafe-inline'`,
  # which is the half of a policy that actually stops cross-site scripting.
  #
  # `style-src` does need it, for two reasons that are not going away:
  # Mantine writes its CSS variables into a `<style>` element at runtime, and
  # the page template sets the dark background as an inline attribute on
  # `<html>` and `<body>` so the site does not flash white before the
  # stylesheet arrives. Inline styles are a far smaller risk than inline
  # script.
  #
  # `data:` is deliberately absent from `img-src`. Nothing in the build uses
  # one, so adding it later should be a decision rather than an inheritance.
  #
  # Strict-Transport-Security is deliberately at five minutes - step one of a
  # three-step ramp, not a finished value.
  #
  # The header is stored by the visitor's browser rather than by us, so its
  # duration is a promise that cannot be withdrawn: sending a shorter one
  # later reaches only the people who come back. `includeSubDomains` compounds
  # that by covering subdomains that do not exist yet, and one which is not
  # ready for HTTPS on its first day would be unreachable - with no warning to
  # click past - for everyone who had ever visited this site.
  #
  # Five minutes proves the mechanism against a promise short enough to wait
  # out. One day comes next, then two years with `includeSubDomains` once
  # every subdomain that is wanted is known to serve HTTPS.
  #
  # No `preload` token, and not by oversight. It means nothing unless the
  # domain is submitted at hstspreload.org, and removal from a list shipped
  # inside browsers takes months.
  custom_response_headers = [
    "Content-Security-Policy: default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self'; font-src 'self'; connect-src 'self'; frame-src 'none'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'",
    "Strict-Transport-Security: max-age=300",
    "X-Content-Type-Options: nosniff",
    "Referrer-Policy: strict-origin-when-cross-origin",
    "Permissions-Policy: camera=(), microphone=(), geolocation=()",
    "X-Frame-Options: DENY",
  ]
}

# ---------- Google-managed SSL certificate ----------
#
# The name carries a hash of the domain list, so changing the domains
# changes the name.
#
# A managed certificate's domain list cannot be edited: Terraform has to
# replace the resource, and `create_before_destroy` means the new one is
# created while the old is still there. With a fixed name that is a
# guaranteed 409, `The resource 'quill-cert-v5-app' already exists`, which
# is what stopped the apply that added `quill-medical.com` to the app
# environment on 2026-09-22. An earlier hotfix bumped `v4` to `v5` by hand
# for the same reason; a name that follows the domains needs no hand.
#
# `create_before_destroy` is the load-bearing half. A managed certificate
# takes fifteen to sixty minutes to validate, and the HTTPS proxy keeps
# serving the old one until the new one is attached, so replacing it this
# way is not an outage. Destroying first would be.
locals {
  cert_domains = concat(
    var.domains,
    var.landing_domain != null ? [var.landing_domain, "www.${var.landing_domain}"] : []
  )

  # Eight characters is plenty to separate one domain list from the next,
  # and the name has to stay inside Compute's 63-character limit.
  cert_suffix = substr(sha256(join(",", local.cert_domains)), 0, 8)
}

resource "google_compute_managed_ssl_certificate" "cert" {
  project = var.project_id
  name    = "quill-cert-${var.environment}-${local.cert_suffix}"

  managed {
    domains = local.cert_domains
  }

  lifecycle {
    create_before_destroy = true
  }
}

# ---------- TLS policy ----------
# TLS 1.2 is the oldest version the load balancer accepts, as NHS buyers and
# the Data Security and Protection Toolkit expect. Without a policy Google's
# default also accepts TLS 1.0 and 1.1.
#
# MODERN at TLS 1.2 allows only the ECDHE cipher suites, so every connection
# has forward secrecy. RESTRICTED would also drop the CBC suites, which risks
# locking out older managed desktops for little gain. COMPATIBLE would keep
# the RSA key-exchange suites, which have no forward secrecy.
#
# .github/scripts/terraform/check-tls-versions.sh checks the live result
# after every apply.
resource "google_compute_ssl_policy" "https" {
  project         = var.project_id
  name            = "quill-ssl-policy-${var.environment}"
  profile         = "MODERN"
  min_tls_version = "TLS_1_2"
}

# ---------- HTTPS proxy + forwarding rule ----------
resource "google_compute_target_https_proxy" "https" {
  project          = var.project_id
  name             = "quill-https-proxy-${var.environment}"
  url_map          = google_compute_url_map.https.id
  ssl_certificates = [google_compute_managed_ssl_certificate.cert.id]
  ssl_policy       = google_compute_ssl_policy.https.id
}

resource "google_compute_global_forwarding_rule" "https" {
  project    = var.project_id
  name       = "quill-https-rule-${var.environment}"
  target     = google_compute_target_https_proxy.https.id
  port_range = "443"
  ip_address = google_compute_global_address.lb_ip.address

  # Pinned to what is live; see the backend services.
  load_balancing_scheme = "EXTERNAL"
}

# ---------- HTTP → HTTPS redirect ----------
resource "google_compute_url_map" "http_redirect" {
  project = var.project_id
  name    = "quill-http-redirect-${var.environment}"

  default_url_redirect {
    https_redirect         = true
    redirect_response_code = "MOVED_PERMANENTLY_DEFAULT"
    strip_query            = false
  }
}

resource "google_compute_target_http_proxy" "http" {
  project = var.project_id
  name    = "quill-http-proxy-${var.environment}"
  url_map = google_compute_url_map.http_redirect.id
}

resource "google_compute_global_forwarding_rule" "http" {
  project    = var.project_id
  name       = "quill-http-rule-${var.environment}"
  target     = google_compute_target_http_proxy.http.id
  port_range = "80"
  ip_address = google_compute_global_address.lb_ip.address

  # EXTERNAL_MANAGED, unlike every other part of this load balancer: the v8
  # provider recreated this rule under its new default before anything was
  # pinned. It carries only the HTTPS redirect, with no backend behind it,
  # so the mismatch is harmless, and pinning it back to EXTERNAL would
  # replace the rule for no gain. It joins the rest when they migrate.
  load_balancing_scheme = "EXTERNAL_MANAGED"
}

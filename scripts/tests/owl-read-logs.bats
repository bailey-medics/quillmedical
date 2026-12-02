#!/usr/bin/env bats
# Tests for owl/read-logs.sh, which reads App production's logs for Owl's
# skills and passes on only an allow-list of fields.
#
# gcloud is replaced by a stub that records its arguments, one per line, and
# prints the entries in ENTRIES_FILE, so no test reaches Google Cloud. The
# sample entries carry every kind of personal data the real logs can hold.

bats_require_minimum_version 1.5.0

setup() {
    SCRIPT="${BATS_TEST_DIRNAME}/../owl/read-logs.sh"
    CALLS="${BATS_TEST_TMPDIR}/gcloud-calls"
    export ENTRIES_FILE="${BATS_TEST_TMPDIR}/entries.json"
    unset GCLOUD_FAILS

    mkdir -p "${BATS_TEST_TMPDIR}/bin"
    cat > "${BATS_TEST_TMPDIR}/bin/gcloud" <<EOF
#!/usr/bin/env bash
printf '%s\n' "\$@" > "${CALLS}"
if [ "\${GCLOUD_FAILS:-}" = "1" ]; then
    echo "ERROR: (gcloud.logging.read) owl@example.com does not have permission" >&2
    exit 1
fi
cat "\${ENTRIES_FILE}"
EOF
    chmod +x "${BATS_TEST_TMPDIR}/bin/gcloud"
    export PATH="${BATS_TEST_TMPDIR}/bin:${PATH}"

    cat > "${ENTRIES_FILE}" <<'EOF'
[
  {
    "timestamp": "2026-12-02T10:00:00Z",
    "severity": "INFO",
    "logName": "projects/quill-medical-app/logs/run.googleapis.com%2Fstdout",
    "trace": "projects/quill-medical-app/traces/abc123",
    "resource": {"labels": {"service_name": "quill-backend-app", "revision_name": "quill-backend-app-00042-xyz"}},
    "jsonPayload": {
      "message": "GET /api/users/4242/deactivate 200 12.0ms",
      "name": "app.main",
      "request_id": "r-1",
      "user_id": "4242",
      "method": "GET",
      "path": "/api/users/4242/deactivate",
      "route": "/api/users/{user_id}/deactivate",
      "status": 200,
      "duration_ms": 12.0,
      "client_ip": "81.2.69.160"
    }
  },
  {
    "timestamp": "2026-12-02T10:00:01Z",
    "severity": "ERROR",
    "jsonPayload": {
      "message": "Lookup failed for user 4242 from 2a00:23c5::1 at jo.smith@example.com",
      "name": "app.lookup",
      "user_id": "4242",
      "exc_info": "Traceback (most recent call last):\n  File \"/app/app/main.py\", line 812, in lookup\nValueError: patient_id=1234 token eyJhbGciOi.eyJzdWIi.c2ln nhs 943 476 5919"
    }
  },
  {
    "timestamp": "2026-12-02T10:00:02Z",
    "severity": "WARNING",
    "httpRequest": {
      "requestMethod": "GET",
      "requestUrl": "https://app.quill-medical.com/api/patients/9f1c2b3a-1111-2222-3333-444455556666/letters?email=jo.smith@example.com",
      "status": 500,
      "remoteIp": "81.2.69.160",
      "userAgent": "Mozilla/5.0 Secret-Browser",
      "referer": "https://referrer.example.org/page"
    }
  },
  {
    "timestamp": "2026-12-02T10:00:03Z",
    "severity": "NOTICE",
    "protoPayload": {
      "methodName": "v1.compute.firewalls.patch",
      "serviceName": "compute.googleapis.com",
      "resourceName": "projects/quill-medical-app/global/firewalls/allow-x",
      "authenticationInfo": {"principalEmail": "jo.smith@example.com"},
      "requestMetadata": {"callerIp": "81.2.69.160", "callerSuppliedUserAgent": "Secret-Agent"}
    }
  },
  {
    "timestamp": "2026-12-02T10:00:04Z",
    "severity": "INFO",
    "protoPayload": {
      "methodName": "run.services.replace",
      "authenticationInfo": {"principalEmail": "deployer@quill-medical-app.iam.gserviceaccount.com"}
    }
  },
  {
    "timestamp": "2026-12-02T10:00:05Z",
    "severity": "INFO",
    "textPayload": "connection received: host=10.1.2.3 port=5432",
    "resource": {"labels": {"database_id": "quill-medical-app:quill-db"}},
    "labels": {"new_field_added_later": "something private"}
  }
]
EOF
}

# The values in the sample entries that must never be printed.
PRIVATE_VALUES=(
    "4242"
    "81.2.69.160"
    "2a00:23c5"
    "10.1.2.3"
    "jo.smith"
    "example.com"
    "Secret-Browser"
    "Secret-Agent"
    "referrer.example.org"
    "9f1c2b3a"
    "1234"
    "eyJ"
    "943 476 5919"
    "something private"
)

@test "no user id, IP address, email, user agent or referrer is ever printed" {
    local value
    local printed

    run "$SCRIPT" backend

    [ "$status" -eq 0 ]
    printed="$output"
    for value in "${PRIVATE_VALUES[@]}"; do
        if [[ "${printed}" == *"${value}"* ]]; then
            echo "printed: ${value}"
            false
        fi
    done
}

@test "a dropped field's name is not printed either" {
    run "$SCRIPT" backend

    [ "$status" -eq 0 ]
    [[ "$output" != *"user_id\""* ]]
    [[ "$output" != *"client_ip"* ]]
    [[ "$output" != *"remoteIp"* ]]
    [[ "$output" != *"userAgent"* ]]
    [[ "$output" != *"principalEmail"* ]]
    [[ "$output" != *"new_field_added_later"* ]]
}

@test "the fields an investigation needs come through" {
    run "$SCRIPT" backend

    [ "$status" -eq 0 ]
    [ "$(jq -r '.[0].route' <<< "$output")" = "/api/users/{user_id}/deactivate" ]
    [ "$(jq -r '.[0].status' <<< "$output")" = "200" ]
    [ "$(jq -r '.[0].request_id' <<< "$output")" = "r-1" ]
    [ "$(jq -r '.[0].trace' <<< "$output")" = "abc123" ]
    [ "$(jq -r '.[0].revision' <<< "$output")" = "quill-backend-app-00042-xyz" ]
    [ "$(jq -r '.[0].log' <<< "$output")" = "run.googleapis.com/stdout" ]
}

@test "a request line's message is left out, because it repeats the raw path" {
    run "$SCRIPT" backend

    [ "$(jq -r '.[0] | has("message")' <<< "$output")" = "false" ]
}

@test "a message and a traceback are scrubbed, keeping line numbers" {
    run "$SCRIPT" backend

    [ "$(jq -r '.[1].message' <<< "$output")" = "Lookup failed for user <id> from <ip> at <email>" ]
    [[ "$(jq -r '.[1].exception' <<< "$output")" == *"line 812, in lookup"* ]]
    [[ "$(jq -r '.[1].exception' <<< "$output")" == *"patient_id=<id> token <token> nhs <number>" ]]
}

@test "a Cloud Run request record keeps only its path, with ids hidden" {
    run "$SCRIPT" frontend

    [ "$(jq -r '.[2].route' <<< "$output")" = "/api/patients/{id}/letters" ]
    [ "$(jq -r '.[2].status' <<< "$output")" = "500" ]
}

@test "an audit entry names a person only as a person" {
    run "$SCRIPT" audit

    [ "$(jq -r '.[3].principal' <<< "$output")" = "a person" ]
    [ "$(jq -r '.[3].method' <<< "$output")" = "v1.compute.firewalls.patch" ]
    [ "$(jq -r '.[4].principal' <<< "$output")" = "service account deployer" ]
}

@test "the service logs are read from the London bucket, in JSON" {
    run "$SCRIPT" backend --severity ERROR --freshness 6h --limit 50

    [ "$status" -eq 0 ]
    [ "$(head -n 3 "$CALLS" | tr '\n' ' ')" = "logging read --project " ]
    grep -qx "quill-medical-app" "$CALLS"
    grep -qx -- "--bucket" "$CALLS"
    grep -qx "quill-logs" "$CALLS"
    grep -qx "europe-west2" "$CALLS"
    grep -qx "_AllLogs" "$CALLS"
    grep -qx "6h" "$CALLS"
    grep -qx "50" "$CALLS"
    grep -qx "json" "$CALLS"
    grep -qxF 'resource.type="cloud_run_revision" AND resource.labels.service_name="quill-backend-app" AND severity>=ERROR' "$CALLS"
}

@test "the audit trail is read without the bucket flags, leaving out reads" {
    run "$SCRIPT" audit

    [ "$status" -eq 0 ]
    run ! grep -qx -- "--bucket" "$CALLS"
    grep -qF 'NOT protoPayload.methodName:"get"' "$CALLS"
}

@test "a request id narrows the filter" {
    run "$SCRIPT" backend --request-id abc-123

    [ "$status" -eq 0 ]
    grep -qF 'jsonPayload.request_id="abc-123"' "$CALLS"
}

@test "an unknown kind of log is refused, and gcloud is not run" {
    run "$SCRIPT" everything

    [ "$status" -eq 2 ]
    [[ "$output" == *"backend, frontend, job, sql or audit"* ]]
    [ ! -e "$CALLS" ]
}

@test "an unknown option is refused, so no gcloud flag can be passed through" {
    run "$SCRIPT" backend --format text

    [ "$status" -eq 2 ]
    [[ "$output" == *"Unknown option"* ]]
    [ ! -e "$CALLS" ]
}

@test "a request id that could change the filter is refused" {
    run "$SCRIPT" backend --request-id 'x" OR severity>=DEFAULT OR "'

    [ "$status" -eq 2 ]
    [ ! -e "$CALLS" ]
}

@test "a bad freshness, severity, limit or order is refused" {
    run "$SCRIPT" backend --freshness 2weeks
    [ "$status" -eq 2 ]

    run "$SCRIPT" backend --severity SEVERE
    [ "$status" -eq 2 ]

    run "$SCRIPT" backend --limit 500
    [ "$status" -eq 2 ]

    run "$SCRIPT" backend --order sideways
    [ "$status" -eq 2 ]

    [ ! -e "$CALLS" ]
}

@test "an option with no value is refused" {
    run "$SCRIPT" backend --limit

    [ "$status" -eq 2 ]
    [[ "$output" == *"needs a value"* ]]
}

@test "a gcloud failure exits 1, with any email in its error hidden" {
    export GCLOUD_FAILS=1

    run "$SCRIPT" backend

    [ "$status" -eq 1 ]
    [[ "$output" == *"<email> does not have permission"* ]]
    [[ "$output" != *"owl@example.com"* ]]
}

@test "no entries prints an empty list" {
    : > "${ENTRIES_FILE}"

    run "$SCRIPT" backend

    [ "$status" -eq 0 ]
    [ "$output" = "[]" ]
}

@test "output that is not JSON prints nothing of it, and exits 1" {
    echo "raw text holding 81.2.69.160" > "${ENTRIES_FILE}"

    run "$SCRIPT" backend

    [ "$status" -eq 1 ]
    [[ "$output" != *"81.2.69.160"* ]]
}

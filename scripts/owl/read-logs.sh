#!/usr/bin/env bash
# Reads App production's logs for Owl's skills, passing on only the fields
# an investigation needs, so no user id, IP address or email reaches the
# Claude session.
#
# Usage: read-logs.sh <backend|frontend|job|sql|audit> [--freshness 2h]
#                     [--severity ERROR] [--request-id <id>] [--limit 20]
#                     [--order asc|desc]
#
#   backend, frontend  the Cloud Run services quill-backend-app and
#                      quill-frontend-app
#   job                the Cloud Run jobs, such as the admin job
#   sql                the Cloud SQL instance
#   audit              the audit trail, leaving out reads (get and list)
#
# Owl's session may run this without a prompt, where a bare `gcloud logging
# read` may not, because the raw read hands the session every field of every
# entry. The logs hold a user id on every backend line, the caller's IP
# address on the request line, Cloud Run's own request records with the IP
# address, user agent and full address, and the audit trail with the email
# of whoever made a change. Sending those to the session sends them outside
# the organisation.
#
# So every gcloud flag is fixed here, the filter is built from the options
# above and nothing else, and each entry is rebuilt from an allow-list:
#
# - when, how severe, and which log, service, revision, job or database
# - the trace and request ids, which tie lines together without naming
#   anybody
# - method, route template, status and duration. A request's address is cut
#   down to its path, with any number, UUID or long token in it shown as
#   {id}, and its query string dropped
# - the message and any traceback, scrubbed of emails, IP addresses, UUIDs,
#   tokens, 10-digit numbers, query strings, numbers in a path and numbers
#   after a word such as "user" or "patient". A request line's message is
#   left out, because it repeats the raw path
# - for the audit trail: the method, the API, the resource and the status.
#   Whoever made the change is shown as "service account <name>" or "a
#   person", never an email
#
# A field not on the list is dropped, so a field added to the logs later
# stays out until somebody adds it here. Scrubbing free text is a best
# effort: it catches the shapes above, not every way a message could name
# somebody.
#
# Exit codes:
#   0  read, and the entries printed as a JSON array (`[]` for none)
#   1  gcloud or jq failed; gcloud's error is printed with emails scrubbed
#   2  wrong usage
set -euo pipefail

readonly PROJECT="quill-medical-app"
readonly BUCKET="quill-logs"
readonly LOCATION="europe-west2"

readonly FRESHNESS_PATTERN='^[1-9][0-9]{0,2}[mhd]$'
readonly REQUEST_ID_PATTERN='^[A-Za-z0-9-]{1,64}$'
readonly LIMIT_PATTERN='^[1-9][0-9]{0,2}$'
readonly MAX_LIMIT=200
readonly SEVERITIES="DEFAULT DEBUG INFO NOTICE WARNING ERROR CRITICAL ALERT EMERGENCY"

readonly USAGE="Usage: read-logs.sh <backend|frontend|job|sql|audit> [--freshness 2h] [--severity ERROR] [--request-id <id>] [--limit 20] [--order asc|desc]"

# The allow-list. Reads gcloud's JSON array and prints a new one holding only
# the fields named here.
read -r -d '' ALLOW_LIST <<'EOF' || true
def scrub:
  gsub("eyJ[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]+\\.[A-Za-z0-9_-]*"; "<token>")
  | gsub("[A-Za-z0-9._%+-]+(@|%40)[A-Za-z0-9.-]+\\.[A-Za-z]{2,}"; "<email>")
  | gsub("[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"; "<uuid>")
  | gsub("\\b(?:[0-9]{1,3}\\.){3}[0-9]{1,3}\\b"; "<ip>")
  | gsub("\\b(?:[0-9a-fA-F]{1,4}:){7}[0-9a-fA-F]{1,4}\\b"; "<ip>")
  | gsub("(?:[0-9a-fA-F]{1,4}(?::[0-9a-fA-F]{1,4})*)?::(?:[0-9a-fA-F]{1,4}(?::[0-9a-fA-F]{1,4})*)?"; "<ip>")
  | gsub("(?<word>(?i:user|patient|account|subject|member|person|owner)(?:[ _-]?(?i:id))?)(?<gap>[\\s:=#\"']*)[0-9]+"; "\(.word)\(.gap)<id>")
  | gsub("\\?[^\\s\"']+"; "?<query>")
  | gsub("/[0-9]+(?=[/#\\s\"']|$)"; "/{id}")
  | gsub("\\b[0-9]{3} ?[0-9]{3} ?[0-9]{4}\\b"; "<number>")
  | .[0:4000];

def scrubbed: if type == "string" then scrub else null end;

def id_like:
  test("^[0-9]+$")
  or test("@|%40")
  or test("^[0-9a-fA-F-]{16,}$")
  or (length >= 12 and test("[0-9]"));

def path_template:
  if type != "string" then null
  else
    sub("^[A-Za-z]+://[^/]*"; "")
    | sub("[?#].*$"; "")
    | split("/")
    | map(if id_like then "{id}" else . end)
    | join("/")
    | scrub
  end;

def short_log:
  (.logName // "") | split("/logs/") | .[1] // null
  | if type == "string" then gsub("%2F"; "/") else null end;

def principal:
  if type != "string" then null
  elif test("\\.gserviceaccount\\.com$") then "service account " + (split("@") | .[0])
  else "a person"
  end;

def drop_empty: with_entries(select(.value != null and .value != ""));

def audit_entry:
  {
    timestamp,
    severity,
    log: short_log,
    method: .protoPayload.methodName,
    api: .protoPayload.serviceName,
    resource: (.protoPayload.resourceName | scrubbed),
    status: .protoPayload.status.code,
    status_message: (.protoPayload.status.message | scrubbed),
    principal: (.protoPayload.authenticationInfo.principalEmail | principal)
  };

def app_entry:
  (if (.jsonPayload | type) == "object" then .jsonPayload else {} end) as $json
  | (.resource.labels // {}) as $labels
  | ($json.route != null or $json.path != null) as $request_line
  | {
      timestamp,
      severity,
      log: short_log,
      service: ($labels.service_name // $labels.job_name // $labels.database_id),
      revision: $labels.revision_name,
      trace: (.trace | if type == "string" then split("/") | last else null end),
      logger: $json.name,
      request_id: ($json.request_id | if type == "string" then scrub else null end),
      method: ($json.method // .httpRequest.requestMethod),
      route: (
        ($json.route | scrubbed)
        // ($json.path | path_template)
        // (.httpRequest.requestUrl | path_template)
      ),
      status: ($json.status // .httpRequest.status),
      duration_ms: $json.duration_ms,
      latency: .httpRequest.latency,
      message: (
        if $request_line then null
        else ($json.message // .textPayload) | scrubbed
        end
      ),
      exception: ($json.exc_info | scrubbed)
    };

[
  .[]
  | if (.protoPayload | type) == "object" then audit_entry else app_entry end
  | drop_empty
]
EOF
readonly ALLOW_LIST

# Prints the filter for one kind of log, narrowed by severity and request
# id when they are given.
build_filter() {
    local kind="$1"
    local severity="$2"
    local request_id="$3"
    local filter

    case "${kind}" in
        backend)
            filter='resource.type="cloud_run_revision" AND resource.labels.service_name="quill-backend-app"'
            ;;
        frontend)
            filter='resource.type="cloud_run_revision" AND resource.labels.service_name="quill-frontend-app"'
            ;;
        job)
            filter='resource.type="cloud_run_job"'
            ;;
        sql)
            filter='resource.type="cloudsql_database"'
            ;;
        audit)
            filter='logName:"cloudaudit.googleapis.com" AND NOT protoPayload.methodName:"get" AND NOT protoPayload.methodName:"list"'
            ;;
    esac

    if [ -n "${severity}" ]; then
        filter="${filter} AND severity>=${severity}"
    fi

    if [ -n "${request_id}" ]; then
        filter="${filter} AND jsonPayload.request_id=\"${request_id}\""
    fi

    printf '%s' "${filter}"
}

# Prints the bucket flags for every kind but the audit trail, which lives
# in Google's _Required bucket that a plain read already searches.
bucket_flags() {
    local kind="$1"

    if [ "${kind}" = "audit" ]; then
        return 0
    fi

    printf '%s\n' --bucket "${BUCKET}" --location "${LOCATION}" --view _AllLogs
}

usage_error() {
    local message="$1"

    echo "✗ ${message}" >&2
    echo "${USAGE}" >&2
    exit 2
}

# Prints gcloud's error with any email address in it hidden, since an
# error can name the account that ran it.
print_scrubbed_error() {
    local error_file="$1"

    sed -E 's/[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/<email>/g' "${error_file}" >&2
}

main() {
    local kind="${1:-}"
    local freshness="2h"
    local severity=""
    local request_id=""
    local limit="20"
    local order="asc"
    local filter
    local entries
    local error_file
    local -a flags

    case "${kind}" in
        backend | frontend | job | sql | audit) shift ;;
        *) usage_error "Name which logs to read: backend, frontend, job, sql or audit." ;;
    esac

    while [ "$#" -gt 0 ]; do
        if [ "$#" -lt 2 ]; then
            usage_error "${1} needs a value."
        fi

        case "$1" in
            --freshness) freshness="$2" ;;
            --severity) severity="$2" ;;
            --request-id) request_id="$2" ;;
            --limit) limit="$2" ;;
            --order) order="$2" ;;
            *) usage_error "Unknown option: ${1}." ;;
        esac
        shift 2
    done

    if [[ ! "${freshness}" =~ ${FRESHNESS_PATTERN} ]]; then
        usage_error "--freshness takes a number then m, h or d, such as 2h."
    fi
    if [ -n "${severity}" ] && [[ " ${SEVERITIES} " != *" ${severity} "* ]]; then
        usage_error "--severity takes one of: ${SEVERITIES}."
    fi
    if [ -n "${request_id}" ] && [[ ! "${request_id}" =~ ${REQUEST_ID_PATTERN} ]]; then
        usage_error "--request-id takes letters, digits and hyphens only."
    fi
    if [[ ! "${limit}" =~ ${LIMIT_PATTERN} ]] || [ "${limit}" -gt "${MAX_LIMIT}" ]; then
        usage_error "--limit takes a number from 1 to ${MAX_LIMIT}."
    fi
    if [ "${order}" != "asc" ] && [ "${order}" != "desc" ]; then
        usage_error "--order takes asc or desc."
    fi

    filter="$(build_filter "${kind}" "${severity}" "${request_id}")"
    mapfile -t flags < <(bucket_flags "${kind}")
    error_file="$(mktemp)"
    # shellcheck disable=SC2064 # The path is fixed now: the local is gone by exit.
    trap "rm -f $(printf '%q' "${error_file}")" EXIT

    if ! entries="$(gcloud logging read --project "${PROJECT}" "${flags[@]}" \
        --freshness "${freshness}" --order "${order}" --limit "${limit}" \
        --format json "${filter}" 2>"${error_file}")"; then
        echo "✗ gcloud could not read the logs:" >&2
        print_scrubbed_error "${error_file}"
        exit 1
    fi

    if [ -z "${entries}" ]; then
        entries="[]"
    fi

    if ! jq "${ALLOW_LIST}" <<<"${entries}"; then
        echo "✗ The log entries could not be filtered, so none are shown." >&2
        exit 1
    fi
}

if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    main "$@"
fi

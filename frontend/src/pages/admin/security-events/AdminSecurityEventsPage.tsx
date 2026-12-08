/**
 * Admin Security Events Page
 *
 * The audit record of security events: every sign-in and failed
 * sign-in, every two-factor lockout, and every change to a password,
 * an email address or two-factor, newest first. It answers "who signed
 * in, who changed this account, and when?".
 *
 * Read only. Nothing here changes a row, and nothing anywhere does: the
 * record is only ever added to.
 *
 * Operator-only: the record spans every organisation. The route guard
 * hides the page; the API refuses the data.
 *
 * The filters are sent to the server and the server pages the result,
 * because two years of sign-ins is too many to load at once. So the
 * table is not sortable: sorting one page would look like sorting all.
 */

import { useEffect, useMemo, useState } from "react";
import { SimpleGrid, Stack } from "@mantine/core";
import { useDebouncedValue } from "@mantine/hooks";
import DateField from "@/components/form/DateField";
import SelectField from "@/components/form/SelectField";
import TextField from "@/components/form/TextField";
import PageHeader from "@/components/page-header";
import CellLines from "@/components/tables/CellLines";
import type { Column } from "@/components/tables/DataTable";
import DataTable from "@/components/tables/DataTable";
import TablePagination from "@/components/tables/TablePagination";
import { BodyText } from "@/components/typography";
import {
  SECURITY_ACTIONS,
  SECURITY_ACTION_LABELS,
  SECURITY_OUTCOMES,
  SECURITY_OUTCOME_LABELS,
  listSecurityEvents,
  outcomeText,
  personLines,
  whenText,
  type SecurityAction,
  type SecurityEvent,
  type SecurityEventPage,
  type SecurityEventQuery,
  type SecurityOutcome,
} from "@/lib/security-events/securityEvents";

/** The select fields' choice for no filter, since they are not clearable. */
const ALL = "all";

/** How long typing in the account search waits before it asks. */
const SEARCH_WAIT_MS = 300;

function isAction(value: string): value is SecurityAction {
  return SECURITY_ACTIONS.some((action) => action === value);
}

function isOutcome(value: string): value is SecurityOutcome {
  return SECURITY_OUTCOMES.some((outcome) => outcome === value);
}

const ACTION_OPTIONS = [
  { value: ALL, label: "All actions" },
  ...SECURITY_ACTIONS.map((action) => ({
    value: action,
    label: SECURITY_ACTION_LABELS[action],
  })),
];

const OUTCOME_OPTIONS = [
  { value: ALL, label: "All outcomes" },
  ...SECURITY_OUTCOMES.map((outcome) => ({
    value: outcome,
    label: SECURITY_OUTCOME_LABELS[outcome],
  })),
];

const COLUMNS: Column<SecurityEvent>[] = [
  { header: "When", render: (event) => whenText(event.created_at) },
  {
    header: "What",
    render: (event) => SECURITY_ACTION_LABELS[event.action],
  },
  { header: "Outcome", render: outcomeText },
  {
    header: "Account",
    render: (event) => (
      <CellLines lines={personLines(event.subject)} empty="No account" />
    ),
  },
  {
    header: "Done by",
    render: (event) => <CellLines lines={personLines(event.actor)} />,
  },
  { header: "Request id", render: (event) => event.request_id ?? "-" },
];

/** What came back for one set of filters: a page, or why there is none. */
interface Loaded {
  key: string;
  page: SecurityEventPage | null;
  error: string | null;
}

function events(count: number): string {
  return `${count} ${count === 1 ? "event" : "events"}`;
}

export default function AdminSecurityEventsPage() {
  const [action, setAction] = useState(ALL);
  const [outcome, setOutcome] = useState(ALL);
  const [account, setAccount] = useState("");
  const [searched] = useDebouncedValue(account, SEARCH_WAIT_MS);
  const [fromDate, setFromDate] = useState<string | null>(null);
  const [toDate, setToDate] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [loaded, setLoaded] = useState<Loaded | null>(null);

  // Compared as text, so a last date before the first is caught here
  // and never sent: the server would refuse it.
  const datesBackwards =
    fromDate !== null && toDate !== null && fromDate > toDate;

  const query = useMemo<SecurityEventQuery>(
    () => ({
      action: isAction(action) ? action : undefined,
      outcome: isOutcome(outcome) ? outcome : undefined,
      account: searched,
      fromDate: fromDate ?? undefined,
      toDate: toDate ?? undefined,
      page,
    }),
    [action, outcome, searched, fromDate, toDate, page],
  );
  const key = JSON.stringify(query);

  useEffect(() => {
    if (datesBackwards) return;

    // A slower answer to filters since changed must not replace the
    // answer to the filters on screen.
    let current = true;

    listSecurityEvents(query)
      .then((result) => {
        if (current) setLoaded({ key, page: result, error: null });
      })
      .catch(() => {
        if (current) {
          setLoaded({
            key,
            page: null,
            error: "The security events could not be loaded",
          });
        }
      });

    return () => {
      current = false;
    };
  }, [query, key, datesBackwards]);

  // What came back for the filters on screen, if it has yet.
  const shown = loaded?.key === key ? loaded : null;
  const loading = !datesBackwards && shown === null;
  const result = shown?.page ?? null;
  const pages = result ? Math.ceil(result.total / result.page_size) : 0;

  // Any new filter starts again from the first page.
  function filterBy<T>(set: (value: T) => void) {
    return (value: T) => {
      set(value);
      setPage(1);
    };
  }

  return (
    <Stack gap="lg">
      <PageHeader title="Security events" />

      <BodyText>
        Every sign-in and failed sign-in, every two-factor lockout, and every
        change to a password, an email address or two-factor. Each is kept for
        two years. Times are shown where you are; the dates you filter by are
        whole days in UTC.
      </BodyText>

      <SimpleGrid cols={{ base: 1, sm: 3 }} spacing="md">
        <SelectField
          label="Action"
          data={ACTION_OPTIONS}
          value={action}
          allowDeselect={false}
          onChange={filterBy((value: string | null) => setAction(value ?? ALL))}
        />
        <SelectField
          label="Outcome"
          data={OUTCOME_OPTIONS}
          value={outcome}
          allowDeselect={false}
          onChange={filterBy((value: string | null) =>
            setOutcome(value ?? ALL),
          )}
        />
        <TextField
          label="Account"
          description="Part of a name, username or email address"
          value={account}
          onChange={(event) => {
            setAccount(event.currentTarget.value);
            setPage(1);
          }}
        />
        <DateField
          label="From"
          value={fromDate}
          onChange={filterBy(setFromDate)}
          clearable
        />
        <DateField
          label="To"
          value={toDate}
          onChange={filterBy(setToDate)}
          error={
            datesBackwards ? "Must be on or after the first date" : undefined
          }
          clearable
        />
      </SimpleGrid>

      {result && <BodyText>{events(result.total)}</BodyText>}

      <DataTable
        data={result?.items ?? []}
        columns={COLUMNS}
        getRowKey={(event) => event.id}
        loading={loading}
        error={shown?.error ?? null}
        emptyMessage="No security events match"
      />

      {pages > 1 && (
        <TablePagination>
          <TablePagination.Nav total={pages} value={page} onChange={setPage} />
        </TablePagination>
      )}
    </Stack>
  );
}

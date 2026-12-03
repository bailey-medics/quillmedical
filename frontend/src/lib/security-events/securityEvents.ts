/**
 * The audit record of security events
 *
 * Who signed in, who failed to, whose two-factor step locked, and who
 * changed how an account is signed in to. An operator reads it; nobody
 * changes it. Operator-only on the server, because it spans every
 * organisation.
 */

import { api } from "@/lib/api";
import { formatInDateOrder } from "@lib/dateFormat";

/** What was done, or tried. Matches the server's `SecurityAction`. */
export type SecurityAction =
  | "sign_in"
  | "two_factor_lock"
  | "two_factor_enable"
  | "two_factor_disable"
  | "password_change"
  | "password_reset"
  | "email_change";

/** Whether it succeeded. Matches the server's `SecurityOutcome`. */
export type SecurityOutcome = "success" | "refused";

/** Why it was refused. Matches the server's `SecurityReason`. */
export type SecurityReason =
  | "unknown_username"
  | "wrong_password"
  | "account_closed"
  | "email_not_verified"
  | "two_factor_locked"
  | "wrong_code";

/**
 * Each action, as a noun, so that it reads the same whether it
 * succeeded or was refused: "Password change, refused".
 */
export const SECURITY_ACTION_LABELS: Record<SecurityAction, string> = {
  sign_in: "Sign-in",
  two_factor_lock: "Two-factor lockout",
  two_factor_enable: "Turning on two-factor",
  two_factor_disable: "Turning off two-factor",
  password_change: "Password change",
  password_reset: "Password reset",
  email_change: "Email address change",
};

/** Every action, in the order the filter lists them. */
export const SECURITY_ACTIONS: readonly SecurityAction[] = [
  "sign_in",
  "two_factor_lock",
  "two_factor_enable",
  "two_factor_disable",
  "password_change",
  "password_reset",
  "email_change",
];

/** Every outcome, in the order the filter lists them. */
export const SECURITY_OUTCOMES: readonly SecurityOutcome[] = [
  "success",
  "refused",
];

export const SECURITY_OUTCOME_LABELS: Record<SecurityOutcome, string> = {
  success: "Succeeded",
  refused: "Refused",
};

export const SECURITY_REASON_LABELS: Record<SecurityReason, string> = {
  unknown_username: "no such username",
  wrong_password: "wrong password",
  account_closed: "account closed",
  email_not_verified: "email address not confirmed",
  two_factor_locked: "two-factor locked",
  wrong_code: "wrong code",
};

/** One account an event names, as it is now */
export interface SecurityEventPerson {
  user_id: number;
  /** Their name, or "Deleted account" once the account is emptied */
  name: string;
  /** Null once the account is emptied */
  username: string | null;
  /** Null once the account is emptied */
  email: string | null;
}

/** One row of the audit record */
export interface SecurityEvent {
  id: number;
  action: SecurityAction;
  outcome: SecurityOutcome;
  reason: SecurityReason | null;
  /** Who did it, once they had proved who they are */
  actor: SecurityEventPerson | null;
  /** The account it was done to */
  subject: SecurityEventPerson | null;
  /** To find the request in the server logs */
  request_id: string | null;
  created_at: string;
}

/** One page of the record, newest first */
export interface SecurityEventPage {
  items: SecurityEvent[];
  /** How many match, across every page */
  total: number;
  page: number;
  page_size: number;
}

/** What to narrow the record to. Each is optional. */
export interface SecurityEventQuery {
  action?: SecurityAction;
  outcome?: SecurityOutcome;
  /** Part of a name, username or email address */
  account?: string;
  /** The first day, as YYYY-MM-DD */
  fromDate?: string;
  /** The last day, as YYYY-MM-DD */
  toDate?: string;
  page?: number;
}

/** What happened, in words: "Refused: wrong password". */
export function outcomeText(event: SecurityEvent): string {
  const outcome = SECURITY_OUTCOME_LABELS[event.outcome];

  return event.reason
    ? `${outcome}: ${SECURITY_REASON_LABELS[event.reason]}`
    : outcome;
}

/**
 * An account in lines, for one table cell: name, then email. An emptied
 * account has neither, so it is named by its id, which is all it keeps.
 */
export function personLines(person: SecurityEventPerson | null): string[] {
  if (person === null) return [];

  return person.email
    ? [person.name, person.email]
    : [`${person.name} (account ${person.user_id})`];
}

/** When, to the minute, where the reader is. */
export function whenText(createdAt: string): string {
  return formatInDateOrder(new Date(createdAt), {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** One page of the record. Filters left out are not sent. */
export function listSecurityEvents(
  query: SecurityEventQuery = {},
): Promise<SecurityEventPage> {
  const params = new URLSearchParams();
  const account = query.account?.trim();

  if (query.action) params.set("action", query.action);
  if (query.outcome) params.set("outcome", query.outcome);
  if (account) params.set("account", account);
  if (query.fromDate) params.set("from_date", query.fromDate);
  if (query.toDate) params.set("to_date", query.toDate);
  if (query.page && query.page > 1) params.set("page", String(query.page));

  const search = params.toString();

  return api.get<SecurityEventPage>(
    search ? `/security-events?${search}` : "/security-events",
  );
}

/**
 * securityEvents tests
 *
 * How a filter becomes a request, and how a row is put into words.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import * as apiLib from "@/lib/api";
import {
  listSecurityEvents,
  outcomeText,
  personLines,
  type SecurityEvent,
} from "./securityEvents";

function event(over: Partial<SecurityEvent>): SecurityEvent {
  return {
    id: 1,
    action: "sign_in",
    outcome: "success",
    reason: null,
    actor: null,
    subject: null,
    request_id: null,
    created_at: "2026-12-02T10:00:00Z",
    ...over,
  };
}

describe("listSecurityEvents", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  function mockGet() {
    return vi
      .spyOn(apiLib.api, "get")
      .mockResolvedValue({ items: [], total: 0, page: 1, page_size: 50 });
  }

  it("asks for the first page with no filters", async () => {
    const get = mockGet();

    await listSecurityEvents();

    expect(get).toHaveBeenCalledWith("/security-events");
  });

  it("sends each filter given, by the server's names", async () => {
    const get = mockGet();

    await listSecurityEvents({
      action: "password_change",
      outcome: "refused",
      account: " ann ",
      fromDate: "2026-03-10",
      toDate: "2026-03-11",
      page: 3,
    });

    expect(get).toHaveBeenCalledWith(
      "/security-events?action=password_change&outcome=refused&account=ann&from_date=2026-03-10&to_date=2026-03-11&page=3",
    );
  });

  it("leaves out a blank search", async () => {
    const get = mockGet();

    await listSecurityEvents({ account: "   " });

    expect(get).toHaveBeenCalledWith("/security-events");
  });
});

describe("outcomeText", () => {
  it("says a success plainly", () => {
    expect(outcomeText(event({}))).toBe("Succeeded");
  });

  it("says why a refusal was refused", () => {
    expect(
      outcomeText(event({ outcome: "refused", reason: "wrong_password" })),
    ).toBe("Refused: wrong password");
  });
});

describe("personLines", () => {
  it("gives nothing for nobody", () => {
    expect(personLines(null)).toEqual([]);
  });

  it("gives a name and an email address", () => {
    expect(
      personLines({
        user_id: 1,
        name: "Ann Example",
        username: "ann",
        email: "ann@example.com",
      }),
    ).toEqual(["Ann Example", "ann@example.com"]);
  });

  it("names an emptied account by its id", () => {
    expect(
      personLines({
        user_id: 12,
        name: "Deleted account",
        username: null,
        email: null,
      }),
    ).toEqual(["Deleted account (account 12)"]);
  });
});

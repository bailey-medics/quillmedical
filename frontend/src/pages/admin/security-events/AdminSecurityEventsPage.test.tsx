/**
 * AdminSecurityEventsPage tests
 *
 * The operator's view of the audit record: what a row shows, that each
 * filter is sent to the server and starts again from the first page,
 * and that the pages can be turned.
 */

import { describe, it, expect, vi, beforeEach } from "vitest";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithRouter } from "@/test/test-utils";
import * as apiLib from "@/lib/api";
import type {
  SecurityEvent,
  SecurityEventPage,
} from "@/lib/security-events/securityEvents";
import AdminSecurityEventsPage from "./AdminSecurityEventsPage";

const ann = {
  user_id: 7,
  name: "Ann Example",
  username: "ann",
  email: "ann@example.com",
};

function event(over: Partial<SecurityEvent>): SecurityEvent {
  return {
    id: 1,
    action: "sign_in",
    outcome: "success",
    reason: null,
    actor: ann,
    subject: ann,
    request_id: "req-1",
    created_at: "2026-12-02T10:00:00Z",
    ...over,
  };
}

function page(
  items: SecurityEvent[],
  over: Partial<SecurityEventPage> = {},
): SecurityEventPage {
  return { items, total: items.length, page: 1, page_size: 50, ...over };
}

function mockList(result: SecurityEventPage) {
  return vi.spyOn(apiLib.api, "get").mockResolvedValue(result);
}

describe("AdminSecurityEventsPage", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("asks for the newest page with no filters", async () => {
    const get = mockList(page([]));

    renderWithRouter(<AdminSecurityEventsPage />);

    await waitFor(() => expect(get).toHaveBeenCalledWith("/security-events"));
  });

  it("shows what happened, to whom, by whom and the request", async () => {
    mockList(page([event({})]));

    renderWithRouter(<AdminSecurityEventsPage />);

    expect((await screen.findAllByText("Sign-in")).length).toBeGreaterThan(0);
    expect(screen.getAllByText("Succeeded").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/ann@example\.com/).length).toBeGreaterThan(0);
    expect(screen.getAllByText("req-1").length).toBeGreaterThan(0);
    expect(screen.getByText("1 event")).toBeInTheDocument();
  });

  it("says why a refusal was refused, and names nobody where there was nobody", async () => {
    mockList(
      page([
        event({
          outcome: "refused",
          reason: "unknown_username",
          actor: null,
          subject: null,
        }),
      ]),
    );

    renderWithRouter(<AdminSecurityEventsPage />);

    expect(
      (await screen.findAllByText("Refused: no such username")).length,
    ).toBeGreaterThan(0);
    expect(screen.getAllByText("No account").length).toBeGreaterThan(0);
  });

  it("sends the outcome chosen, from the first page", async () => {
    const user = userEvent.setup();
    const get = mockList(page([]));

    renderWithRouter(<AdminSecurityEventsPage />);

    await user.click(await screen.findByRole("combobox", { name: "Outcome" }));
    await user.click(await screen.findByRole("option", { name: "Refused" }));

    await waitFor(() =>
      expect(get).toHaveBeenLastCalledWith("/security-events?outcome=refused"),
    );
  });

  it("sends the account typed, once typing stops", async () => {
    const user = userEvent.setup();
    const get = mockList(page([]));

    renderWithRouter(<AdminSecurityEventsPage />);

    await user.type(
      await screen.findByRole("textbox", { name: /Account/ }),
      "ann",
    );

    await waitFor(() =>
      expect(get).toHaveBeenLastCalledWith("/security-events?account=ann"),
    );
    expect(get).not.toHaveBeenCalledWith("/security-events?account=a");
  });

  it("turns to the next page", async () => {
    const user = userEvent.setup();
    const get = mockList(page([event({})], { total: 120 }));

    renderWithRouter(<AdminSecurityEventsPage />);

    await user.click(await screen.findByRole("button", { name: "Next page" }));

    await waitFor(() =>
      expect(get).toHaveBeenLastCalledWith("/security-events?page=2"),
    );
  });

  it("offers no pages when everything fits on one", async () => {
    mockList(page([event({})]));

    renderWithRouter(<AdminSecurityEventsPage />);

    await screen.findByText("1 event");
    expect(
      screen.queryByRole("button", { name: "Next page" }),
    ).not.toBeInTheDocument();
  });

  it("says when nothing matches", async () => {
    mockList(page([]));

    renderWithRouter(<AdminSecurityEventsPage />);

    expect(
      await screen.findByText("No security events match"),
    ).toBeInTheDocument();
  });

  it("says when the record could not be loaded", async () => {
    vi.spyOn(apiLib.api, "get").mockRejectedValue(new Error("HTTP 403"));

    renderWithRouter(<AdminSecurityEventsPage />);

    expect(
      await screen.findByText("The security events could not be loaded"),
    ).toBeInTheDocument();
  });
});

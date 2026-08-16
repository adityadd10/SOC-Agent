import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { App } from "@/app/App";

describe("App", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("redirects the index route to Alert Stream and renders nav + backend status", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ status: "ok", database: "connected" }), { status: 200 }),
      ),
    );

    render(<App />);

    // Default route redirect landed on the Alert Stream placeholder (heading,
    // not the nav link — both render the text "Alert Stream").
    expect(await screen.findByRole("heading", { name: "Alert Stream" })).toBeInTheDocument();

    // All 4 v1 nav links are present.
    expect(screen.getByRole("link", { name: "Alert Stream" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Incident Timeline" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "MITRE Heatmap" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Agent Reasoning" })).toBeInTheDocument();

    // The live backend-status check resolves to "connected" once the mocked fetch settles.
    await waitFor(() => {
      expect(screen.getByTestId("backend-status-badge")).toHaveTextContent("Backend connected");
    });
  });

  it("shows an unreachable status when the backend health check fails", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("network error")));

    render(<App />);

    await waitFor(() => {
      expect(screen.getByTestId("backend-status-badge")).toHaveTextContent("Backend unreachable");
    });
  });
});

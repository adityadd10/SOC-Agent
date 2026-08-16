import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MitreHeatmapPage } from "@/features/mitre-heatmap/MitreHeatmapPage";

function heatmapResponse(mappedBy: string, data: unknown[]) {
  return new Response(
    JSON.stringify({ data, meta: { mapped_by: mappedBy, total_incidents: 7 } }),
    { status: 200 },
  );
}

describe("MitreHeatmapPage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("groups techniques by tactic and shows zero-count techniques as cold cells", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(
      heatmapResponse("preliminary", [
        {
          technique_id: "T1110",
          name: "Brute Force",
          tactics: ["Credential Access"],
          incident_count: 8,
        },
        {
          technique_id: "T1071",
          name: "Application Layer Protocol",
          tactics: ["Command and Control"],
          incident_count: 0,
        },
      ]),
    );
    vi.stubGlobal("fetch", fetchMock);

    render(<MitreHeatmapPage />);

    expect(await screen.findByText("Credential Access")).toBeInTheDocument();
    expect(screen.getByText("Command and Control")).toBeInTheDocument();
    expect(screen.getAllByTestId("heatmap-cell")).toHaveLength(2);
    expect(screen.getByText("7 incidents in range")).toBeInTheDocument();
  });

  it("re-fetches with mapped_by=agent when the toggle is clicked", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(heatmapResponse("preliminary", []))
      .mockResolvedValueOnce(heatmapResponse("agent", []));
    vi.stubGlobal("fetch", fetchMock);

    render(<MitreHeatmapPage />);

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
    fireEvent.click(screen.getByRole("button", { name: "Agent-mapped" }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    const [url] = fetchMock.mock.calls[1];
    expect(url).toContain("mapped_by=agent");
  });
});

import { afterEach, describe, expect, it, vi } from "vitest";
import { getMitreHeatmap } from "@/shared/api/mitre";

describe("getMitreHeatmap", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("unwraps data and pulls mappedBy/totalIncidents out of meta", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          data: [
            { technique_id: "T1110", name: "Brute Force", tactics: ["Credential Access"], incident_count: 5 },
          ],
          meta: { mapped_by: "agent", total_incidents: 12, date_from: null, date_to: null },
        }),
        { status: 200 },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const result = await getMitreHeatmap({ mapped_by: "agent" });

    expect(result.mappedBy).toBe("agent");
    expect(result.totalIncidents).toBe(12);
    expect(result.techniques).toHaveLength(1);
    const [url] = fetchMock.mock.calls[0];
    expect(url).toContain("mapped_by=agent");
  });

  it("sends date_from/date_to as query params when provided", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ data: [], meta: { mapped_by: "preliminary", total_incidents: 0 } }), {
        status: 200,
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await getMitreHeatmap({ date_from: "2026-01-01", date_to: "2026-02-01" });

    const [url] = fetchMock.mock.calls[0];
    expect(url).toContain("date_from=2026-01-01");
    expect(url).toContain("date_to=2026-02-01");
  });

  it("throws the real error message from the {error} envelope on failure", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ error: { code: 400, message: "bad mapped_by", details: null } }), {
        status: 400,
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(getMitreHeatmap()).rejects.toThrow("bad mapped_by");
  });
});

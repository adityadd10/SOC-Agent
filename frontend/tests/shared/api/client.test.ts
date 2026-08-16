import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiFetch, apiFetchV1, wsUrl } from "@/shared/api/client";

describe("apiFetch", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("attaches the X-API-Key header and hits the configured base URL", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ status: "ok" }), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await apiFetch("/health");

    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("http://localhost:8000/health");
    expect((init.headers as Record<string, string>)["X-API-Key"]).toBeTruthy();
  });

  it("throws a typed ApiError on a non-2xx response", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(new Response("unauthorized", { status: 401 })),
    );

    await expect(apiFetch("/api/v1/incidents")).rejects.toBeInstanceOf(ApiError);
  });

  it("returns parsed JSON on success", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ status: "ok", database: "connected" }), { status: 200 }),
      ),
    );

    const result = await apiFetch<{ status: string; database: string }>("/health");
    expect(result).toEqual({ status: "ok", database: "connected" });
  });
});

describe("apiFetchV1", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("unwraps the {data, meta} envelope on success", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ data: { id: "x" }, meta: { total: 1 } }), { status: 200 }),
      ),
    );

    const { data, meta } = await apiFetchV1<{ id: string }>("/api/v1/incidents/x");

    expect(data).toEqual({ id: "x" });
    expect(meta).toEqual({ total: 1 });
  });

  it("throws ApiError using the {error}.message on failure, not a generic message", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(
          JSON.stringify({ error: { code: 404, message: "Incident not found", details: null } }),
          { status: 404 },
        ),
      ),
    );

    await expect(apiFetchV1("/api/v1/incidents/missing")).rejects.toThrow("Incident not found");
  });
});

describe("wsUrl", () => {
  it("derives a ws:// URL from the http API base and appends the api key", () => {
    const url = wsUrl("/ws/alerts");
    expect(url.startsWith("ws://")).toBe(true);
    expect(url).toContain("/ws/alerts?api_key=");
  });

  it("uses & to append api_key when the path already has a query string", () => {
    const url = wsUrl("/ws/alerts?foo=bar");
    expect(url).toContain("foo=bar&api_key=");
  });
});

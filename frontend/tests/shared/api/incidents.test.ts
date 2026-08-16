import { afterEach, describe, expect, it, vi } from "vitest";
import { approveIncident, getAgentTrace, getIncidentDetail, listIncidents } from "@/shared/api/incidents";

describe("listIncidents", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("unwraps the {data, meta} envelope and returns total from meta", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          data: [{ id: "1", title: "x", status: "pending_review" }],
          meta: { total: 42, page: 1, page_size: 20 },
        }),
        { status: 200 },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const result = await listIncidents();

    expect(result.total).toBe(42);
    expect(result.incidents).toHaveLength(1);
  });

  it("sends filters and pagination as query params", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ data: [], meta: { total: 0 } }), { status: 200 }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await listIncidents({ status: "escalated" }, 2, 10);

    const [url] = fetchMock.mock.calls[0];
    expect(url).toContain("status=escalated");
    expect(url).toContain("page=2");
    expect(url).toContain("page_size=10");
  });

  it("throws the real error message from the {error} envelope on failure", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ error: { code: 401, message: "bad key", details: null } }), {
        status: 401,
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(listIncidents()).rejects.toThrow("bad key");
  });
});

describe("getIncidentDetail", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("unwraps the {data} envelope and returns the full detail, human_approvals included", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          data: {
            id: "i1",
            title: "IAM — logon_failed",
            status: "resolved",
            primary_asset_id: "prod-db-01",
            primary_actor_id: null,
            ucso_snapshot: {},
            preliminary_mitre_candidates: ["T1110"],
            created_at: "2026-01-01T00:00:00Z",
            updated_at: "2026-01-01T00:05:00Z",
            resolved_at: "2026-01-01T00:10:00Z",
            risk_assessment: {
              rule_component_score: 70,
              llm_component_score: 80,
              final_score: 74,
              contributing_factors: [],
            },
            decision: {
              recommended_action: "escalate",
              confidence: 0.8,
              reasoning: "test",
              source: "agent",
              is_override: false,
            },
            report: { summary: "s", narrative: "n" },
            human_approvals: [
              {
                id: "a1",
                analyst_id: "analyst-1",
                action: "override",
                original_recommendation: "escalate",
                final_action: "suppress",
                reason: "false positive",
                decided_at: "2026-01-01T00:10:00Z",
              },
            ],
            validation: {
              policy_check_passed: true,
              confidence_check_passed: true,
              permission_check_passed: true,
              hallucination_check_passed: true,
              details: {},
            },
            agent_run_step_count: 9,
          },
          meta: {},
        }),
        { status: 200 },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const detail = await getIncidentDetail("i1");

    expect(detail.human_approvals).toHaveLength(1);
    expect(detail.human_approvals[0].final_action).toBe("suppress");
    expect(detail.report?.narrative).toBe("n");
    const [url] = fetchMock.mock.calls[0];
    expect(url).toContain("/api/v1/incidents/i1");
  });
});

describe("getAgentTrace", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("unwraps the {data} envelope and returns runs + steps", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          data: {
            runs: [
              {
                id: "run-1",
                status: "completed",
                model_used: "gemma-4-26b-a4b-it",
                total_tokens: 500,
                total_cost_usd: 0.01,
                started_at: "2026-01-01T00:00:00Z",
                completed_at: "2026-01-01T00:01:00Z",
              },
            ],
            steps: [
              {
                id: "step-1",
                agent_run_id: "run-1",
                node_name: "parser",
                input_snapshot: {},
                output_snapshot: {},
                confidence: 0.7,
                evidence: [],
                retrieved_documents: {},
                tokens: 10,
                cost_usd: 0.001,
                started_at: "2026-01-01T00:00:00Z",
                completed_at: "2026-01-01T00:00:01Z",
              },
            ],
          },
          meta: {},
        }),
        { status: 200 },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const trace = await getAgentTrace("i1");

    expect(trace.runs).toHaveLength(1);
    expect(trace.steps[0].node_name).toBe("parser");
    const [url] = fetchMock.mock.calls[0];
    expect(url).toContain("/api/v1/incidents/i1/agent-trace");
  });
});

describe("approveIncident", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("posts the approval body and returns the unwrapped result", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          data: {
            id: "a1",
            incident_id: "i1",
            action: "approve",
            original_recommendation: "escalate",
            final_action: "escalate",
            decided_at: "2026-01-01T00:00:00Z",
          },
          meta: {},
        }),
        { status: 200 },
      ),
    );
    vi.stubGlobal("fetch", fetchMock);

    const result = await approveIncident("i1", "approve", "analyst-1");

    expect(result.final_action).toBe("escalate");
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toContain("/api/v1/incidents/i1/approve");
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toMatchObject({
      action: "approve",
      analyst_id: "analyst-1",
    });
  });
});

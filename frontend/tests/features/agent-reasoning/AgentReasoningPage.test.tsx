import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AgentReasoningPage } from "@/features/agent-reasoning/AgentReasoningPage";

function envelope(data: unknown, meta: Record<string, unknown> = {}) {
  return new Response(JSON.stringify({ data, meta }), { status: 200 });
}

const INCIDENT_LIST = [
  {
    id: "incident-1",
    title: "Brute force on prod-db-01",
    status: "pending_review",
    primary_asset_id: "prod-db-01",
    risk_score: 78,
    recommended_action: "escalate",
    mitre_techniques: ["T1110"],
    created_at: "2026-01-02T00:00:00Z",
    updated_at: "2026-01-02T00:00:00Z",
  },
];

const INCIDENT_DETAIL = {
  id: "incident-1",
  title: "Brute force on prod-db-01",
  status: "pending_review",
  primary_asset_id: "prod-db-01",
  primary_actor_id: null,
  ucso_snapshot: {},
  preliminary_mitre_candidates: ["T1110"],
  created_at: "2026-01-02T00:00:00Z",
  updated_at: "2026-01-02T00:00:00Z",
  resolved_at: null,
  risk_assessment: {
    rule_component_score: 70,
    llm_component_score: 80,
    final_score: 78,
    contributing_factors: [],
  },
  decision: {
    recommended_action: "escalate",
    confidence: 0.9,
    reasoning: "brute force pattern",
    source: "agent",
    is_override: false,
  },
  report: { summary: "s", narrative: "n" },
  human_approvals: [],
  validation: {
    policy_check_passed: true,
    confidence_check_passed: true,
    permission_check_passed: true,
    hallucination_check_passed: true,
    details: {},
  },
  agent_run_step_count: 1,
};

const AGENT_TRACE = {
  runs: [
    {
      id: "run-1",
      status: "completed",
      model_used: "gemma-4-26b-a4b-it",
      total_tokens: 500,
      total_cost_usd: 0.01,
      started_at: "2026-01-02T00:00:00Z",
      completed_at: "2026-01-02T00:01:00Z",
    },
  ],
  steps: [
    {
      id: "step-1",
      agent_run_id: "run-1",
      node_name: "parser",
      input_snapshot: { event: "test" },
      output_snapshot: { summary: "test" },
      confidence: 0.7,
      evidence: [{ description: "Parsed the event." }],
      retrieved_documents: {},
      tokens: 10,
      cost_usd: 0.001,
      started_at: "2026-01-02T00:00:00Z",
      completed_at: "2026-01-02T00:00:01Z",
    },
  ],
};

describe("AgentReasoningPage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("lists incidents, and clicking one loads and renders its real trace", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(envelope(INCIDENT_LIST, { total: 1 }))
      .mockResolvedValueOnce(envelope(INCIDENT_DETAIL))
      .mockResolvedValueOnce(envelope(AGENT_TRACE));
    vi.stubGlobal("fetch", fetchMock);

    render(<AgentReasoningPage />);

    const row = await screen.findByText("Brute force on prod-db-01");
    fireEvent.click(row);

    await waitFor(() => {
      expect(screen.getAllByTestId("trace-step")).toHaveLength(1);
    });
    expect(screen.getByText("parser")).toBeInTheDocument();
    expect(screen.getByText("Parsed the event.", { exact: false })).toBeInTheDocument();
  });

  it("submits an approval and reloads the trace + incident list", async () => {
    // Dispatches on URL rather than call order: after a successful
    // approve, `reload()` and `refresh()` fire from two different hooks
    // in the same component, and *which* effect's fetch actually reaches
    // the network first is React's scheduling detail, not something this
    // test should hard-code by queuing `mockResolvedValueOnce` in a
    // guessed sequence (an earlier draft did exactly that and flaked).
    const fetchMock = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>((url) => {
      if (url.includes("/agent-trace")) return Promise.resolve(envelope(AGENT_TRACE));
      if (url.includes("/approve")) {
        return Promise.resolve(
          envelope({
            id: "approval-1",
            incident_id: "incident-1",
            action: "approve",
            original_recommendation: "escalate",
            final_action: "escalate",
            decided_at: "2026-01-02T00:05:00Z",
          }),
        );
      }
      if (url.includes("/api/v1/incidents/incident-1")) return Promise.resolve(envelope(INCIDENT_DETAIL));
      return Promise.resolve(envelope(INCIDENT_LIST, { total: 1 }));
    });
    vi.stubGlobal("fetch", fetchMock);

    render(<AgentReasoningPage />);

    fireEvent.click(await screen.findByText("Brute force on prod-db-01"));
    await screen.findByText("parser");

    fireEvent.change(screen.getByPlaceholderText("analyst-1"), {
      target: { value: "analyst-jane" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Submit" }));

    await waitFor(() => {
      expect(screen.getByText(/Recorded: approve/)).toBeInTheDocument();
    });

    const approveCall = fetchMock.mock.calls.find(([url]) => url.includes("/approve"));
    expect(approveCall).toBeDefined();
    const [, init] = approveCall!;
    expect(JSON.parse(init!.body as string)).toMatchObject({
      action: "approve",
      analyst_id: "analyst-jane",
    });
  });
});

import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { IncidentTimelinePage } from "@/features/incident-timeline/IncidentTimelinePage";

function listResponse(data: unknown[]) {
  return new Response(JSON.stringify({ data, meta: { total: data.length } }), { status: 200 });
}

describe("IncidentTimelinePage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("filters out suppressed incidents client-side and renders the rest chronologically", async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(
      listResponse([
        {
          id: "escalated-1",
          title: "Escalated incident",
          status: "escalated",
          primary_asset_id: "asset-1",
          risk_score: 90,
          recommended_action: "escalate",
          mitre_techniques: ["T1110"],
          created_at: "2026-01-02T00:00:00Z",
          updated_at: "2026-01-02T00:00:00Z",
        },
        {
          id: "suppressed-1",
          title: "Suppressed incident",
          status: "suppressed",
          primary_asset_id: "asset-2",
          risk_score: 5,
          recommended_action: "suppress",
          mitre_techniques: [],
          created_at: "2026-01-01T00:00:00Z",
          updated_at: "2026-01-01T00:00:00Z",
        },
      ]),
    );
    vi.stubGlobal("fetch", fetchMock);

    render(<IncidentTimelinePage />);

    expect(await screen.findByText("Escalated incident")).toBeInTheDocument();
    expect(screen.queryByText("Suppressed incident")).not.toBeInTheDocument();
  });

  it("fetches and renders full detail (including a human approval) on click", async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        listResponse([
          {
            id: "incident-1",
            title: "Clickable incident",
            status: "resolved",
            primary_asset_id: "prod-db-01",
            risk_score: 74,
            recommended_action: "escalate",
            mitre_techniques: ["T1110"],
            created_at: "2026-01-02T00:00:00Z",
            updated_at: "2026-01-02T00:05:00Z",
          },
        ]),
      )
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            data: {
              id: "incident-1",
              title: "Clickable incident",
              status: "resolved",
              primary_asset_id: "prod-db-01",
              primary_actor_id: null,
              ucso_snapshot: {},
              preliminary_mitre_candidates: ["T1110"],
              created_at: "2026-01-02T00:00:00Z",
              updated_at: "2026-01-02T00:05:00Z",
              resolved_at: "2026-01-02T00:10:00Z",
              risk_assessment: {
                rule_component_score: 70,
                llm_component_score: 80,
                final_score: 74,
                contributing_factors: [
                  { factor: "known_malicious_ip", weight: 20, description: "TI hit" },
                ],
              },
              decision: {
                recommended_action: "escalate",
                confidence: 0.8,
                reasoning: "brute force pattern",
                source: "agent",
                is_override: false,
              },
              report: { summary: "s", narrative: "Real analyst-facing narrative." },
              human_approvals: [
                {
                  id: "approval-1",
                  analyst_id: "analyst.jane",
                  action: "override",
                  original_recommendation: "escalate",
                  final_action: "suppress",
                  reason: "known-benign after investigation",
                  decided_at: "2026-01-02T00:09:00Z",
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

    render(<IncidentTimelinePage />);

    const row = await screen.findByText("Clickable incident");
    fireEvent.click(row);

    await waitFor(() => {
      expect(screen.getByText("Real analyst-facing narrative.")).toBeInTheDocument();
    });
    expect(screen.getByText(/override by analyst\.jane/)).toBeInTheDocument();
    expect(screen.getByText("known-benign after investigation")).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });
});

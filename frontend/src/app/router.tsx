import { createBrowserRouter, Navigate } from "react-router-dom";
import { Layout } from "@/app/Layout";
import { AlertStreamPage } from "@/features/alert-stream/AlertStreamPage";
import { IncidentTimelinePage } from "@/features/incident-timeline/IncidentTimelinePage";
import { MitreHeatmapPage } from "@/features/mitre-heatmap/MitreHeatmapPage";
import { AgentReasoningPage } from "@/features/agent-reasoning/AgentReasoningPage";

// Only the 4 v1 dashboard views (docs/architecture/01-system-architecture.md §6)
// get routes. Reserved v2 features (knowledge-search, analytics, threat-intel)
// stay unrouted until their owning module builds them — an unrouted folder is
// the correct "not built yet" state, not a route rendering an empty page.
export const router = createBrowserRouter([
  {
    path: "/",
    element: <Layout />,
    children: [
      { index: true, element: <Navigate to="/alerts" replace /> },
      { path: "alerts", element: <AlertStreamPage /> },
      { path: "incidents", element: <IncidentTimelinePage /> },
      { path: "mitre-heatmap", element: <MitreHeatmapPage /> },
      { path: "agent-reasoning", element: <AgentReasoningPage /> },
    ],
  },
]);

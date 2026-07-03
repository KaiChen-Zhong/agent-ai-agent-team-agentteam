import type {
  AgentDetail,
  AgentInfo,
  CreateGamePayload,
  GameCreationResponse,
  GameState,
  GameTemplate,
  HealthStatus,
  ProviderInfo,
  ProviderPayload,
  ProviderTestResult,
  QuickStartResponse,
} from "../types/game";
import type {
  ExperimentDecisionResponse,
  ExperimentDecisionHistoryResponse,
  MainlineOperatorStatus,
  ProjectStatusResponse,
  ReviewAnnotation,
  ReviewAnnotationPayload,
  ReviewAnnotationsResponse,
  ReviewDashboardData,
  ReviewSourcesResponse,
} from "../types/review";

const BASE = "/api";

async function request<T>(path: string, opts?: RequestInit): Promise<T> {
  const headers = new Headers(opts?.headers);
  if (opts?.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${BASE}${path}`, { ...opts, headers });
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(err.detail || res.statusText);
  }
  return res.json();
}

export const api = {
  health: () => request<HealthStatus>("/health"),

  // Game
  createGame: (data: CreateGamePayload) =>
    request<GameCreationResponse>("/games", { method: "POST", body: JSON.stringify(data) }),
  getGame: (id: string) => request<GameState>(`/games/${id}`),
  getGameFull: (id: string) => request<GameState>(`/games/${id}/full`),
  startGame: (id: string) => request<{ status: string }>(`/games/${id}/start`, { method: "POST" }),
  listGames: () => request<Array<{ game_id: string; winner: string | null; finished_at: string | null; created_at: string | null; player_count: number; round_number: number }>>("/games"),
  getGameLog: (id: string) => request<GameState>(`/games/${id}/log`),
  listTemplates: () => request<GameTemplate[]>("/games/templates/list"),
  quickStart: (templateId: string) =>
    request<QuickStartResponse>(
      `/games/templates/quick-start?template_id=${encodeURIComponent(templateId)}`,
      { method: "POST" }
    ),

  // Settings
  listProviders: () => request<{ providers: ProviderInfo[]; default_provider: string }>("/settings/providers"),
  setDefaultProvider: (name: string) =>
    request<{ ok: boolean; default_provider: string }>("/settings/default-provider", { method: "POST", body: JSON.stringify({ default_provider: name }) }),
  saveProvider: (data: ProviderPayload) =>
    request<{ ok: boolean }>("/settings/providers", { method: "POST", body: JSON.stringify(data) }),
  deleteProvider: (name: string) => request<{ ok: boolean }>(`/settings/providers/${name}`, { method: "DELETE" }),
  testProvider: (name: string, model?: string) =>
    request<ProviderTestResult>(`/settings/providers/${encodeURIComponent(name)}/test`, {
      method: "POST",
      body: JSON.stringify({ model: model || "" }),
    }),
  importCcSwitch: () => request<{ ok: boolean; imported: number }>("/settings/import-ccswitch", { method: "POST" }),

  // Agents
  listAgents: () => request<AgentInfo[]>("/agents"),
  getAgent: (name: string) => request<AgentDetail>(`/agents/${name}`),
  resetAgent: (name: string) => request<{ ok: boolean }>(`/agents/${name}`, { method: "DELETE" }),

  // Review artifacts
  listReviewSources: () => request<ReviewSourcesResponse>("/review/sources"),
  getExperimentDecision: () => request<ExperimentDecisionResponse>("/review/decision"),
  getExperimentDecisionHistory: () => request<ExperimentDecisionHistoryResponse>("/review/decision-history"),
  getOperatorStatus: () => request<MainlineOperatorStatus>("/review/operator-status"),
  getProjectStatus: () => request<ProjectStatusResponse>("/review/project-status"),
  refreshProjectStatus: () => request<ProjectStatusResponse>("/review/project-status/refresh", { method: "POST" }),
  generateHandoffBundle: () => request<ProjectStatusResponse>("/review/handoff/generate", { method: "POST" }),
  verifyHandoffBundle: () => request<ProjectStatusResponse>("/review/handoff/verify", { method: "POST" }),
  writeLocalConfigs: (force = false, useLocalPricing = true) =>
    request<ProjectStatusResponse>("/review/local-configs/write", { method: "POST", body: JSON.stringify({ force, use_local_pricing: useLocalPricing }) }),
  initPricing: (force = false) =>
    request<ProjectStatusResponse>("/review/pricing/init", { method: "POST", body: JSON.stringify({ force }) }),
  installBaselineStrategy: () => request<ProjectStatusResponse>("/review/strategy/install-baseline", { method: "POST" }),
  runBaselinePreflight: () => request<ProjectStatusResponse>("/review/baseline-preflight", { method: "POST" }),
  checkCanaryResultGate: () => request<ProjectStatusResponse>("/review/result-gates/canary/check", { method: "POST" }),
  checkBaselineResultGate: () => request<ProjectStatusResponse>("/review/result-gates/baseline/check", { method: "POST" }),
  getReviewDashboard: (sourceId: string) => request<ReviewDashboardData>(`/review/${encodeURIComponent(sourceId)}`),
  listReviewAnnotations: (sourceId?: string) =>
    request<ReviewAnnotationsResponse>(`/review/annotations${sourceId ? `?source_id=${encodeURIComponent(sourceId)}` : ""}`),
  saveReviewAnnotation: (sourceId: string, gameId: string, data: ReviewAnnotationPayload) =>
    request<ReviewAnnotation>(`/review/annotations/${encodeURIComponent(sourceId)}/${encodeURIComponent(gameId)}`, {
      method: "PUT",
      body: JSON.stringify(data),
    }),
  deleteReviewAnnotation: (sourceId: string, gameId: string) =>
    request<{ ok: boolean }>(`/review/annotations/${encodeURIComponent(sourceId)}/${encodeURIComponent(gameId)}`, {
      method: "DELETE",
    }),
};

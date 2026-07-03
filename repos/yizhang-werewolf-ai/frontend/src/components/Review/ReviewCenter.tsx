import { useEffect, useMemo, useState } from "react";
import type { CSSProperties } from "react";

import { api } from "../../api/client";
import type { ProviderTestResult } from "../../types/game";
import type {
  ExperimentDecisionHistoryResponse,
  ExperimentDecisionResponse,
  ExperimentDecisionSide,
  MainlineOperatorStatus,
  ProjectStatusLocalConfig,
  ProjectStatusResponse,
  ReviewAnnotation,
  ReviewAnnotationPayload,
  ReviewDashboardData,
  ReviewEvent,
  ReviewGame,
  ReviewKeyMoment,
  ReviewSeverity,
  ReviewSource,
  ReviewStatus,
} from "../../types/review";

interface FilterState {
  family: string;
  experiment: string;
  prompt: string;
  strategy: string;
  memory: string;
  winner: string;
  flag: string;
  reviewStatus: string;
  reviewSeverity: string;
  search: string;
  flaggedOnly: boolean;
}

interface ProviderSetupState {
  name: string;
  baseUrl: string;
  model: string;
  apiKey: string;
}

const EMPTY_FILTERS: FilterState = {
  family: "",
  experiment: "",
  prompt: "",
  strategy: "",
  memory: "",
  winner: "",
  flag: "",
  reviewStatus: "",
  reviewSeverity: "",
  search: "",
  flaggedOnly: false,
};

const DEFAULT_PROVIDER_SETUP: ProviderSetupState = {
  name: "OpenAI Compatible",
  baseUrl: "https://api.openai.com/v1",
  model: "gpt-4.1-mini",
  apiKey: "",
};

const WINNER_LABELS: Record<string, string> = {
  village: "好人阵营",
  werewolf: "狼人阵营",
  draw: "平局",
  unknown: "未知",
};

const REVIEW_STATUS_LABELS: Record<ReviewStatus | "none", string> = {
  none: "未批注",
  unreviewed: "待复盘",
  reviewed: "已复盘",
  needs_fix: "需修正",
  accepted: "可采用",
};

const REVIEW_SEVERITY_LABELS: Record<ReviewSeverity, string> = {
  none: "无风险",
  low: "低",
  medium: "中",
  high: "高",
};

const REVIEW_STATUS_VALUES: ReviewStatus[] = ["unreviewed", "reviewed", "needs_fix", "accepted"];
const REVIEW_SEVERITY_VALUES: ReviewSeverity[] = ["none", "low", "medium", "high"];

export default function ReviewCenter() {
  const [sources, setSources] = useState<ReviewSource[]>([]);
  const [sourceId, setSourceId] = useState("");
  const [data, setData] = useState<ReviewDashboardData | null>(null);
  const [decision, setDecision] = useState<ExperimentDecisionResponse | null>(null);
  const [decisionHistory, setDecisionHistory] = useState<ExperimentDecisionHistoryResponse | null>(null);
  const [operatorStatus, setOperatorStatus] = useState<MainlineOperatorStatus | null>(null);
  const [projectStatus, setProjectStatus] = useState<ProjectStatusResponse | null>(null);
  const [annotations, setAnnotations] = useState<Record<string, ReviewAnnotation>>({});
  const [filters, setFilters] = useState<FilterState>(EMPTY_FILTERS);
  const [providerSetup, setProviderSetup] = useState<ProviderSetupState>(DEFAULT_PROVIDER_SETUP);
  const [selectedGameId, setSelectedGameId] = useState("");
  const [loadingSources, setLoadingSources] = useState(true);
  const [loadingData, setLoadingData] = useState(false);
  const [refreshingProjectStatus, setRefreshingProjectStatus] = useState(false);
  const [writingLocalConfigs, setWritingLocalConfigs] = useState(false);
  const [initializingPricing, setInitializingPricing] = useState(false);
  const [installingStrategy, setInstallingStrategy] = useState(false);
  const [savingProviderSetup, setSavingProviderSetup] = useState(false);
  const [runningSetupChecks, setRunningSetupChecks] = useState(false);
  const [generatingHandoffBundle, setGeneratingHandoffBundle] = useState(false);
  const [verifyingHandoffBundle, setVerifyingHandoffBundle] = useState(false);
  const [runningBaselinePreflight, setRunningBaselinePreflight] = useState(false);
  const [testingProvider, setTestingProvider] = useState(false);
  const [checkingResultGate, setCheckingResultGate] = useState("");
  const [localConfigWriteMessage, setLocalConfigWriteMessage] = useState("");
  const [pricingInitMessage, setPricingInitMessage] = useState("");
  const [strategyInstallMessage, setStrategyInstallMessage] = useState("");
  const [providerSetupMessage, setProviderSetupMessage] = useState("");
  const [setupChecksMessage, setSetupChecksMessage] = useState("");
  const [handoffBundleMessage, setHandoffBundleMessage] = useState("");
  const [handoffVerifyMessage, setHandoffVerifyMessage] = useState("");
  const [baselinePreflightMessage, setBaselinePreflightMessage] = useState("");
  const [providerTestMessage, setProviderTestMessage] = useState("");
  const [resultGateCheckMessage, setResultGateCheckMessage] = useState("");
  const [savingAnnotationId, setSavingAnnotationId] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;

    async function loadSources() {
      setLoadingSources(true);
      setError("");
      try {
        const result = await api.listReviewSources();
        if (!active) {
          return;
        }
        setSources(result.sources);
        const firstAvailable = result.sources.find((source) => source.available);
        setSourceId(firstAvailable?.source_id || result.default_source || result.sources[0]?.source_id || "");
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "加载复盘数据源失败");
        }
      } finally {
        if (active) {
          setLoadingSources(false);
        }
      }
    }

    void loadSources();
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    if (!sourceId) {
      return;
    }

    const source = sources.find((item) => item.source_id === sourceId);
    if (source && !source.available) {
      setData(null);
      setDecision(null);
      setDecisionHistory(null);
      setOperatorStatus(null);
      setProjectStatus(null);
      setAnnotations({});
      setSelectedGameId("");
      setError(`数据源尚未生成：${source.path}`);
      return;
    }

    let active = true;

    async function loadDashboard() {
      setLoadingData(true);
      setError("");
      setFilters(EMPTY_FILTERS);
      try {
        const [result, annotationResult, decisionResult, decisionHistoryResult, operatorStatusResult, projectStatusResult] = await Promise.all([
          api.getReviewDashboard(sourceId),
          api.listReviewAnnotations(sourceId),
          api.getExperimentDecision(),
          api.getExperimentDecisionHistory(),
          api.getOperatorStatus(),
          api.getProjectStatus(),
        ]);
        if (!active) {
          return;
        }
        setData(result);
        setDecision(decisionResult);
        setDecisionHistory(decisionHistoryResult);
        setOperatorStatus(operatorStatusResult);
        setProjectStatus(projectStatusResult);
        setAnnotations(annotationMap(annotationResult.annotations));
        setSelectedGameId(result.games[0]?.game_id || "");
      } catch (err) {
        if (active) {
          setData(null);
          setDecision(null);
          setDecisionHistory(null);
          setOperatorStatus(null);
          setProjectStatus(null);
          setAnnotations({});
          setSelectedGameId("");
          setError(err instanceof Error ? err.message : "加载复盘看板失败");
        }
      } finally {
        if (active) {
          setLoadingData(false);
        }
      }
    }

    void loadDashboard();
    return () => {
      active = false;
    };
  }, [sourceId, sources]);

  const filteredGames = useMemo(() => {
    if (!data) {
      return [];
    }

    const search = filters.search.trim().toLowerCase();
    return data.games.filter((game) => {
      const annotation = annotations[annotationKey(sourceId, game.game_id)];
      const reviewStatus = annotation?.status || "none";
      const reviewSeverity = annotation?.severity || "none";

      if (filters.family && game.game_family !== filters.family) return false;
      if (filters.experiment && game.experiment_id !== filters.experiment) return false;
      if (filters.prompt && game.prompt_version !== filters.prompt) return false;
      if (filters.strategy && game.strategy_version !== filters.strategy) return false;
      if (filters.memory && game.memory_mode !== filters.memory) return false;
      if (filters.winner && game.winner !== filters.winner) return false;
      if (filters.flag && !game.flags.includes(filters.flag)) return false;
      if (filters.reviewStatus && reviewStatus !== filters.reviewStatus) return false;
      if (filters.reviewSeverity && reviewSeverity !== filters.reviewSeverity) return false;
      if (filters.flaggedOnly && game.flags.length === 0) return false;
      if (!search) return true;

      const haystack = [
        game.game_id,
        game.source,
        game.game_family,
        game.experiment_id,
        game.prompt_version,
        game.strategy_version,
        game.memory_mode,
        game.winner,
        game.flags.join(" "),
        game.players.map((player) => `${player.name} ${player.role} ${player.faction}`).join(" "),
        game.events.map((event) => `${event.actor} ${event.type} ${event.text} ${event.private_thought}`).join(" "),
        annotation ? `${annotation.status} ${annotation.severity} ${annotation.reviewer} ${annotation.tags.join(" ")} ${annotation.note}` : "",
      ]
        .join(" ")
        .toLowerCase();
      return haystack.includes(search);
    });
  }, [annotations, data, filters, sourceId]);

  const selectedGame = useMemo(() => {
    return filteredGames.find((game) => game.game_id === selectedGameId) || filteredGames[0] || null;
  }, [filteredGames, selectedGameId]);

  useEffect(() => {
    if (selectedGame && selectedGame.game_id !== selectedGameId) {
      setSelectedGameId(selectedGame.game_id);
    }
    if (!selectedGame && selectedGameId) {
      setSelectedGameId("");
    }
  }, [selectedGame, selectedGameId]);

  const activeSource = sources.find((source) => source.source_id === sourceId);
  const busy = loadingSources || loadingData;
  const annotatedCount = useMemo(
    () => Object.values(annotations).filter((annotation) => annotation.source_id === sourceId).length,
    [annotations, sourceId]
  );

  async function saveAnnotation(game: ReviewGame, payload: ReviewAnnotationPayload) {
    if (!sourceId) {
      return;
    }
    setSavingAnnotationId(game.game_id);
    setError("");
    try {
      const saved = await api.saveReviewAnnotation(sourceId, game.game_id, payload);
      setAnnotations((current) => ({ ...current, [annotationKey(saved.source_id, saved.game_id)]: saved }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存批注失败");
    } finally {
      setSavingAnnotationId("");
    }
  }

  async function deleteAnnotation(game: ReviewGame) {
    if (!sourceId) {
      return;
    }
    setSavingAnnotationId(game.game_id);
    setError("");
    try {
      await api.deleteReviewAnnotation(sourceId, game.game_id);
      setAnnotations((current) => {
        const next = { ...current };
        delete next[annotationKey(sourceId, game.game_id)];
        return next;
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "删除批注失败");
    } finally {
      setSavingAnnotationId("");
    }
  }

  async function refreshProjectStatus() {
    setRefreshingProjectStatus(true);
    setLocalConfigWriteMessage("");
    setPricingInitMessage("");
    setStrategyInstallMessage("");
    setProviderSetupMessage("");
    setSetupChecksMessage("");
    setHandoffBundleMessage("");
    setHandoffVerifyMessage("");
    setBaselinePreflightMessage("");
    setProviderTestMessage("");
    setResultGateCheckMessage("");
    setError("");
    try {
      const [projectStatusResult, operatorStatusResult] = await Promise.all([
        api.refreshProjectStatus(),
        api.getOperatorStatus(),
      ]);
      setProjectStatus(projectStatusResult);
      setOperatorStatus(operatorStatusResult);
    } catch (err) {
      setError(err instanceof Error ? err.message : "刷新项目状态失败");
    } finally {
      setRefreshingProjectStatus(false);
    }
  }

  async function writeLocalConfigs() {
    setWritingLocalConfigs(true);
    setLocalConfigWriteMessage("");
    setPricingInitMessage("");
    setStrategyInstallMessage("");
    setProviderSetupMessage("");
    setSetupChecksMessage("");
    setHandoffBundleMessage("");
    setHandoffVerifyMessage("");
    setBaselinePreflightMessage("");
    setProviderTestMessage("");
    setResultGateCheckMessage("");
    setError("");
    try {
      const projectStatusResult = await api.writeLocalConfigs(false);
      const operatorStatusResult = await api.getOperatorStatus();
      setProjectStatus(projectStatusResult);
      setOperatorStatus(operatorStatusResult);
      setLocalConfigWriteMessage(localConfigWriteSummary(projectStatusResult));
    } catch (err) {
      setError(err instanceof Error ? err.message : "写入本地实验配置失败");
    } finally {
      setWritingLocalConfigs(false);
    }
  }

  async function initPricing() {
    setInitializingPricing(true);
    setPricingInitMessage("");
    setProviderSetupMessage("");
    setSetupChecksMessage("");
    setHandoffBundleMessage("");
    setHandoffVerifyMessage("");
    setError("");
    try {
      const projectStatusResult = await api.initPricing(false);
      setProjectStatus(projectStatusResult);
      setPricingInitMessage(pricingInitSummary(projectStatusResult));
    } catch (err) {
      setError(err instanceof Error ? err.message : "初始化 pricing 文件失败");
    } finally {
      setInitializingPricing(false);
    }
  }

  async function installBaselineStrategy() {
    setInstallingStrategy(true);
    setStrategyInstallMessage("");
    setProviderSetupMessage("");
    setSetupChecksMessage("");
    setHandoffBundleMessage("");
    setHandoffVerifyMessage("");
    setError("");
    try {
      const projectStatusResult = await api.installBaselineStrategy();
      const operatorStatusResult = await api.getOperatorStatus();
      setProjectStatus(projectStatusResult);
      setOperatorStatus(operatorStatusResult);
      setStrategyInstallMessage(strategyInstallSummary(projectStatusResult));
    } catch (err) {
      setError(err instanceof Error ? err.message : "安装 baseline 策略失败");
    } finally {
      setInstallingStrategy(false);
    }
  }

  async function saveProviderSetup() {
    const name = providerSetup.name.trim();
    const model = providerSetup.model.trim();
    const apiKey = providerSetup.apiKey.trim();
    const baseUrl = providerSetup.baseUrl.trim();
    setProviderSetupMessage("");
    setHandoffBundleMessage("");
    setHandoffVerifyMessage("");
    setError("");

    if (!name || !model || !apiKey) {
      setProviderSetupMessage("Provider setup requires name, model, and API key.");
      return;
    }

    setSavingProviderSetup(true);
    try {
      await api.saveProvider({
        name,
        provider_type: "openai_compatible",
        api_key: apiKey,
        base_url: baseUrl || undefined,
        models: [model],
      });
      await api.setDefaultProvider(name);
      const [projectStatusResult, operatorStatusResult] = await Promise.all([
        api.refreshProjectStatus(),
        api.getOperatorStatus(),
      ]);
      setProjectStatus(projectStatusResult);
      setOperatorStatus(operatorStatusResult);
      setProviderSetup((current) => ({ ...current, apiKey: "" }));
      setProviderSetupMessage(`Saved ${name} as the default provider with model ${model}. Run Test Provider before collecting samples.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "保存 Provider 失败");
    } finally {
      setSavingProviderSetup(false);
    }
  }

  async function runBaselinePreflight() {
    setRunningBaselinePreflight(true);
    setBaselinePreflightMessage("");
    setProviderTestMessage("");
    setResultGateCheckMessage("");
    setProviderSetupMessage("");
    setSetupChecksMessage("");
    setHandoffBundleMessage("");
    setHandoffVerifyMessage("");
    setError("");
    try {
      const projectStatusResult = await api.runBaselinePreflight();
      const operatorStatusResult = await api.getOperatorStatus();
      setProjectStatus(projectStatusResult);
      setOperatorStatus(operatorStatusResult);
      setBaselinePreflightMessage(baselinePreflightSummary(projectStatusResult));
    } catch (err) {
      setError(err instanceof Error ? err.message : "运行 baseline 预检失败");
    } finally {
      setRunningBaselinePreflight(false);
    }
  }

  async function testRuntimeProvider() {
    const provider = operatorStatus?.provider?.runtime_provider || {};
    const providerName = provider.name?.trim() || "";
    const model = provider.default_model?.trim() || "";
    setProviderTestMessage("");
    setResultGateCheckMessage("");
    setProviderSetupMessage("");
    setSetupChecksMessage("");
    setHandoffBundleMessage("");
    setHandoffVerifyMessage("");
    setError("");

    if (!providerName) {
      setProviderTestMessage("Provider test skipped: no runtime provider is configured.");
      return;
    }
    if (provider.is_smoke || provider.provider_type === "smoke_local" || provider.key_status === "smoke") {
      setProviderTestMessage("Provider test skipped: Smoke Local is only for plumbing; configure a real default provider first.");
      return;
    }
    if (provider.key_status !== "configured") {
      setProviderTestMessage(`Provider test skipped: default provider key status is ${provider.key_status || "unknown"}.`);
      return;
    }

    setTestingProvider(true);
    try {
      const result = await api.testProvider(providerName, model);
      const operatorStatusResult = await api.getOperatorStatus();
      setOperatorStatus(operatorStatusResult);
      setProviderTestMessage(providerTestSummary(result));
    } catch (err) {
      setProviderTestMessage(`Provider test failed: ${err instanceof Error ? err.message : "unknown error"}.`);
    } finally {
      setTestingProvider(false);
    }
  }

  async function checkResultGate(kind: "canary" | "baseline") {
    setCheckingResultGate(kind);
    setResultGateCheckMessage("");
    setSetupChecksMessage("");
    setHandoffBundleMessage("");
    setHandoffVerifyMessage("");
    setError("");
    try {
      const projectStatusResult = kind === "canary" ? await api.checkCanaryResultGate() : await api.checkBaselineResultGate();
      const operatorStatusResult = await api.getOperatorStatus();
      setProjectStatus(projectStatusResult);
      setOperatorStatus(operatorStatusResult);
      setResultGateCheckMessage(resultGateCheckSummary(projectStatusResult));
    } catch (err) {
      setError(err instanceof Error ? err.message : `检查 ${kind} gate 失败`);
    } finally {
      setCheckingResultGate("");
    }
  }

  async function runSetupChecks() {
    setRunningSetupChecks(true);
    setLocalConfigWriteMessage("");
    setPricingInitMessage("");
    setStrategyInstallMessage("");
    setProviderSetupMessage("");
    setSetupChecksMessage("");
    setHandoffBundleMessage("");
    setHandoffVerifyMessage("");
    setBaselinePreflightMessage("");
    setProviderTestMessage("");
    setResultGateCheckMessage("");
    setError("");

    try {
      const pricingStatus = await api.initPricing(false);
      setPricingInitMessage(pricingInitSummary(pricingStatus));

      const strategyStatus = await api.installBaselineStrategy();
      setStrategyInstallMessage(strategyInstallSummary(strategyStatus));

      const configsStatus = await api.writeLocalConfigs(false);
      setLocalConfigWriteMessage(localConfigWriteSummary(configsStatus));

      const operatorBeforeTest = await api.getOperatorStatus();
      const provider = operatorBeforeTest.provider?.runtime_provider || {};
      const providerName = provider.name?.trim() || "";
      const model = provider.default_model?.trim() || "";
      const realProviderReady = Boolean(
        providerName &&
          provider.provider_type !== "smoke_local" &&
          !provider.is_smoke &&
          provider.key_status === "configured"
      );
      if (!providerName) {
        setProviderTestMessage("Provider test skipped: no runtime provider is configured.");
      } else if (provider.is_smoke || provider.provider_type === "smoke_local" || provider.key_status === "smoke") {
        setProviderTestMessage("Provider test skipped: Smoke Local is only for plumbing; configure a real default provider first.");
      } else if (provider.key_status !== "configured") {
        setProviderTestMessage(`Provider test skipped: default provider key status is ${provider.key_status || "unknown"}.`);
      } else {
        try {
          const providerResult = await api.testProvider(providerName, model);
          setProviderTestMessage(providerTestSummary(providerResult));
        } catch (err) {
          setProviderTestMessage(`Provider test failed: ${err instanceof Error ? err.message : "unknown error"}.`);
        }
      }

      const baselineConfigExists = Boolean(configsStatus.run_plan?.local_configs?.baseline_status?.exists);
      if (!realProviderReady) {
        setBaselinePreflightMessage("Preflight skipped: configure a real default provider first.");
      } else if (!baselineConfigExists) {
        setBaselinePreflightMessage("Preflight skipped: baseline local config is missing.");
      } else {
        const preflightStatus = await api.runBaselinePreflight();
        setBaselinePreflightMessage(baselinePreflightSummary(preflightStatus));
      }

      const [projectStatusResult, operatorStatusResult] = await Promise.all([
        api.refreshProjectStatus(),
        api.getOperatorStatus(),
      ]);
      setProjectStatus(projectStatusResult);
      setOperatorStatus(operatorStatusResult);
      setSetupChecksMessage("Setup checks finished; no canary or baseline batch was started.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "运行 setup checks 失败");
    } finally {
      setRunningSetupChecks(false);
    }
  }

  async function generateHandoffBundle() {
    setGeneratingHandoffBundle(true);
    setLocalConfigWriteMessage("");
    setPricingInitMessage("");
    setStrategyInstallMessage("");
    setProviderSetupMessage("");
    setSetupChecksMessage("");
    setHandoffBundleMessage("");
    setHandoffVerifyMessage("");
    setBaselinePreflightMessage("");
    setProviderTestMessage("");
    setResultGateCheckMessage("");
    setError("");
    try {
      const [projectStatusResult, operatorStatusResult] = await Promise.all([
        api.generateHandoffBundle(),
        api.getOperatorStatus(),
      ]);
      setProjectStatus(projectStatusResult);
      setOperatorStatus(operatorStatusResult);
      setHandoffBundleMessage(handoffBundleSummary(projectStatusResult));
    } catch (err) {
      setError(err instanceof Error ? err.message : "生成 handoff bundle 失败");
    } finally {
      setGeneratingHandoffBundle(false);
    }
  }

  async function verifyHandoffBundle() {
    setVerifyingHandoffBundle(true);
    setLocalConfigWriteMessage("");
    setPricingInitMessage("");
    setStrategyInstallMessage("");
    setProviderSetupMessage("");
    setSetupChecksMessage("");
    setHandoffBundleMessage("");
    setHandoffVerifyMessage("");
    setBaselinePreflightMessage("");
    setProviderTestMessage("");
    setResultGateCheckMessage("");
    setError("");
    try {
      const projectStatusResult = await api.verifyHandoffBundle();
      setProjectStatus(projectStatusResult);
      setHandoffVerifyMessage(handoffVerifySummary(projectStatusResult));
    } catch (err) {
      setError(err instanceof Error ? err.message : "验证 handoff bundle 失败");
    } finally {
      setVerifyingHandoffBundle(false);
    }
  }

  return (
    <div style={styles.page}>
      <section style={styles.headerPanel}>
        <div>
          <div style={styles.eyebrow}>Review Center</div>
          <h2 style={styles.title}>实验复盘</h2>
          <div style={styles.subtitle}>
            {activeSource ? `${activeSource.label} · ${activeSource.path}` : "加载可用数据源"}
          </div>
        </div>
        <div style={styles.headerActions}>
          <label style={styles.field}>
            <span style={styles.label}>数据源</span>
            <select value={sourceId} onChange={(event) => setSourceId(event.target.value)} disabled={loadingSources}>
              {sources.map((source) => (
                <option key={source.source_id} value={source.source_id}>
                  {source.label}{source.available ? ` · ${source.game_count} 局` : " · 未生成"}
                </option>
              ))}
            </select>
          </label>
        </div>
      </section>

      {error && <div style={styles.errorBanner}>{error}</div>}

      {busy ? (
        <div style={styles.emptyState}>正在加载复盘数据...</div>
      ) : data ? (
        <>
          {projectStatus?.available && (
            <ProjectStatusPanel
              status={projectStatus}
              providerSetup={providerSetup}
              refreshing={refreshingProjectStatus}
              writingLocalConfigs={writingLocalConfigs}
              initializingPricing={initializingPricing}
              installingStrategy={installingStrategy}
              savingProviderSetup={savingProviderSetup}
              runningSetupChecks={runningSetupChecks}
              generatingHandoffBundle={generatingHandoffBundle}
              verifyingHandoffBundle={verifyingHandoffBundle}
              runningBaselinePreflight={runningBaselinePreflight}
              testingProvider={testingProvider}
              checkingResultGate={checkingResultGate}
              localConfigWriteMessage={localConfigWriteMessage}
              pricingInitMessage={pricingInitMessage}
              strategyInstallMessage={strategyInstallMessage}
              providerSetupMessage={providerSetupMessage}
              setupChecksMessage={setupChecksMessage}
              handoffBundleMessage={handoffBundleMessage}
              handoffVerifyMessage={handoffVerifyMessage}
              baselinePreflightMessage={baselinePreflightMessage}
              providerTestMessage={providerTestMessage}
              resultGateCheckMessage={resultGateCheckMessage}
              onRefresh={() => void refreshProjectStatus()}
              onProviderSetupChange={setProviderSetup}
              onSaveProviderSetup={() => void saveProviderSetup()}
              onRunSetupChecks={() => void runSetupChecks()}
              onGenerateHandoffBundle={() => void generateHandoffBundle()}
              onVerifyHandoffBundle={() => void verifyHandoffBundle()}
              onWriteLocalConfigs={() => void writeLocalConfigs()}
              onInitPricing={() => void initPricing()}
              onInstallStrategy={() => void installBaselineStrategy()}
              onRunBaselinePreflight={() => void runBaselinePreflight()}
              onTestProvider={() => void testRuntimeProvider()}
              onCheckCanaryGate={() => void checkResultGate("canary")}
              onCheckBaselineGate={() => void checkResultGate("baseline")}
            />
          )}

          {operatorStatus && <OperatorStatusPanel status={operatorStatus} />}

          {decision?.available && <ExperimentDecisionPanel decision={decision} />}

          {decisionHistory?.available && <DecisionHistoryPanel history={decisionHistory} />}

          <section style={styles.metricsGrid}>
            <MetricCard label="样本数" value={`${filteredGames.length} / ${data.game_count}`} detail={data.overview.sample_size_note || "sample"} />
            <MetricCard label="完成率" value={formatPercent(data.overview.completed_game_rate)} detail="completed_game_rate" tone="#73d0c1" />
            <MetricCard label="可比较" value={`${data.readiness?.comparison_eligible_games ?? 0}`} detail={data.readiness?.status || "readiness"} tone="#73d0c1" />
            <MetricCard label="高优先复盘" value={`${data.readiness?.high_priority_review_games ?? 0}`} detail={data.readiness?.decision || "review gate"} tone="#ff8f72" />
            <MetricCard label="平均轮数" value={formatNumber(data.overview.avg_rounds)} detail="avg_rounds" tone="#f2bf6d" />
            <MetricCard label="发言字符" value={`${data.overview.total_public_speech_chars || 0}`} detail={`${formatNumber(data.overview.avg_public_speech_chars)} / speech`} tone="#73d0c1" />
            <MetricCard label="投票参与" value={formatPercent(data.overview.avg_vote_participation_rate)} detail={`${formatNumber(data.overview.avg_votes_per_player)} votes / player`} tone="#f2bf6d" />
            <MetricCard label="质量标记" value={`${data.quality_flags.reduce((sum, item) => sum + item.count, 0)}`} detail={`${data.quality_flags.length} 类 flag`} tone="#ff8f72" />
            <MetricCard label="已批注" value={`${annotatedCount}`} detail="local review notes" tone="#d8c7ff" />
            <MetricCard label="LLM 调用" value={`${data.overview.total_llm_calls || 0}`} detail={`${formatNumber(data.overview.avg_llm_calls_per_game)} / game`} tone="#9fd4ff" />
            <MetricCard label="LLM Tokens" value={`${data.overview.total_llm_tokens || 0}`} detail={`${formatNumber(data.overview.avg_llm_tokens_per_game)} / game`} tone="#b8e994" />
            <MetricCard label="发言效率" value={formatNumber(data.overview.avg_public_speech_chars_per_1k_tokens)} detail="chars / 1k tokens" tone="#b8e994" />
            <MetricCard label="平均延迟" value={formatLatency(data.overview.avg_llm_latency_ms)} detail="avg_llm_latency_ms" tone="#f2bf6d" />
            <MetricCard label="估算成本" value={formatCost(data.overview.estimated_llm_cost_usd)} detail={`${data.overview.llm_cost_available_games || 0} games priced`} tone="#d8c7ff" />
          </section>

          <section style={styles.filterPanel}>
            <FilterSelect label="板子" value={filters.family} values={data.filters.families} onChange={(family) => setFilters((current) => ({ ...current, family }))} />
            <FilterSelect label="实验" value={filters.experiment} values={data.filters.experiments} onChange={(experiment) => setFilters((current) => ({ ...current, experiment }))} />
            <FilterSelect label="提示词" value={filters.prompt} values={data.filters.prompts} onChange={(prompt) => setFilters((current) => ({ ...current, prompt }))} />
            <FilterSelect label="策略" value={filters.strategy} values={data.filters.strategies} onChange={(strategy) => setFilters((current) => ({ ...current, strategy }))} />
            <FilterSelect label="记忆" value={filters.memory} values={data.filters.memory_modes} onChange={(memory) => setFilters((current) => ({ ...current, memory }))} />
            <FilterSelect label="胜方" value={filters.winner} values={data.filters.winners} onChange={(winner) => setFilters((current) => ({ ...current, winner }))} renderValue={winnerLabel} />
            <FilterSelect label="Flag" value={filters.flag} values={data.filters.flags} onChange={(flag) => setFilters((current) => ({ ...current, flag }))} />
            <FilterSelect
              label="复盘状态"
              value={filters.reviewStatus}
              values={["none", ...REVIEW_STATUS_VALUES]}
              onChange={(reviewStatus) => setFilters((current) => ({ ...current, reviewStatus }))}
              renderValue={reviewStatusLabel}
            />
            <FilterSelect
              label="风险"
              value={filters.reviewSeverity}
              values={REVIEW_SEVERITY_VALUES}
              onChange={(reviewSeverity) => setFilters((current) => ({ ...current, reviewSeverity }))}
              renderValue={reviewSeverityLabel}
            />
            <label style={styles.field}>
              <span style={styles.label}>检索</span>
              <input
                value={filters.search}
                onChange={(event) => setFilters((current) => ({ ...current, search: event.target.value }))}
                placeholder="game id / agent / event"
              />
            </label>
            <button
              type="button"
              style={filters.flaggedOnly ? styles.activeToggle : styles.toggle}
              onClick={() => setFilters((current) => ({ ...current, flaggedOnly: !current.flaggedOnly }))}
            >
              仅异常样本
            </button>
            <button type="button" style={styles.secondaryButton} onClick={() => setFilters(EMPTY_FILTERS)}>
              清空筛选
            </button>
          </section>

          <section style={styles.mainGrid}>
            <div style={styles.gameListPanel}>
              <div style={styles.panelHeader}>
                <div>
                  <h3 style={styles.panelTitle}>样本列表</h3>
                  <div style={styles.panelMeta}>{filteredGames.length} 局匹配当前筛选</div>
                </div>
                <WinnerBreakdown winnerCounts={data.overview.winner_counts || {}} />
              </div>

              {filteredGames.length === 0 ? (
                <div style={styles.emptyState}>没有匹配样本</div>
              ) : (
                <div style={styles.tableWrap}>
                  <table style={styles.table}>
                    <thead>
                      <tr>
                        <th style={styles.th}>Game</th>
                        <th style={styles.th}>胜方</th>
                        <th style={styles.th}>轮数</th>
                        <th style={styles.th}>事件</th>
                        <th style={styles.th}>LLM</th>
                        <th style={styles.th}>复盘</th>
                        <th style={styles.th}>门控</th>
                        <th style={styles.th}>Flag</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredGames.map((game) => {
                        const annotation = annotations[annotationKey(sourceId, game.game_id)];
                        return (
                          <tr
                            key={game.game_id}
                            style={game.game_id === selectedGame?.game_id ? styles.activeRow : styles.row}
                            onClick={() => setSelectedGameId(game.game_id)}
                          >
                            <td style={styles.td}>
                              <div style={styles.gameId}>{game.game_id}</div>
                              <div style={styles.muted}>
                                {game.game_family} · {game.experiment_id || "ad_hoc"}
                              </div>
                            </td>
                            <td style={styles.td}>{winnerLabel(game.winner)}</td>
                            <td style={styles.td}>{game.rounds}</td>
                            <td style={styles.td}>{game.event_count}</td>
                            <td style={styles.td}>
                              <div>{game.llm_call_count || 0} calls</div>
                              <div style={styles.muted}>
                                {(game.public_speech_chars || 0)} chars · {formatNumber(game.public_speech_chars_per_1k_tokens)} chars/1k
                              </div>
                              <div style={styles.muted}>{game.llm_total_tokens || 0} tokens · {formatLatency(game.llm_avg_latency_ms)}</div>
                            </td>
                            <td style={styles.td}>
                              <AnnotationBadge annotation={annotation} />
                            </td>
                            <td style={styles.td}>
                              <div>{game.comparison_eligible ? "可比较" : "暂缓"}</div>
                              <div style={styles.muted}>{game.review_priority || "low"}</div>
                            </td>
                            <td style={styles.td}>
                              {game.flags.length > 0 ? (
                                <span style={styles.flagPill}>{game.flags.join(", ")}</span>
                              ) : (
                                <span style={styles.muted}>-</span>
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>

            <div style={styles.detailPanel}>
              {selectedGame ? (
                <GameDetail
                  game={selectedGame}
                  annotation={annotations[annotationKey(sourceId, selectedGame.game_id)]}
                  saving={savingAnnotationId === selectedGame.game_id}
                  onSave={(payload) => void saveAnnotation(selectedGame, payload)}
                  onDelete={() => void deleteAnnotation(selectedGame)}
                />
              ) : (
                <div style={styles.emptyState}>选择一局样本查看事件明细</div>
              )}
            </div>
          </section>

          {(data.recommendations.length > 0 || data.load_errors.length > 0) && (
            <section style={styles.notesPanel}>
              {data.recommendations.length > 0 && (
                <div>
                  <h3 style={styles.panelTitle}>建议</h3>
                  <ul style={styles.noteList}>
                    {data.recommendations.map((item) => (
                      <li key={item}>{item}</li>
                    ))}
                  </ul>
                </div>
              )}
              {data.load_errors.length > 0 && (
                <div>
                  <h3 style={styles.panelTitle}>加载错误</h3>
                  <ul style={styles.noteList}>
                    {data.load_errors.map((item, index) => (
                      <li key={`${item.source || item.game_id || "error"}-${index}`}>{item.error}</li>
                    ))}
                  </ul>
                </div>
              )}
            </section>
          )}
        </>
      ) : (
        <div style={styles.emptyState}>暂无可用复盘数据</div>
      )}
    </div>
  );
}

function ProjectStatusPanel({
  status,
  providerSetup,
  refreshing,
  writingLocalConfigs,
  initializingPricing,
  installingStrategy,
  savingProviderSetup,
  runningSetupChecks,
  generatingHandoffBundle,
  verifyingHandoffBundle,
  runningBaselinePreflight,
  testingProvider,
  checkingResultGate,
  localConfigWriteMessage,
  pricingInitMessage,
  strategyInstallMessage,
  providerSetupMessage,
  setupChecksMessage,
  handoffBundleMessage,
  handoffVerifyMessage,
  baselinePreflightMessage,
  providerTestMessage,
  resultGateCheckMessage,
  onRefresh,
  onProviderSetupChange,
  onSaveProviderSetup,
  onRunSetupChecks,
  onGenerateHandoffBundle,
  onVerifyHandoffBundle,
  onWriteLocalConfigs,
  onInitPricing,
  onInstallStrategy,
  onRunBaselinePreflight,
  onTestProvider,
  onCheckCanaryGate,
  onCheckBaselineGate,
}: {
  status: ProjectStatusResponse;
  providerSetup: ProviderSetupState;
  refreshing: boolean;
  writingLocalConfigs: boolean;
  initializingPricing: boolean;
  installingStrategy: boolean;
  savingProviderSetup: boolean;
  runningSetupChecks: boolean;
  generatingHandoffBundle: boolean;
  verifyingHandoffBundle: boolean;
  runningBaselinePreflight: boolean;
  testingProvider: boolean;
  checkingResultGate: string;
  localConfigWriteMessage: string;
  pricingInitMessage: string;
  strategyInstallMessage: string;
  providerSetupMessage: string;
  setupChecksMessage: string;
  handoffBundleMessage: string;
  handoffVerifyMessage: string;
  baselinePreflightMessage: string;
  providerTestMessage: string;
  resultGateCheckMessage: string;
  onRefresh: () => void;
  onProviderSetupChange: (next: ProviderSetupState) => void;
  onSaveProviderSetup: () => void;
  onRunSetupChecks: () => void;
  onGenerateHandoffBundle: () => void;
  onVerifyHandoffBundle: () => void;
  onWriteLocalConfigs: () => void;
  onInitPricing: () => void;
  onInstallStrategy: () => void;
  onRunBaselinePreflight: () => void;
  onTestProvider: () => void;
  onCheckCanaryGate: () => void;
  onCheckBaselineGate: () => void;
}) {
  const blockers = status.blockers || status.handoff?.current_blockers || [];
  const nextActions = status.next_actions || status.handoff?.next_actions || [];
  const reportIndex = status.report_index || {};
  const decisionIndex = status.decision_index || {};
  const runPlan = status.run_plan || {};
  const handoffBundle = status.handoff_bundle || {};
  const canaryGate = runPlan.canary_gate || {};
  const canarySummary = canaryGate.summary || {};
  const baselineGate = runPlan.baseline_gate || {};
  const baselineSummary = baselineGate.summary || {};
  const candidatePlan = runPlan.candidate_plan || {};
  const runPlanCommands = runPlan.commands || [];
  const providerTarget = runPlan.provider_target || {};
  const localConfigs = runPlan.local_configs || {};
  const canaryConfig = localConfigs.canary_status || {};
  const baselineConfig = localConfigs.baseline_status || {};
  const pricing = status.pricing || {};
  const pricingFile = baselineConfig.pricing_file || canaryConfig.pricing_file || "";
  const pricingExists = Boolean(baselineConfig.pricing_exists || canaryConfig.pricing_exists || pricing.local_exists);
  const pricingUsable = Boolean(pricing.usable_for_runs || (pricingFile && pricingExists && !pricing.needs_review));
  const pricingDetail = pricing.review_reason || pricingFile || pricing.local_file || "cost estimates disabled";
  const ready = status.ready_for_candidate_ab || status.ready_for_real_baseline_preflight;
  const tone = ready ? decisionStatusTone("ready_for_human_decision") : decisionStatusTone("blocked");
  const candidateTarget =
    candidatePlan.provider || candidatePlan.model
      ? `${candidatePlan.provider || "-"} / ${candidatePlan.model || "-"}`
      : candidatePlan.strategy_version || "strategy A/B";
  const statusActionBusy =
    refreshing ||
    writingLocalConfigs ||
    initializingPricing ||
    installingStrategy ||
    savingProviderSetup ||
    runningSetupChecks ||
    generatingHandoffBundle ||
    verifyingHandoffBundle ||
    runningBaselinePreflight ||
    testingProvider ||
    Boolean(checkingResultGate);

  return (
    <section style={{ ...styles.projectStatusPanel, borderColor: tone.border, background: tone.background }}>
      <div style={styles.decisionHeader}>
        <div>
          <div style={styles.eyebrow}>Project Status</div>
          <h3 style={styles.panelTitle}>{projectPhaseLabel(status.phase)}</h3>
          <div style={styles.panelMeta}>
            {status.generated_at ? `生成于 ${formatDateTime(status.generated_at)} · ` : ""}
            {status.path}
          </div>
        </div>
        <div style={styles.headerButtonGroup}>
          <button type="button" style={styles.primaryCompactButton} onClick={onRunSetupChecks} disabled={statusActionBusy}>
            {runningSetupChecks ? "Checking" : "Run Setup Checks"}
          </button>
          <button type="button" style={styles.compactButton} onClick={onGenerateHandoffBundle} disabled={statusActionBusy}>
            {generatingHandoffBundle ? "Generating" : "Generate Handoff"}
          </button>
          <button type="button" style={styles.compactButton} onClick={onVerifyHandoffBundle} disabled={statusActionBusy}>
            {verifyingHandoffBundle ? "Verifying" : "Verify Handoff"}
          </button>
          <button type="button" style={styles.compactButton} onClick={onWriteLocalConfigs} disabled={statusActionBusy}>
            {writingLocalConfigs ? "Writing" : "Write Configs"}
          </button>
          <button type="button" style={styles.compactButton} onClick={onInitPricing} disabled={statusActionBusy}>
            {initializingPricing ? "Initializing" : "Init Pricing"}
          </button>
          <button type="button" style={styles.compactButton} onClick={onInstallStrategy} disabled={statusActionBusy}>
            {installingStrategy ? "Installing" : "Install Strategy"}
          </button>
          <button type="button" style={styles.compactButton} onClick={onTestProvider} disabled={statusActionBusy}>
            {testingProvider ? "Testing" : "Test Provider"}
          </button>
          <button type="button" style={styles.compactButton} onClick={onCheckCanaryGate} disabled={statusActionBusy}>
            {checkingResultGate === "canary" ? "Checking" : "Check Canary"}
          </button>
          <button type="button" style={styles.compactButton} onClick={onCheckBaselineGate} disabled={statusActionBusy}>
            {checkingResultGate === "baseline" ? "Checking" : "Check Baseline"}
          </button>
          <button type="button" style={styles.compactButton} onClick={onRunBaselinePreflight} disabled={statusActionBusy}>
            {runningBaselinePreflight ? "Checking" : "Run Preflight"}
          </button>
          <button type="button" style={styles.compactButton} onClick={onRefresh} disabled={statusActionBusy}>
            {refreshing ? "Refreshing" : "Refresh"}
          </button>
          <span style={{ ...styles.decisionBadge, color: tone.text, borderColor: tone.border, background: tone.badge }}>
            {status.complete ? "COMPLETE" : "ACTIVE"}
          </span>
        </div>
      </div>

      <div style={styles.operatorGrid}>
        <StatusTile
          label="Real Baseline"
          value={status.ready_for_real_baseline_preflight ? "预检就绪" : "预检阻塞"}
          detail="provider + backend preflight"
          ok={status.ready_for_real_baseline_preflight}
        />
        <StatusTile
          label="Candidate A/B"
          value={status.ready_for_candidate_ab ? "可进入候选对比" : "尚不可对比"}
          detail="baseline + ready report"
          ok={status.ready_for_candidate_ab}
        />
        <StatusTile
          label="Reports"
          value={`${reportIndex.ready_run_count || 0}/${reportIndex.run_count || 0}`}
          detail={`${reportIndex.experiment_count || 0} experiments indexed`}
          ok={(reportIndex.ready_run_count || 0) > 0}
        />
        <StatusTile
          label="Decisions"
          value={`${decisionIndex.decision_count || 0}`}
          detail="indexed decision artifacts"
          ok={(decisionIndex.decision_count || 0) > 0}
        />
        <StatusTile
          label="Run Plan"
          value={runPlanStatusLabel(runPlan.status || "")}
          detail={`${runPlan.blocker_count || 0} blockers`}
          ok={Boolean(runPlan.safe_to_run_now)}
        />
        <StatusTile
          label="Provider Target"
          value={providerTarget.name ? `${providerTarget.name} / ${providerTarget.model || "-"}` : "未锁定"}
          detail={`${providerTarget.provider_type || "-"} · source=${providerTarget.source || "-"}`}
          ok={Boolean(providerTarget.name && providerTarget.provider_type && providerTarget.model)}
        />
        <StatusTile
          label="Canary Config"
          value={canaryConfig.exists ? "已生成" : "未生成"}
          detail={localConfigDetail(canaryConfig, localConfigs.canary)}
          ok={Boolean(canaryConfig.exists)}
        />
        <StatusTile
          label="Baseline Config"
          value={baselineConfig.exists ? "已生成" : "未生成"}
          detail={localConfigDetail(baselineConfig, localConfigs.baseline)}
          ok={Boolean(baselineConfig.exists)}
        />
        <StatusTile
          label="Pricing"
          value={pricingUsable ? "可用于门禁" : pricingExists ? "需校准" : pricingFile ? "文件缺失" : "未初始化"}
          detail={pricingDetail}
          ok={pricingUsable}
        />
        <StatusTile
          label="Canary Gate"
          value={canaryGate.ok ? "通过" : "阻塞"}
          detail={`${canarySummary.comparison_eligible_games || 0}/${canarySummary.completed_game_count || 0} eligible`}
          ok={Boolean(canaryGate.ok)}
        />
        <StatusTile
          label="Baseline Gate"
          value={baselineGate.ok ? "通过" : "阻塞"}
          detail={`${baselineSummary.comparison_eligible_games || 0}/${baselineSummary.completed_game_count || 0} eligible`}
          ok={Boolean(baselineGate.ok)}
        />
        <StatusTile
          label="Candidate Plan"
          value={candidatePlan.ready ? "可启动" : "等待基线"}
          detail={candidateTarget}
          ok={Boolean(candidatePlan.ready)}
        />
        <StatusTile
          label="Handoff"
          value={handoffBundle.available ? (handoffBundle.safe_to_share ? "可分享" : "需检查") : "未生成"}
          detail={handoffBundle.available ? `${handoffBundle.copied_count || 0} files · ${handoffBundle.readme || ""}` : "artifacts/handoff/latest"}
          ok={Boolean(handoffBundle.available && handoffBundle.safe_to_share)}
        />
      </div>

      <ProviderSetupPanel
        setup={providerSetup}
        saving={savingProviderSetup}
        disabled={statusActionBusy}
        onChange={onProviderSetupChange}
        onSave={onSaveProviderSetup}
      />

      {runPlan.immediate_next_command && (
        <div style={styles.commandLine}>
          <span style={styles.metricLabel}>Next Command</span>
          <code style={styles.commandCode}>{runPlan.immediate_next_command}</code>
        </div>
      )}

      {localConfigWriteMessage && (
        <div style={styles.commandLine}>
          <span style={styles.metricLabel}>Local Config Write</span>
          <div style={styles.panelMeta}>{localConfigWriteMessage}</div>
        </div>
      )}

      {pricingInitMessage && (
        <div style={styles.commandLine}>
          <span style={styles.metricLabel}>Pricing Init</span>
          <div style={styles.panelMeta}>{pricingInitMessage}</div>
        </div>
      )}

      {strategyInstallMessage && (
        <div style={styles.commandLine}>
          <span style={styles.metricLabel}>Strategy Install</span>
          <div style={styles.panelMeta}>{strategyInstallMessage}</div>
        </div>
      )}

      {providerSetupMessage && (
        <div style={styles.commandLine}>
          <span style={styles.metricLabel}>Provider Setup</span>
          <div style={styles.panelMeta}>{providerSetupMessage}</div>
        </div>
      )}

      {setupChecksMessage && (
        <div style={styles.commandLine}>
          <span style={styles.metricLabel}>Setup Checks</span>
          <div style={styles.panelMeta}>{setupChecksMessage}</div>
        </div>
      )}

      {handoffBundleMessage && (
        <div style={styles.commandLine}>
          <span style={styles.metricLabel}>Handoff Bundle</span>
          <div style={styles.panelMeta}>{handoffBundleMessage}</div>
        </div>
      )}

      {handoffVerifyMessage && (
        <div style={styles.commandLine}>
          <span style={styles.metricLabel}>Handoff Verify</span>
          <div style={styles.panelMeta}>{handoffVerifyMessage}</div>
        </div>
      )}

      {providerTestMessage && (
        <div style={styles.commandLine}>
          <span style={styles.metricLabel}>Provider Test</span>
          <div style={styles.panelMeta}>{providerTestMessage}</div>
        </div>
      )}

      {baselinePreflightMessage && (
        <div style={styles.commandLine}>
          <span style={styles.metricLabel}>Baseline Preflight</span>
          <div style={styles.panelMeta}>{baselinePreflightMessage}</div>
        </div>
      )}

      {resultGateCheckMessage && (
        <div style={styles.commandLine}>
          <span style={styles.metricLabel}>Result Gate Check</span>
          <div style={styles.panelMeta}>{resultGateCheckMessage}</div>
        </div>
      )}

      {runPlanCommands.length > 0 && <RunPlanSteps commands={runPlanCommands} />}

      {(blockers.length > 0 || nextActions.length > 0) && (
        <div style={styles.decisionLists}>
          <DecisionList title="Current Blockers" items={blockers} tone="#ffd0c6" />
          <DecisionList title="Next Actions" items={nextActions} tone="#d8c7ff" />
        </div>
      )}
    </section>
  );
}

function ProviderSetupPanel({
  setup,
  saving,
  disabled,
  onChange,
  onSave,
}: {
  setup: ProviderSetupState;
  saving: boolean;
  disabled: boolean;
  onChange: (next: ProviderSetupState) => void;
  onSave: () => void;
}) {
  return (
    <div style={styles.providerSetupPanel}>
      <div style={styles.panelHeaderCompact}>
        <div>
          <div style={styles.metricLabel}>Provider Setup</div>
          <div style={styles.panelMeta}>Local OpenAI-compatible default provider</div>
        </div>
        <button type="button" style={styles.compactButton} onClick={onSave} disabled={disabled}>
          {saving ? "Saving" : "Save Default Provider"}
        </button>
      </div>
      <div style={styles.providerSetupGrid}>
        <label style={styles.field}>
          <span style={styles.label}>Name</span>
          <input
            value={setup.name}
            disabled={disabled}
            onChange={(event) => onChange({ ...setup, name: event.target.value })}
            placeholder="OpenAI Compatible"
          />
        </label>
        <label style={styles.field}>
          <span style={styles.label}>Base URL</span>
          <input
            value={setup.baseUrl}
            disabled={disabled}
            onChange={(event) => onChange({ ...setup, baseUrl: event.target.value })}
            placeholder="https://api.openai.com/v1"
          />
        </label>
        <label style={styles.field}>
          <span style={styles.label}>Model</span>
          <input
            value={setup.model}
            disabled={disabled}
            onChange={(event) => onChange({ ...setup, model: event.target.value })}
            placeholder="gpt-4.1-mini"
          />
        </label>
        <label style={styles.field}>
          <span style={styles.label}>API Key</span>
          <input
            type="password"
            value={setup.apiKey}
            disabled={disabled}
            onChange={(event) => onChange({ ...setup, apiKey: event.target.value })}
            placeholder="stored locally in backend settings"
          />
        </label>
      </div>
    </div>
  );
}

function localConfigDetail(config: ProjectStatusLocalConfig, fallbackPath?: string) {
  const provider = config.expected_provider || config.variable_provider || "";
  const model = config.expected_model || config.variable_model || "";
  if (provider || model) {
    return `${provider || "-"} / ${model || "-"}`;
  }
  return config.path || fallbackPath || "path missing";
}

function localConfigWriteSummary(status: ProjectStatusResponse) {
  const result = status.local_config_write;
  if (!result) {
    return "Local config write finished; status refreshed.";
  }
  const pricing = result.pricing_attached && result.pricing_file
    ? ` Pricing will be attached from ${result.pricing_file}.`
    : result.pricing_skipped_reason
      ? ` Pricing skipped: ${result.pricing_skipped_reason}.`
      : "";
  const writes = result.config_writes || [];
  const reasons = Array.from(
    new Set(
      writes
        .map((item) => item.reason || "")
        .filter(Boolean)
    )
  );
  if ((result.written_count || 0) > 0) {
    return `Generated ${result.written_count} local config file(s); skipped ${result.skipped_count || 0}.${pricing}`;
  }
  if (reasons.length > 0) {
    return `No local config files written: ${reasons.join("; ")}.${pricing}`;
  }
  return `No local config files written; skipped ${result.skipped_count || 0}.${pricing}`;
}

function pricingInitSummary(status: ProjectStatusResponse) {
  const result = status.pricing_init;
  if (!result) {
    return "Pricing init finished; status refreshed.";
  }
  const path = result.local_file || "configs/model_pricing.local.json";
  if (result.written) {
    return `Created ${path}. Replace example prices with current provider pricing before using cost estimates for decisions.`;
  }
  if (result.skipped) {
    return `${path} already exists; local prices were not overwritten.`;
  }
  return result.note || `Pricing file ready at ${path}.`;
}

function strategyInstallSummary(status: ProjectStatusResponse) {
  const result = status.strategy_install;
  if (!result) {
    return "Strategy install finished; status refreshed.";
  }
  const strategy = result.active_strategy || {};
  const label = `${strategy.strategy_id || "-"} / ${strategy.strategy_version || "-"}`;
  const detail = `${strategy.prompt_version || "-"} · ${strategy.memory_mode || "-"}`;
  return `Installed baseline strategy ${label} from ${result.source_file || "baseline pack"}; ${detail}.`;
}

function baselinePreflightSummary(status: ProjectStatusResponse) {
  const result = status.baseline_preflight;
  if (!result) {
    return "Baseline preflight finished; status refreshed.";
  }
  const state = result.ok
    ? "passed"
    : result.timed_out
      ? "timed out"
      : `failed with exit ${result.exit_code ?? "-"}`;
  const output = (result.output_tail || result.stderr || result.stdout || "").trim();
  const lastLines = output
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
    .slice(-4)
    .join(" / ");
  const configState = result.config_exists ? result.config || "baseline config" : `${result.config || "baseline config"} missing`;
  return lastLines ? `Preflight ${state} for ${configState}: ${lastLines}` : `Preflight ${state} for ${configState}.`;
}

function providerTestSummary(result: ProviderTestResult) {
  const usage = result.usage || {};
  const totalTokens = usage.total_tokens ?? usage.total ?? 0;
  const model = result.model_returned || result.model_requested || "-";
  return `Provider test passed: ${result.provider} / ${model}, ${result.duration_ms} ms, ${totalTokens || 0} tokens.`;
}

function resultGateCheckSummary(status: ProjectStatusResponse) {
  const result = status.result_gate_check;
  if (!result) {
    return "Result gate check finished; status refreshed.";
  }
  const label = result.kind === "baseline" ? "Baseline" : "Canary";
  const state = result.ok ? "passed" : result.timed_out ? "timed out" : `failed with exit ${result.exit_code ?? "-"}`;
  const output = (result.output_tail || result.stderr || result.stdout || "").trim();
  const lastLines = output
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
    .slice(-5)
    .join(" / ");
  return lastLines ? `${label} gate ${state}: ${lastLines}` : `${label} gate ${state}.`;
}

function handoffBundleSummary(status: ProjectStatusResponse) {
  const bundle = status.handoff_bundle;
  if (!bundle?.available) {
    return "Handoff bundle generation finished, but no manifest was found.";
  }
  const missing = bundle.missing_count ? `; ${bundle.missing_count} optional file(s) missing` : "";
  const shareState = bundle.safe_to_share
    ? "share check passed"
    : `share check needs review (${bundle.share_check?.issue_count || 0} issue(s))`;
  return `Generated ${bundle.readme || "artifacts/handoff/latest/README.md"} with ${bundle.copied_count || 0} file(s)${missing}; ${shareState}.`;
}

function handoffVerifySummary(status: ProjectStatusResponse) {
  const result = status.handoff_bundle_verify;
  if (!result) {
    return "Handoff verification finished; no verifier result was returned.";
  }
  const files = `${result.checked_files || 0}/${result.expected_files || 0}`;
  if (result.ok) {
    return `Verification passed: ${files} files matched; share check ${result.share_ok ? "passed" : "not confirmed"}.`;
  }
  const failures = (result.failures || []).slice(0, 3).join(" / ");
  return failures ? `Verification failed: ${files} files checked; ${failures}` : `Verification failed: ${files} files checked.`;
}

function RunPlanSteps({
  commands,
}: {
  commands: NonNullable<NonNullable<ProjectStatusResponse["run_plan"]>["commands"]>;
}) {
  return (
    <div style={styles.runPlanPanel}>
      <div style={styles.panelHeaderCompact}>
        <div>
          <div style={styles.metricLabel}>Run Plan Steps</div>
          <div style={styles.panelMeta}>{commands.length} commands</div>
        </div>
      </div>
      <div style={styles.runPlanList}>
        {commands.map((item, index) => (
          <div key={item.id || `${item.title || "command"}-${index}`} style={styles.runPlanItem}>
            <div style={styles.runPlanStepHeader}>
              <span style={item.runnable_now ? styles.readyPill : styles.blockedPill}>
                {item.runnable_now ? "READY" : "WAIT"}
              </span>
              <div style={styles.runPlanStepTitle}>
                {index + 1}. {item.title || item.id || "Command"}
              </div>
            </div>
            {item.purpose && <div style={styles.panelMeta}>{item.purpose}</div>}
            {item.command && <code style={styles.commandCode}>{item.command}</code>}
          </div>
        ))}
      </div>
    </div>
  );
}

function OperatorStatusPanel({ status }: { status: MainlineOperatorStatus }) {
  const gates = status.gates || {};
  const provider = status.provider?.runtime_provider || {};
  const report = status.report || {};
  const index = status.report_index || {};
  const strategy = status.strategy || {};
  const ready = Boolean(status.ready_for_real_baseline_preflight);
  const tone = ready ? decisionStatusTone("ready_for_human_decision") : decisionStatusTone("blocked");
  const nextActions = status.next_actions || [];
  const warnings = status.warnings || [];

  return (
    <section style={{ ...styles.operatorPanel, borderColor: tone.border, background: tone.background }}>
      <div style={styles.decisionHeader}>
        <div>
          <div style={styles.eyebrow}>Mainline Status</div>
          <h3 style={styles.panelTitle}>{ready ? "真实 baseline 预检就绪" : "真实 baseline 预检未就绪"}</h3>
          <div style={styles.panelMeta}>
            {status.generated_at ? `生成于 ${formatDateTime(status.generated_at)} · ` : ""}
            provider.name || "no provider"
          </div>
        </div>
        <span style={{ ...styles.decisionBadge, color: tone.text, borderColor: tone.border, background: tone.badge }}>
          {ready ? "READY" : "BLOCKED"}
        </span>
      </div>

      <div style={styles.operatorGrid}>
        <StatusTile
          label="Provider"
          value={`${provider.name || "-"} / ${provider.default_model || "-"}`}
          detail={`${provider.provider_type || "-"} · key=${provider.key_status || "-"} · smoke=${String(Boolean(provider.is_smoke))}`}
          ok={Boolean(gates.real_provider_ready)}
        />
        <StatusTile
          label="Canary"
          value={gates.canary_collected ? "已采集" : "未采集"}
          detail={`${index.canary_run_count || 0} archived canary runs`}
          ok={Boolean(gates.canary_collected)}
        />
        <StatusTile
          label="Baseline"
          value={gates.baseline_collected ? "已采集" : "未采集"}
          detail={`${index.baseline_run_count || 0} archived baseline runs`}
          ok={Boolean(gates.baseline_collected)}
        />
        <StatusTile
          label="Latest Report"
          value={report.status || "-"}
          detail={`${report.comparison_eligible_games || 0}/${report.completed_game_count || 0}/${report.required_completed_games || 0} eligible/completed/required`}
          ok={Boolean(gates.latest_report_ready_for_comparison)}
        />
        <StatusTile
          label="Strategy"
          value={strategy.strategy_version || "-"}
          detail={`${strategy.prompt_version || "-"} · ${strategy.memory_mode || "-"}`}
          ok={Boolean(strategy.strategy_version)}
        />
      </div>

      {(warnings.length > 0 || nextActions.length > 0) && (
        <div style={styles.decisionLists}>
          <DecisionList title="Warnings" items={warnings} tone="#f2bf6d" />
          <DecisionList title="Next Actions" items={nextActions} tone="#d8c7ff" />
        </div>
      )}
    </section>
  );
}

function StatusTile({
  label,
  value,
  detail,
  ok,
}: {
  label: string;
  value: string;
  detail: string;
  ok: boolean;
}) {
  const color = ok ? "#73d0c1" : "#ffd0c6";
  return (
    <div style={styles.operatorTile}>
      <div style={styles.metricLabel}>{label}</div>
      <div style={{ ...styles.decisionTitle, color }}>{value}</div>
      <div style={styles.panelMeta}>{detail}</div>
    </div>
  );
}

function ExperimentDecisionPanel({ decision }: { decision: ExperimentDecisionResponse }) {
  const summary = decision.decision || {};
  const gate = decision.gate || {};
  const baseline = gate.baseline;
  const candidate = gate.candidate;
  const failures = gate.failures || [];
  const warnings = gate.warnings || [];
  const nextActions = gate.next_actions || [];
  const status = summary.status || "unknown";
  const tone = decisionStatusTone(status);
  const deltas = decision.high_signal_deltas || {};

  return (
    <section style={{ ...styles.decisionPanel, borderColor: tone.border, background: tone.background }}>
      <div style={styles.decisionHeader}>
        <div>
          <div style={styles.eyebrow}>Experiment Decision</div>
          <h3 style={styles.panelTitle}>{decisionStatusLabel(status)}</h3>
          <div style={styles.panelMeta}>
            {decision.generated_at ? `生成于 ${formatDateTime(decision.generated_at)} · ` : ""}
            {decision.path}
          </div>
        </div>
        <span style={{ ...styles.decisionBadge, color: tone.text, borderColor: tone.border, background: tone.badge }}>
          {gate.ok ? "Gate PASS" : "Gate FAIL"}
        </span>
      </div>

      <div style={styles.decisionGrid}>
        <DecisionSide title="Baseline" side={baseline} />
        <DecisionSide title="Candidate" side={candidate} />
        <div style={styles.decisionItem}>
          <div style={styles.metricLabel}>Eligible Balance</div>
          <div style={styles.metricValueSmall}>{formatNumber(gate.eligible_balance, 2)}</div>
          <div style={styles.muted}>adoption gate balance</div>
        </div>
        <div style={styles.decisionItem}>
          <div style={styles.metricLabel}>Recommended Action</div>
          <div style={styles.decisionAction}>{summary.recommended_action || "-"}</div>
        </div>
      </div>

      {(failures.length > 0 || warnings.length > 0 || nextActions.length > 0) && (
        <div style={styles.decisionLists}>
          <DecisionList title="Failures" items={failures} tone="#ffd0c6" />
          <DecisionList title="Warnings" items={warnings} tone="#f2bf6d" />
          <DecisionList title="Next Actions" items={nextActions} tone="#d8c7ff" />
        </div>
      )}

      <div style={styles.deltaGrid}>
        <DeltaTable
          title="Key Metric Deltas"
          rows={(deltas.metrics || []).slice(0, 9).map((item) => ({
            label: metricLabel(item.metric),
            baseline: item.baseline,
            candidate: item.candidate,
            delta: item.delta,
            relative: item.relative_delta_percent,
            isRate: isRateMetric(item.metric),
          }))}
        />
        <DeltaTable
          title="Winner Deltas"
          rows={Object.entries(deltas.winner_counts || {}).map(([winner, item]) => ({
            label: winnerLabel(winner),
            baseline: item.baseline,
            candidate: item.candidate,
            delta: item.delta,
          }))}
        />
        <DeltaTable
          title="Role Diagnostic Deltas"
          rows={(deltas.role_diagnostics || []).slice(0, 8).map((item) => ({
            label: `${roleLabel(item.role)} · ${metricLabel(item.metric)}`,
            baseline: item.baseline,
            candidate: item.candidate,
            delta: item.delta,
            relative: item.relative_delta_percent,
            isRate: Boolean(item.is_rate),
          }))}
        />
      </div>
    </section>
  );
}

function DecisionHistoryPanel({ history }: { history: ExperimentDecisionHistoryResponse }) {
  const rows = history.decisions.slice(0, 5);
  return (
    <section style={styles.historyPanel}>
      <div style={styles.decisionHeader}>
        <div>
          <div style={styles.eyebrow}>Decision History</div>
          <h3 style={styles.panelTitle}>实验决策历史</h3>
          <div style={styles.panelMeta}>
            {history.decision_count} decisions · {history.path}
          </div>
        </div>
      </div>

      {rows.length === 0 ? (
        <div style={styles.emptyInline}>暂无历史决策</div>
      ) : (
        <div style={styles.deltaTableWrap}>
          <table style={styles.historyTable}>
            <thead>
              <tr>
                <th style={styles.deltaTh}>Generated</th>
                <th style={styles.deltaTh}>Pair</th>
                <th style={styles.deltaTh}>Status</th>
                <th style={styles.deltaTh}>Gate</th>
                <th style={styles.deltaTh}>Issues</th>
                <th style={styles.deltaTh}>Archive</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.decision_id}>
                  <td style={styles.deltaTd}>{formatDateTime(row.generated_at)}</td>
                  <td style={styles.deltaTd}>
                    {row.baseline_label || "baseline"} {"->"} {row.candidate_label || "candidate"}
                  </td>
                  <td style={{ ...styles.deltaTd, color: decisionStatusTone(row.status).text }}>
                    {decisionStatusLabel(row.status)}
                  </td>
                  <td style={styles.deltaTd}>{row.gate_ok ? "PASS" : "FAIL"}</td>
                  <td style={styles.deltaTd}>
                    {row.failure_count} fail / {row.warning_count} warn
                  </td>
                  <td style={styles.deltaTd}>{row.archive_dir || "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function DecisionSide({ title, side }: { title: string; side?: ExperimentDecisionSide }) {
  if (!side || typeof side !== "object") {
    return (
      <div style={styles.decisionItem}>
        <div style={styles.metricLabel}>{title}</div>
        <div style={styles.muted}>No report summary</div>
      </div>
    );
  }

  const providerNames = Array.isArray(side.provider_names) ? side.provider_names : [];
  const modelNames = Array.isArray(side.model_names) ? side.model_names : [];
  return (
    <div style={styles.decisionItem}>
      <div style={styles.metricLabel}>{title}</div>
      <div style={styles.decisionTitle}>{side.label || "-"}</div>
      <div style={styles.panelMeta}>
        {side.status || "-"} · {side.comparison_eligible_games ?? 0}/{side.completed_game_count ?? 0}/{side.game_count ?? 0} eligible/completed/games
      </div>
      <div style={styles.panelMeta}>
        {side.template_id || "-"} · smoke={String(Boolean(side.is_smoke))}
      </div>
      <div style={styles.panelMeta}>
        {providerNames.join(", ") || "-"} / {modelNames.join(", ") || "-"}
      </div>
    </div>
  );
}

function DecisionList({ title, items, tone }: { title: string; items: string[]; tone: string }) {
  if (items.length === 0) {
    return null;
  }
  return (
    <div>
      <div style={{ ...styles.metricLabel, color: tone }}>{title}</div>
      <ul style={styles.decisionList}>
        {items.slice(0, 4).map((item) => (
          <li key={item}>{item}</li>
        ))}
        {items.length > 4 && <li>{items.length - 4} more...</li>}
      </ul>
    </div>
  );
}

function DeltaTable({
  title,
  rows,
}: {
  title: string;
  rows: Array<{ label: string; baseline: number; candidate: number; delta: number; relative?: number; isRate?: boolean }>;
}) {
  return (
    <div style={styles.deltaTablePanel}>
      <div style={styles.metricLabel}>{title}</div>
      {rows.length === 0 ? (
        <div style={styles.muted}>No delta data</div>
      ) : (
        <div style={styles.deltaTableWrap}>
          <table style={styles.deltaTable}>
            <thead>
              <tr>
                <th style={styles.deltaTh}>Metric</th>
                <th style={styles.deltaTh}>Base</th>
                <th style={styles.deltaTh}>Cand</th>
                <th style={styles.deltaTh}>Delta</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.label}>
                  <td style={styles.deltaTd}>{row.label}</td>
                  <td style={styles.deltaTd}>{formatDeltaValue(row.baseline, row.isRate)}</td>
                  <td style={styles.deltaTd}>{formatDeltaValue(row.candidate, row.isRate)}</td>
                  <td style={{ ...styles.deltaTd, color: deltaColor(row.delta) }}>
                    {formatSignedDelta(row.delta, row.isRate)}
                    {typeof row.relative === "number" && Number.isFinite(row.relative) ? (
                      <span style={styles.deltaRelative}> {formatSignedDelta(row.relative, true)}</span>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function FilterSelect({
  label,
  value,
  values,
  onChange,
  renderValue,
}: {
  label: string;
  value: string;
  values: string[];
  onChange: (value: string) => void;
  renderValue?: (value: string) => string;
}) {
  return (
    <label style={styles.field}>
      <span style={styles.label}>{label}</span>
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">全部</option>
        {values.map((item) => (
          <option key={item} value={item}>
            {renderValue ? renderValue(item) : item}
          </option>
        ))}
      </select>
    </label>
  );
}

function MetricCard({ label, value, detail, tone = "#edf2ef" }: { label: string; value: string; detail: string; tone?: string }) {
  return (
    <div style={styles.metricCard}>
      <div style={styles.metricLabel}>{label}</div>
      <div style={{ ...styles.metricValue, color: tone }}>{value}</div>
      <div style={styles.muted}>{detail}</div>
    </div>
  );
}

function WinnerBreakdown({ winnerCounts }: { winnerCounts: Record<string, number> }) {
  const entries = Object.entries(winnerCounts);
  if (entries.length === 0) {
    return <div style={styles.muted}>暂无胜负分布</div>;
  }
  return (
    <div style={styles.winnerRow}>
      {entries.map(([winner, count]) => (
        <span key={winner} style={styles.compactPill}>
          {winnerLabel(winner)} {count}
        </span>
      ))}
    </div>
  );
}

function AnnotationBadge({ annotation }: { annotation?: ReviewAnnotation }) {
  if (!annotation) {
    return <span style={styles.muted}>未批注</span>;
  }
  const tone = annotation.severity === "high" || annotation.status === "needs_fix" ? "#ffd0c6" : "#d8c7ff";
  return (
    <span style={{ ...styles.annotationPill, color: tone }}>
      {reviewStatusLabel(annotation.status)} · {reviewSeverityLabel(annotation.severity)}
    </span>
  );
}

function GameDetail({
  game,
  annotation,
  saving,
  onSave,
  onDelete,
}: {
  game: ReviewGame;
  annotation?: ReviewAnnotation;
  saving: boolean;
  onSave: (payload: ReviewAnnotationPayload) => void;
  onDelete: () => void;
}) {
  const eventGroups = useMemo(() => groupEvents(game.events), [game.events]);
  const keyMoments = useMemo(() => game.key_moments?.length ? game.key_moments : buildFallbackKeyMoments(game.events), [game.events, game.key_moments]);

  return (
    <div style={styles.detailContent}>
      <div style={styles.detailHeader}>
        <div>
          <h3 style={styles.panelTitle}>{game.game_id}</h3>
          <div style={styles.panelMeta}>
            {game.game_family} · {game.player_count} 人 · {game.rounds} 轮 · {winnerLabel(game.winner)}
          </div>
          <div style={styles.panelMeta}>
            {game.comparison_eligible ? "可用于比较" : "暂缓比较"} · priority {game.review_priority || "low"}
            {game.review_reasons?.length ? ` · ${game.review_reasons.join(", ")}` : ""}
          </div>
        </div>
        {game.flags.length > 0 && <span style={styles.flagPill}>{game.flags.join(", ")}</span>}
      </div>

      <AnnotationPanel annotation={annotation} saving={saving} onSave={onSave} onDelete={onDelete} />

      <KeyMomentTimeline moments={keyMoments} />

      <div style={styles.playerGrid}>
        {game.players.map((player) => (
          <div key={`${game.game_id}-${player.name}`} style={styles.playerItem}>
            <div style={styles.playerName}>{player.name}</div>
            <div style={styles.muted}>
              {player.role || "unknown"} · {player.faction || "unknown"} · {player.status || "unknown"}
            </div>
          </div>
        ))}
      </div>

      <div style={styles.eventScroll}>
        {eventGroups.map((group) => (
          <div key={group.key} style={styles.eventGroup}>
            <div style={styles.groupTitle}>{group.key}</div>
            {group.events.map((event) => (
              <EventRow key={`${game.game_id}-${event.index}`} event={event} />
            ))}
          </div>
        ))}
      </div>
    </div>
  );
}

function AnnotationPanel({
  annotation,
  saving,
  onSave,
  onDelete,
}: {
  annotation?: ReviewAnnotation;
  saving: boolean;
  onSave: (payload: ReviewAnnotationPayload) => void;
  onDelete: () => void;
}) {
  const [status, setStatus] = useState<ReviewStatus>(annotation?.status || "reviewed");
  const [severity, setSeverity] = useState<ReviewSeverity>(annotation?.severity || "none");
  const [reviewer, setReviewer] = useState(annotation?.reviewer || "");
  const [tagsText, setTagsText] = useState(annotation?.tags.join(", ") || "");
  const [note, setNote] = useState(annotation?.note || "");

  useEffect(() => {
    setStatus(annotation?.status || "reviewed");
    setSeverity(annotation?.severity || "none");
    setReviewer(annotation?.reviewer || "");
    setTagsText(annotation?.tags.join(", ") || "");
    setNote(annotation?.note || "");
  }, [annotation?.source_id, annotation?.game_id, annotation?.updated_at]);

  function buildPayload(): ReviewAnnotationPayload {
    return {
      status,
      severity,
      reviewer,
      tags: tagsText
        .split(",")
        .map((tag) => tag.trim())
        .filter(Boolean),
      note,
    };
  }

  return (
    <div style={styles.annotationPanel}>
      <div style={styles.annotationHeader}>
        <div>
          <h3 style={styles.panelTitle}>人工复盘结论</h3>
          <div style={styles.panelMeta}>
            {annotation ? `更新于 ${formatDateTime(annotation.updated_at)}` : "尚未保存批注"}
          </div>
        </div>
        {annotation && <AnnotationBadge annotation={annotation} />}
      </div>

      <div style={styles.annotationGrid}>
        <label style={styles.field}>
          <span style={styles.label}>状态</span>
          <select value={status} onChange={(event) => setStatus(event.target.value as ReviewStatus)}>
            {REVIEW_STATUS_VALUES.map((value) => (
              <option key={value} value={value}>
                {reviewStatusLabel(value)}
              </option>
            ))}
          </select>
        </label>
        <label style={styles.field}>
          <span style={styles.label}>风险</span>
          <select value={severity} onChange={(event) => setSeverity(event.target.value as ReviewSeverity)}>
            {REVIEW_SEVERITY_VALUES.map((value) => (
              <option key={value} value={value}>
                {reviewSeverityLabel(value)}
              </option>
            ))}
          </select>
        </label>
        <label style={styles.field}>
          <span style={styles.label}>复盘人</span>
          <input value={reviewer} onChange={(event) => setReviewer(event.target.value)} placeholder="name / team" />
        </label>
        <label style={styles.field}>
          <span style={styles.label}>标签</span>
          <input value={tagsText} onChange={(event) => setTagsText(event.target.value)} placeholder="claim, vote, memory" />
        </label>
      </div>

      <label style={styles.field}>
        <span style={styles.label}>备注</span>
        <textarea
          value={note}
          onChange={(event) => setNote(event.target.value)}
          placeholder="记录关键问题、可复用结论或下一步修正建议"
          rows={4}
          style={styles.annotationTextArea}
        />
      </label>

      <div style={styles.annotationActions}>
        <button type="button" style={styles.primaryButton} disabled={saving} onClick={() => onSave(buildPayload())}>
          {saving ? "保存中..." : "保存批注"}
        </button>
        {annotation && (
          <button type="button" style={styles.dangerButton} disabled={saving} onClick={onDelete}>
            删除批注
          </button>
        )}
      </div>
    </div>
  );
}

function KeyMomentTimeline({ moments }: { moments: ReviewKeyMoment[] }) {
  if (moments.length === 0) {
    return (
      <section style={styles.timelinePanel}>
        <h3 style={styles.panelTitle}>关键时间线</h3>
        <div style={styles.emptyInline}>暂无可提取的关键事件</div>
      </section>
    );
  }

  return (
    <section style={styles.timelinePanel}>
      <div style={styles.timelineHeader}>
        <div>
          <h3 style={styles.panelTitle}>关键时间线</h3>
          <div style={styles.panelMeta}>{moments.length} 个关键节点</div>
        </div>
        <div style={styles.timelineLegend}>
          <span style={styles.legendHigh}>高</span>
          <span style={styles.legendMedium}>中</span>
          <span style={styles.legendLow}>低</span>
        </div>
      </div>

      <div style={styles.timelineList}>
        {moments.map((moment) => (
          <div key={`${moment.event_index}-${moment.type}-${moment.actor}`} style={styles.timelineItem}>
            <div style={importanceDotStyle(moment.importance)} />
            <div style={styles.timelineBody}>
              <div style={styles.timelineMeta}>
                <span>#{moment.event_index}</span>
                <span>R{moment.round || 0}</span>
                <span>{moment.phase || "phase"}</span>
                <span>{moment.label || moment.type}</span>
              </div>
              <div style={styles.timelineTitle}>
                {moment.actor || "system"}
                {moment.target ? ` -> ${moment.target}` : ""}
              </div>
              <div style={styles.timelineSummary}>{moment.summary || "-"}</div>
              {moment.private_thought && <div style={styles.privateThought}>{moment.private_thought}</div>}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

function EventRow({ event }: { event: ReviewEvent }) {
  const text = event.text || event.private_thought || "-";
  return (
    <div style={styles.eventRow}>
      <div style={styles.eventMeta}>
        <span>{event.index}</span>
        <span>{event.type || "event"}</span>
        <span>{event.visibility || "public"}</span>
      </div>
      <div style={styles.eventBody}>
        <div style={styles.eventActor}>
          {event.actor || "system"}
          {event.target ? ` -> ${event.target}` : ""}
        </div>
        <div style={styles.eventText}>{text}</div>
        {event.text && event.private_thought && <div style={styles.privateThought}>{event.private_thought}</div>}
      </div>
    </div>
  );
}

function groupEvents(events: ReviewEvent[]) {
  const groups: Array<{ key: string; events: ReviewEvent[] }> = [];
  for (const event of events) {
    const key = `R${event.round || 0} · ${event.phase || "phase"}`;
    const last = groups[groups.length - 1];
    if (last?.key === key) {
      last.events.push(event);
    } else {
      groups.push({ key, events: [event] });
    }
  }
  return groups;
}

function buildFallbackKeyMoments(events: ReviewEvent[]): ReviewKeyMoment[] {
  const limits: Record<string, number> = {
    speech: 8,
    message: 8,
    private_action: 6,
    wolf_chat: 6,
  };
  const counts: Record<string, number> = {};
  const selectable = new Set([
    "night_kill",
    "day_elimination",
    "hunter_revenge",
    "vote",
    "wolf_chat",
    "private_action",
    "speech",
    "message",
  ]);

  const moments = events.flatMap((event) => {
    if (!selectable.has(event.type)) {
      return [];
    }
    if (limits[event.type] !== undefined) {
      counts[event.type] = (counts[event.type] || 0) + 1;
      if (counts[event.type] > limits[event.type]) {
        return [];
      }
    }
    return [
      {
        event_index: event.index,
        round: event.round,
        phase: event.phase,
        type: event.type,
        label: keyMomentLabel(event.type),
        importance: keyMomentImportance(event.type),
        visibility: event.visibility,
        actor: event.actor,
        target: event.target,
        summary: event.type === "vote" ? `${event.actor || "unknown"} voted ${event.target || "unknown"}` : event.text || event.private_thought || keyMomentLabel(event.type),
        private_thought: event.private_thought,
      },
    ];
  });
  return moments.slice(0, 24);
}

function keyMomentLabel(type: string) {
  return {
    night_kill: "夜间击杀",
    day_elimination: "白天放逐",
    hunter_revenge: "猎人开枪",
    vote: "投票",
    wolf_chat: "狼人夜聊",
    private_action: "夜间行动",
    speech: "公开发言",
    message: "讨论推理",
  }[type] || type || "事件";
}

function keyMomentImportance(type: string): ReviewKeyMoment["importance"] {
  if (["night_kill", "day_elimination", "hunter_revenge", "vote"].includes(type)) {
    return "high";
  }
  if (["wolf_chat", "private_action"].includes(type)) {
    return "medium";
  }
  return "low";
}

function importanceDotStyle(importance: string): CSSProperties {
  const color = importance === "high" ? "#ff8f72" : importance === "medium" ? "#f2bf6d" : "#73d0c1";
  return {
    ...styles.timelineDot,
    background: color,
    boxShadow: `0 0 0 4px ${color}22`,
  };
}

function annotationKey(sourceId: string, gameId: string) {
  return `${sourceId}::${gameId}`;
}

function annotationMap(items: ReviewAnnotation[]) {
  return items.reduce<Record<string, ReviewAnnotation>>((acc, item) => {
    acc[annotationKey(item.source_id, item.game_id)] = item;
    return acc;
  }, {});
}

function reviewStatusLabel(value: string) {
  return REVIEW_STATUS_LABELS[value as ReviewStatus | "none"] || value || "未知";
}

function reviewSeverityLabel(value: string) {
  return REVIEW_SEVERITY_LABELS[value as ReviewSeverity] || value || "未知";
}

function winnerLabel(value: string) {
  return WINNER_LABELS[value] || value || "未知";
}

function roleLabel(value: string) {
  return {
    seer: "预言家",
    witch: "女巫",
    hunter: "猎人",
    werewolf: "狼人",
    villager: "村民",
  }[value] || value || "角色";
}

function metricLabel(value: string) {
  return {
    comparison_eligible_games: "可比较样本",
    high_priority_review_games: "高优先复盘",
    avg_rounds: "平均轮数",
    avg_speeches_per_game: "每局发言",
    avg_public_speech_chars: "发言字符",
    avg_vote_participation_rate: "投票参与",
    avg_wolf_chat_participation_rate: "狼人夜聊",
    avg_public_speech_chars_per_1k_tokens: "发言/1k tokens",
    avg_llm_tokens_per_public_speech_char: "tokens/发言字符",
    games: "样本数",
    check_count: "验人次数",
    wolf_hit_count: "验中狼",
    wolf_hit_rate: "验中狼率",
    known_good_count: "验出好人",
    night_action_count: "夜间动作",
    poison_used_count: "用毒",
    no_poison_count: "不用毒",
    save_used_count: "用解药",
    death_count: "死亡",
    shot_count: "开枪",
    wolf_shot_count: "命中狼",
    wolf_shot_rate: "命中狼率",
  }[value] || value || "指标";
}

function isRateMetric(value: string) {
  return value.endsWith("_rate") || value.includes("participation_rate");
}

function formatDeltaValue(value: unknown, isRate = false) {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    return "-";
  }
  const formatted = Number.isInteger(value) ? String(value) : value.toFixed(2);
  return isRate ? `${formatted}%` : formatted;
}

function formatSignedDelta(value: unknown, isRate = false) {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    return "-";
  }
  const prefix = value > 0 ? "+" : "";
  return `${prefix}${formatDeltaValue(value, isRate)}`;
}

function deltaColor(value: unknown) {
  if (typeof value !== "number" || !Number.isFinite(value) || value === 0) {
    return "var(--text-muted)";
  }
  return value > 0 ? "#73d0c1" : "#ffd0c6";
}

function decisionStatusLabel(value: string) {
  return {
    blocked: "阻塞：不可采纳",
    review_required: "需要人工复盘",
    ready_for_human_decision: "可进入人工决策",
  }[value] || value || "未知决策状态";
}

function projectPhaseLabel(value: string) {
  return {
    configure_real_provider: "阶段：配置真实 Provider",
    run_real_canary: "阶段：运行真实 Canary",
    collect_real_baseline: "阶段：采集真实 Baseline",
    validate_real_baseline: "阶段：验证真实 Baseline",
    ready_for_candidate_ab: "阶段：候选 A/B 决策",
  }[value] || value || "阶段：未知";
}

function runPlanStatusLabel(value: string) {
  return {
    active_batch: "批次运行中",
    refresh_latest_report: "刷新报告",
    configure_real_provider: "配置 Provider",
    start_backend: "启动服务",
    run_real_canary: "运行 Canary",
    fix_real_canary: "修复 Canary",
    run_real_baseline: "运行 Baseline",
    fix_real_baseline: "修复 Baseline",
    refresh_or_extend_baseline: "刷新 Baseline",
    ready_for_candidate_ab: "可做 A/B",
  }[value] || value || "未生成";
}

function decisionStatusTone(value: string) {
  if (value === "blocked") {
    return {
      text: "#ffd0c6",
      border: "rgba(255, 143, 114, 0.34)",
      badge: "rgba(255, 143, 114, 0.13)",
      background: "rgba(255, 143, 114, 0.055)",
    };
  }
  if (value === "review_required") {
    return {
      text: "#f2bf6d",
      border: "rgba(242, 191, 109, 0.34)",
      badge: "rgba(242, 191, 109, 0.13)",
      background: "rgba(242, 191, 109, 0.055)",
    };
  }
  return {
    text: "#73d0c1",
    border: "rgba(115, 208, 193, 0.34)",
    badge: "rgba(115, 208, 193, 0.13)",
    background: "rgba(115, 208, 193, 0.055)",
  };
}

function formatNumber(value: unknown, digits = 1) {
  return typeof value === "number" && Number.isFinite(value) ? value.toFixed(digits) : "-";
}

function formatPercent(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? `${value.toFixed(1)}%` : "-";
}

function formatLatency(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) && value > 0 ? `${Math.round(value)} ms` : "-";
}

function formatCost(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? `$${value.toFixed(4)}` : "-";
}

function formatDateTime(value: string) {
  if (!value) {
    return "-";
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return date.toLocaleString("zh-CN", {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

const styles: Record<string, CSSProperties> = {
  page: {
    display: "grid",
    gap: 16,
    width: "100%",
    minWidth: 0,
    maxWidth: 1440,
    margin: "0 auto",
    padding: "28px 24px",
  },
  headerPanel: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 280px), 1fr))",
    gap: 16,
    alignItems: "end",
    padding: 18,
    border: "1px solid var(--panel-border)",
    borderRadius: 8,
    background: "var(--panel)",
    width: "100%",
    minWidth: 0,
  },
  headerActions: {
    display: "grid",
    gap: 10,
  },
  eyebrow: {
    color: "#f2bf6d",
    fontSize: 12,
    fontWeight: 800,
    letterSpacing: 0,
  },
  title: {
    margin: "6px 0 4px",
    color: "var(--text-main)",
    fontSize: 26,
    lineHeight: 1.15,
  },
  subtitle: {
    color: "var(--text-muted)",
    fontSize: 13,
    overflowWrap: "anywhere",
  },
  errorBanner: {
    padding: "12px 14px",
    color: "#ffd0c6",
    border: "1px solid rgba(255, 143, 114, 0.32)",
    borderRadius: 8,
    background: "rgba(255, 143, 114, 0.08)",
  },
  decisionPanel: {
    display: "grid",
    gap: 14,
    padding: 16,
    border: "1px solid var(--panel-border)",
    borderRadius: 8,
    width: "100%",
    minWidth: 0,
  },
  projectStatusPanel: {
    display: "grid",
    gap: 14,
    padding: 16,
    border: "1px solid var(--panel-border)",
    borderRadius: 8,
    width: "100%",
    minWidth: 0,
  },
  operatorPanel: {
    display: "grid",
    gap: 14,
    padding: 16,
    border: "1px solid var(--panel-border)",
    borderRadius: 8,
    width: "100%",
    minWidth: 0,
  },
  operatorGrid: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 190px), 1fr))",
    gap: 10,
  },
  operatorTile: {
    minWidth: 0,
    padding: 12,
    border: "1px solid rgba(255, 255, 255, 0.08)",
    borderRadius: 8,
    background: "rgba(255, 255, 255, 0.035)",
  },
  providerSetupPanel: {
    display: "grid",
    gap: 10,
    padding: 12,
    border: "1px solid rgba(255, 255, 255, 0.08)",
    borderRadius: 8,
    background: "rgba(0, 0, 0, 0.12)",
    minWidth: 0,
  },
  providerSetupGrid: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 210px), 1fr))",
    gap: 10,
    minWidth: 0,
  },
  commandLine: {
    display: "grid",
    gap: 6,
    padding: 12,
    border: "1px solid rgba(255, 255, 255, 0.08)",
    borderRadius: 8,
    background: "rgba(255, 255, 255, 0.035)",
    minWidth: 0,
  },
  commandCode: {
    color: "var(--text-main)",
    fontSize: 12,
    lineHeight: 1.45,
    whiteSpace: "pre-wrap",
    overflowWrap: "anywhere",
  },
  runPlanPanel: {
    display: "grid",
    gap: 10,
    padding: 12,
    border: "1px solid rgba(255, 255, 255, 0.08)",
    borderRadius: 8,
    background: "rgba(0, 0, 0, 0.12)",
    minWidth: 0,
  },
  panelHeaderCompact: {
    display: "flex",
    justifyContent: "space-between",
    gap: 12,
    alignItems: "center",
    minWidth: 0,
  },
  runPlanList: {
    display: "grid",
    gap: 8,
    maxHeight: 520,
    overflow: "auto",
    paddingRight: 2,
  },
  runPlanItem: {
    display: "grid",
    gap: 6,
    minWidth: 0,
    padding: 10,
    border: "1px solid rgba(255, 255, 255, 0.07)",
    borderRadius: 8,
    background: "rgba(255, 255, 255, 0.035)",
  },
  runPlanStepHeader: {
    display: "flex",
    gap: 8,
    alignItems: "center",
    minWidth: 0,
  },
  runPlanStepTitle: {
    minWidth: 0,
    color: "var(--text-main)",
    fontSize: 13,
    fontWeight: 800,
    overflowWrap: "anywhere",
  },
  readyPill: {
    display: "inline-flex",
    alignItems: "center",
    minHeight: 22,
    padding: "0 8px",
    border: "1px solid rgba(115, 208, 193, 0.34)",
    borderRadius: 999,
    color: "#73d0c1",
    background: "rgba(115, 208, 193, 0.1)",
    fontSize: 11,
    fontWeight: 800,
    whiteSpace: "nowrap",
  },
  blockedPill: {
    display: "inline-flex",
    alignItems: "center",
    minHeight: 22,
    padding: "0 8px",
    border: "1px solid rgba(242, 191, 109, 0.32)",
    borderRadius: 999,
    color: "#f2bf6d",
    background: "rgba(242, 191, 109, 0.1)",
    fontSize: 11,
    fontWeight: 800,
    whiteSpace: "nowrap",
  },
  historyPanel: {
    display: "grid",
    gap: 12,
    padding: 16,
    border: "1px solid var(--panel-border)",
    borderRadius: 8,
    background: "var(--panel)",
    width: "100%",
    minWidth: 0,
  },
  decisionHeader: {
    display: "flex",
    flexWrap: "wrap",
    justifyContent: "space-between",
    gap: 12,
    alignItems: "flex-start",
    minWidth: 0,
  },
  headerButtonGroup: {
    display: "flex",
    flexWrap: "wrap",
    justifyContent: "flex-end",
    gap: 8,
    alignItems: "center",
    minWidth: 0,
  },
  compactButton: {
    minHeight: 32,
    padding: "0 10px",
    border: "1px solid rgba(255, 255, 255, 0.12)",
    borderRadius: 8,
    background: "rgba(255, 255, 255, 0.06)",
    color: "var(--text-main)",
    cursor: "pointer",
    fontSize: 12,
    fontWeight: 800,
    whiteSpace: "nowrap",
  },
  primaryCompactButton: {
    minHeight: 32,
    padding: "0 10px",
    border: "1px solid rgba(115, 208, 193, 0.42)",
    borderRadius: 8,
    background: "rgba(115, 208, 193, 0.14)",
    color: "#d9fff7",
    cursor: "pointer",
    fontSize: 12,
    fontWeight: 800,
    whiteSpace: "nowrap",
  },
  decisionBadge: {
    display: "inline-flex",
    alignItems: "center",
    minHeight: 32,
    padding: "0 10px",
    border: "1px solid",
    borderRadius: 999,
    fontSize: 12,
    fontWeight: 800,
    whiteSpace: "nowrap",
  },
  decisionGrid: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 220px), 1fr))",
    gap: 10,
    minWidth: 0,
  },
  decisionItem: {
    minWidth: 0,
    padding: 12,
    border: "1px solid rgba(255, 255, 255, 0.08)",
    borderRadius: 8,
    background: "rgba(255, 255, 255, 0.035)",
  },
  decisionTitle: {
    marginTop: 4,
    color: "var(--text-main)",
    fontSize: 15,
    fontWeight: 800,
    overflowWrap: "anywhere",
  },
  metricValueSmall: {
    marginTop: 4,
    color: "var(--text-main)",
    fontSize: 22,
    fontWeight: 800,
    lineHeight: 1.1,
  },
  decisionAction: {
    marginTop: 4,
    color: "var(--text-main)",
    fontSize: 13,
    lineHeight: 1.45,
  },
  decisionLists: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 240px), 1fr))",
    gap: 12,
    minWidth: 0,
  },
  decisionList: {
    margin: "6px 0 0",
    paddingLeft: 18,
    color: "var(--text-main)",
    fontSize: 12,
    lineHeight: 1.45,
  },
  deltaGrid: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 280px), 1fr))",
    gap: 12,
    minWidth: 0,
  },
  deltaTablePanel: {
    minWidth: 0,
    padding: 12,
    border: "1px solid rgba(255, 255, 255, 0.08)",
    borderRadius: 8,
    background: "rgba(0, 0, 0, 0.12)",
  },
  deltaTableWrap: {
    marginTop: 8,
    maxWidth: "100%",
    overflowX: "auto",
  },
  deltaTable: {
    width: "100%",
    minWidth: "100%",
    borderCollapse: "collapse",
    tableLayout: "fixed",
    fontSize: 12,
  },
  historyTable: {
    width: "100%",
    minWidth: "100%",
    borderCollapse: "collapse",
    tableLayout: "fixed",
    fontSize: 12,
  },
  deltaTh: {
    padding: "6px 8px",
    color: "var(--text-muted)",
    textAlign: "left",
    borderBottom: "1px solid rgba(255, 255, 255, 0.08)",
    whiteSpace: "normal",
    overflowWrap: "anywhere",
  },
  deltaTd: {
    padding: "7px 8px",
    color: "var(--text-main)",
    borderBottom: "1px solid rgba(255, 255, 255, 0.05)",
    whiteSpace: "normal",
    overflowWrap: "anywhere",
  },
  deltaRelative: {
    color: "var(--text-muted)",
    fontSize: 11,
  },
  emptyState: {
    padding: 28,
    color: "var(--text-muted)",
    textAlign: "center",
    border: "1px solid var(--panel-border)",
    borderRadius: 8,
    background: "var(--panel)",
  },
  metricsGrid: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 160px), 1fr))",
    gap: 12,
    width: "100%",
    minWidth: 0,
  },
  metricCard: {
    padding: 14,
    border: "1px solid var(--panel-border)",
    borderRadius: 8,
    background: "var(--panel)",
    minWidth: 0,
  },
  metricLabel: {
    color: "var(--text-muted)",
    fontSize: 12,
  },
  metricValue: {
    marginTop: 4,
    fontSize: 26,
    fontWeight: 800,
    lineHeight: 1.1,
  },
  filterPanel: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 132px), 1fr))",
    gap: 10,
    alignItems: "end",
    padding: 14,
    border: "1px solid var(--panel-border)",
    borderRadius: 8,
    background: "var(--panel)",
    width: "100%",
    minWidth: 0,
  },
  field: {
    display: "grid",
    gap: 6,
    minWidth: 0,
  },
  label: {
    color: "var(--text-muted)",
    fontSize: 12,
  },
  toggle: {
    height: 46,
    padding: "0 12px",
    border: "1px solid var(--panel-border)",
    borderRadius: 8,
    background: "rgba(255, 255, 255, 0.04)",
    color: "var(--text-main)",
    cursor: "pointer",
    whiteSpace: "nowrap",
  },
  activeToggle: {
    height: 46,
    padding: "0 12px",
    border: "1px solid rgba(255, 143, 114, 0.44)",
    borderRadius: 8,
    background: "rgba(255, 143, 114, 0.16)",
    color: "#ffd0c6",
    cursor: "pointer",
    whiteSpace: "nowrap",
  },
  secondaryButton: {
    height: 46,
    padding: "0 12px",
    border: "1px solid var(--panel-border)",
    borderRadius: 8,
    background: "rgba(255, 255, 255, 0.06)",
    color: "var(--text-main)",
    cursor: "pointer",
    whiteSpace: "nowrap",
  },
  mainGrid: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 420px), 1fr))",
    gap: 16,
    alignItems: "start",
    width: "100%",
    minWidth: 0,
  },
  gameListPanel: {
    border: "1px solid var(--panel-border)",
    borderRadius: 8,
    background: "var(--panel)",
    minWidth: 0,
    overflow: "hidden",
  },
  detailPanel: {
    border: "1px solid var(--panel-border)",
    borderRadius: 8,
    background: "var(--panel)",
    minWidth: 0,
    overflow: "hidden",
  },
  panelHeader: {
    display: "flex",
    justifyContent: "space-between",
    gap: 12,
    alignItems: "flex-start",
    padding: 14,
    borderBottom: "1px solid var(--panel-border)",
    minWidth: 0,
  },
  panelTitle: {
    margin: 0,
    color: "var(--text-main)",
    fontSize: 16,
    lineHeight: 1.25,
  },
  panelMeta: {
    marginTop: 4,
    color: "var(--text-muted)",
    fontSize: 12,
    overflowWrap: "anywhere",
  },
  winnerRow: {
    display: "flex",
    flexWrap: "wrap",
    justifyContent: "flex-end",
    gap: 6,
  },
  compactPill: {
    padding: "4px 8px",
    border: "1px solid var(--panel-border)",
    borderRadius: 999,
    color: "var(--text-muted)",
    fontSize: 12,
    whiteSpace: "nowrap",
  },
  tableWrap: {
    maxHeight: 640,
    overflow: "auto",
  },
  table: {
    width: "100%",
    borderCollapse: "collapse",
    tableLayout: "fixed",
    fontSize: 13,
  },
  th: {
    position: "sticky",
    top: 0,
    zIndex: 1,
    padding: "10px 12px",
    textAlign: "left",
    color: "var(--text-muted)",
    background: "var(--panel-strong)",
    borderBottom: "1px solid var(--panel-border)",
    overflowWrap: "anywhere",
  },
  row: {
    cursor: "pointer",
    borderBottom: "1px solid rgba(255, 255, 255, 0.05)",
  },
  activeRow: {
    cursor: "pointer",
    borderBottom: "1px solid rgba(255, 255, 255, 0.05)",
    background: "rgba(115, 208, 193, 0.09)",
  },
  td: {
    padding: "11px 12px",
    verticalAlign: "top",
    color: "var(--text-main)",
    overflowWrap: "anywhere",
  },
  gameId: {
    fontFamily: "ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace",
    color: "var(--text-main)",
    overflowWrap: "anywhere",
  },
  muted: {
    color: "var(--text-muted)",
    fontSize: 12,
    overflowWrap: "anywhere",
  },
  flagPill: {
    display: "inline-flex",
    padding: "4px 8px",
    borderRadius: 999,
    color: "#ffd0c6",
    background: "rgba(255, 143, 114, 0.13)",
    border: "1px solid rgba(255, 143, 114, 0.28)",
    fontSize: 12,
  },
  annotationPill: {
    display: "inline-flex",
    padding: "4px 8px",
    borderRadius: 999,
    background: "rgba(216, 199, 255, 0.11)",
    border: "1px solid rgba(216, 199, 255, 0.24)",
    fontSize: 12,
    whiteSpace: "nowrap",
  },
  detailContent: {
    display: "grid",
    gap: 14,
    padding: 14,
  },
  detailHeader: {
    display: "flex",
    justifyContent: "space-between",
    gap: 12,
    alignItems: "flex-start",
  },
  annotationPanel: {
    display: "grid",
    gap: 12,
    padding: 12,
    border: "1px solid rgba(216, 199, 255, 0.18)",
    borderRadius: 8,
    background: "rgba(216, 199, 255, 0.055)",
  },
  annotationHeader: {
    display: "flex",
    justifyContent: "space-between",
    gap: 12,
    alignItems: "flex-start",
  },
  annotationGrid: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fit, minmax(min(100%, 150px), 1fr))",
    gap: 10,
  },
  annotationTextArea: {
    minHeight: 96,
    resize: "vertical",
  },
  annotationActions: {
    display: "flex",
    flexWrap: "wrap",
    gap: 8,
    justifyContent: "flex-end",
  },
  primaryButton: {
    minHeight: 40,
    padding: "0 14px",
    border: "1px solid rgba(115, 208, 193, 0.36)",
    borderRadius: 8,
    background: "rgba(115, 208, 193, 0.16)",
    color: "#d9fff7",
    cursor: "pointer",
    whiteSpace: "nowrap",
  },
  dangerButton: {
    minHeight: 40,
    padding: "0 14px",
    border: "1px solid rgba(255, 143, 114, 0.32)",
    borderRadius: 8,
    background: "rgba(255, 143, 114, 0.08)",
    color: "#ffd0c6",
    cursor: "pointer",
    whiteSpace: "nowrap",
  },
  timelinePanel: {
    display: "grid",
    gap: 12,
    padding: 12,
    border: "1px solid var(--panel-border)",
    borderRadius: 8,
    background: "rgba(255, 255, 255, 0.035)",
  },
  timelineHeader: {
    display: "flex",
    justifyContent: "space-between",
    gap: 12,
    alignItems: "flex-start",
  },
  timelineLegend: {
    display: "flex",
    gap: 6,
    alignItems: "center",
    color: "var(--text-muted)",
    fontSize: 12,
  },
  legendHigh: {
    color: "#ffd0c6",
  },
  legendMedium: {
    color: "#f7d8a6",
  },
  legendLow: {
    color: "#bcefe5",
  },
  timelineList: {
    display: "grid",
    gap: 8,
    maxHeight: 430,
    overflow: "auto",
    paddingRight: 4,
  },
  timelineItem: {
    display: "grid",
    gridTemplateColumns: "14px minmax(0, 1fr)",
    gap: 10,
    padding: "10px 0",
    borderBottom: "1px solid rgba(255, 255, 255, 0.055)",
  },
  timelineDot: {
    width: 9,
    height: 9,
    borderRadius: 999,
    marginTop: 6,
  },
  timelineBody: {
    display: "grid",
    gap: 5,
    minWidth: 0,
  },
  timelineMeta: {
    display: "flex",
    flexWrap: "wrap",
    gap: 6,
    color: "var(--text-muted)",
    fontSize: 11,
  },
  timelineTitle: {
    color: "var(--text-main)",
    fontWeight: 800,
    overflowWrap: "anywhere",
  },
  timelineSummary: {
    color: "var(--text-main)",
    fontSize: 13,
    lineHeight: 1.55,
    overflowWrap: "anywhere",
  },
  emptyInline: {
    padding: 12,
    color: "var(--text-muted)",
    border: "1px dashed var(--panel-border)",
    borderRadius: 8,
  },
  playerGrid: {
    display: "grid",
    gridTemplateColumns: "repeat(auto-fit, minmax(148px, 1fr))",
    gap: 8,
  },
  playerItem: {
    padding: 10,
    border: "1px solid var(--panel-border)",
    borderRadius: 8,
    background: "rgba(255, 255, 255, 0.035)",
    minWidth: 0,
  },
  playerName: {
    color: "var(--text-main)",
    fontWeight: 800,
    overflowWrap: "anywhere",
  },
  eventScroll: {
    display: "grid",
    gap: 10,
    maxHeight: 680,
    overflow: "auto",
    paddingRight: 4,
  },
  eventGroup: {
    display: "grid",
    gap: 6,
  },
  groupTitle: {
    position: "sticky",
    top: 0,
    zIndex: 1,
    padding: "6px 8px",
    color: "#f2bf6d",
    background: "var(--panel-strong)",
    border: "1px solid var(--panel-border)",
    borderRadius: 8,
    fontSize: 12,
    fontWeight: 800,
  },
  eventRow: {
    display: "grid",
    gridTemplateColumns: "96px minmax(0, 1fr)",
    gap: 10,
    padding: 10,
    border: "1px solid rgba(255, 255, 255, 0.06)",
    borderRadius: 8,
    background: "rgba(255, 255, 255, 0.03)",
  },
  eventMeta: {
    display: "grid",
    gap: 4,
    alignContent: "start",
    color: "var(--text-muted)",
    fontSize: 11,
  },
  eventBody: {
    display: "grid",
    gap: 5,
    minWidth: 0,
  },
  eventActor: {
    color: "var(--text-main)",
    fontWeight: 800,
    overflowWrap: "anywhere",
  },
  eventText: {
    color: "var(--text-main)",
    fontSize: 13,
    lineHeight: 1.55,
    overflowWrap: "anywhere",
  },
  privateThought: {
    color: "var(--text-muted)",
    fontSize: 12,
    lineHeight: 1.55,
    overflowWrap: "anywhere",
  },
  notesPanel: {
    display: "grid",
    gap: 14,
    padding: 14,
    border: "1px solid var(--panel-border)",
    borderRadius: 8,
    background: "var(--panel)",
    width: "100%",
    minWidth: 0,
  },
  noteList: {
    margin: "8px 0 0",
    paddingLeft: 18,
    color: "var(--text-muted)",
    lineHeight: 1.7,
  },
};

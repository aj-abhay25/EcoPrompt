(function () {
  if (!window.React || !window.ReactDOM) {
    document.getElementById("root").innerHTML =
      '<main class="boot-screen"><div class="boot-mark">EcoPrompt</div><p>React could not load. Check your internet connection for the React CDN scripts.</p></main>';
    return;
  }

  const { useEffect, useMemo, useState } = React;
  const h = React.createElement;
  const OPTIMIZER_MODEL = "gpt-5.5";
  const VISIBLE_MODE_IDS = ["balanced", "aggressive"];

  const providerNames = {
    openai: "OpenAI",
    anthropic: "Claude",
    google: "Gemini",
    custom: "Custom",
  };

  const samplePrompt =
    "I want you to act as a senior product strategist and create a detailed go-to-market plan for an AI-powered resume builder app. Include target audience, positioning, pricing, core features, launch channels, competitor risks, user acquisition ideas, and a 30-day execution roadmap. Keep it practical, specific, and concise enough for a founder to act on.";

  function money(value) {
    const amount = Number(value || 0);
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: "USD",
      minimumFractionDigits: 4,
      maximumFractionDigits: amount >= 1 ? 4 : 6,
    }).format(amount);
  }

  function fmt(value) {
    return new Intl.NumberFormat("en-US").format(Math.round(Number(value || 0)));
  }

  async function api(path, options) {
    const response = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
    const payload = await response.json();
    if (!response.ok || payload.error) {
      throw new Error(payload.error || `Request failed: ${response.status}`);
    }
    return payload;
  }

  function groupModels(models) {
    return models.reduce((groups, model) => {
      const key = model.provider || "custom";
      groups[key] = groups[key] || [];
      groups[key].push(model);
      return groups;
    }, {});
  }

  function StatCard({ label, value, hint }) {
    return h(
      "div",
      { className: "stat-card" },
      h("span", null, label),
      h("strong", null, value),
      hint ? h("small", null, hint) : null
    );
  }

  function ModeButton({ id, active, label, onClick }) {
    return h(
      "button",
      {
        className: active ? "mode-chip active" : "mode-chip",
        type: "button",
        onClick: () => onClick(id),
      },
      label
    );
  }

  function buildDiff(before, after) {
    if (!before || !after) return null;
    const beforeTokens = before.trim().split(/\s+/).filter(Boolean);
    const afterTokens = after.trim().split(/\s+/).filter(Boolean);
    if (!beforeTokens.length || !afterTokens.length) return null;
    if (beforeTokens.length + afterTokens.length > 900) {
      return {
        beforeParts: [{ type: "same", text: "Diff hidden for very long prompts." }],
        afterParts: [{ type: "same", text: "Diff hidden for very long prompts." }],
      };
    }

    const rows = beforeTokens.length + 1;
    const cols = afterTokens.length + 1;
    const dp = Array.from({ length: rows }, () => Array(cols).fill(0));
    for (let i = 1; i < rows; i += 1) {
      for (let j = 1; j < cols; j += 1) {
        if (beforeTokens[i - 1] === afterTokens[j - 1]) {
          dp[i][j] = dp[i - 1][j - 1] + 1;
        } else {
          dp[i][j] = Math.max(dp[i - 1][j], dp[i][j - 1]);
        }
      }
    }

    const operations = [];
    let i = beforeTokens.length;
    let j = afterTokens.length;
    while (i > 0 || j > 0) {
      if (i > 0 && j > 0 && beforeTokens[i - 1] === afterTokens[j - 1]) {
        operations.push({ type: "same", text: beforeTokens[i - 1] });
        i -= 1;
        j -= 1;
      } else if (j > 0 && (i === 0 || dp[i][j - 1] >= dp[i - 1][j])) {
        operations.push({ type: "added", text: afterTokens[j - 1] });
        j -= 1;
      } else {
        operations.push({ type: "removed", text: beforeTokens[i - 1] });
        i -= 1;
      }
    }
    operations.reverse();

    return {
      beforeParts: operations.filter((part) => part.type !== "added"),
      afterParts: operations.filter((part) => part.type !== "removed"),
    };
  }

  function DiffText({ parts }) {
    return h(
      "div",
      { className: "diff-text" },
      parts.map((part, index) =>
        h(
          "span",
          { key: `${part.type}-${index}`, className: `diff-token ${part.type}` },
          `${part.text} `
        )
      )
    );
  }

  function ValidationList({ title, items }) {
    return h(
      "div",
      { className: "validation-list" },
      h("span", null, title),
      items && items.length
        ? h(
            "ul",
            null,
            items.map((item, index) => h("li", { key: `${title}-${index}` }, item))
          )
        : h("p", null, "-")
    );
  }

  function App() {
    const [catalog, setCatalog] = useState(null);
    const [modes, setModes] = useState({});
    const [stats, setStats] = useState(null);
    const [targetModel, setTargetModel] = useState("gpt-5.4-mini");
    const [mode, setMode] = useState("balanced");
    const [expectedOutput, setExpectedOutput] = useState(600);
    const [prompt, setPrompt] = useState(samplePrompt);
    const [optimized, setOptimized] = useState("");
    const [estimate, setEstimate] = useState(null);
    const [summary, setSummary] = useState(null);
    const [meta, setMeta] = useState({ risk: "-", instruction: "-", notes: [] });
    const [validation, setValidation] = useState(null);
    const [safetyGate, setSafetyGate] = useState(null);
    const [validationCost, setValidationCost] = useState(0);
    const [validating, setValidating] = useState(false);
    const [repairing, setRepairing] = useState(false);
    const [repairCost, setRepairCost] = useState(0);
    const [riskProfile, setRiskProfile] = useState(null);
    const [advancedOpen, setAdvancedOpen] = useState(false);
    const [diffOpen, setDiffOpen] = useState(false);
    const [status, setStatus] = useState("Ready");
    const [busy, setBusy] = useState(false);
    const [toast, setToast] = useState("");
    const [customModel, setCustomModel] = useState({
      provider: "custom",
      name: "Custom Model",
      input_price: 1,
      output_price: 5,
    });

    const modelsByProvider = useMemo(
      () => groupModels(catalog ? catalog.models : []),
      [catalog]
    );

    const selectedModel = useMemo(() => {
      if (!catalog) return null;
      if (targetModel === "custom") return customModel;
      return catalog.models.find((model) => model.id === targetModel);
    }, [catalog, customModel, targetModel]);

    const diff = useMemo(() => buildDiff(prompt, optimized), [prompt, optimized]);

    function showToast(message) {
      setToast(message);
      window.clearTimeout(showToast.timer);
      showToast.timer = window.setTimeout(() => setToast(""), 3200);
    }

    function clearValidation() {
      setValidation(null);
      setSafetyGate(null);
      setValidationCost(0);
      setRepairCost(0);
    }

    function requestPayload() {
      return {
        prompt,
        target_model_id: targetModel,
        expected_output_tokens: Number(expectedOutput || 600),
        custom_model: customModel,
      };
    }

    async function loadInitial() {
      try {
        const modelPayload = await api("/api/models");
        setCatalog(modelPayload.catalog);
        setModes(modelPayload.modes || {});
        const statsPayload = await api("/api/stats");
        setStats(statsPayload);
      } catch (error) {
        setStatus("Setup error");
        showToast(error.message);
      }
    }

    async function refreshEstimate() {
      if (!prompt.trim()) {
        setEstimate(null);
        return;
      }
      try {
        const payload = await api("/api/estimate", {
          method: "POST",
          body: JSON.stringify(requestPayload()),
        });
        setEstimate(payload);
        setRiskProfile(payload.risk_profile || null);
      } catch {
        setEstimate(null);
        setRiskProfile(null);
      }
    }

    async function optimize() {
      if (!prompt.trim()) {
        showToast("Prompt is empty.");
        return;
      }
      setBusy(true);
      setStatus("Optimizing");
      try {
        const result = await api("/api/optimize", {
          method: "POST",
          body: JSON.stringify({
            ...requestPayload(),
            mode,
          }),
        });
        setOptimized(result.optimized_prompt || "");
        setSummary(result.summary);
        setStats(result.stats);
        setMeta({
          risk: result.risk || "-",
          instruction: result.output_instruction || "-",
          notes: result.notes || [],
        });
        setValidation(null);
        setSafetyGate(null);
        setValidationCost(0);
        setRepairCost(0);
        setRiskProfile(result.risk_profile || null);
        setDiffOpen(false);
        if (result.mode_adjusted && result.summary?.mode) {
          setMode(result.summary.mode);
          showToast("High-risk prompt detected. EcoPrompt used Balanced mode.");
        } else {
          showToast("Prompt optimized.");
        }
        setStatus("OpenAI complete");
      } catch (error) {
        setStatus("OpenAI error");
        showToast(error.message);
      } finally {
        setBusy(false);
      }
    }

    async function validateOptimized() {
      if (!optimized.trim()) {
        showToast("Optimize a prompt first.");
        return;
      }
      setValidating(true);
      setStatus("Validating");
      try {
        const result = await api("/api/validate", {
          method: "POST",
          body: JSON.stringify({
            original_prompt: prompt,
            optimized_prompt: optimized,
            output_instruction: meta.instruction,
            target_model_id: targetModel,
            custom_model: customModel,
          }),
        });
        setValidation(result.validation);
        setSafetyGate(result.safety_gate || null);
        setValidationCost(result.validation_cost_usd || 0);
        setStats(result.stats);
        setStatus("Validation complete");
        showToast("Validation complete.");
      } catch (error) {
        setStatus("Validation error");
        showToast(error.message);
      } finally {
        setValidating(false);
      }
    }

    async function fixIssues() {
      if (!optimized.trim() || !validation) {
        showToast("Validate first, then fix issues.");
        return;
      }
      setRepairing(true);
      setStatus("Repairing");
      try {
        const result = await api("/api/fix", {
          method: "POST",
          body: JSON.stringify({
            original_prompt: prompt,
            optimized_prompt: optimized,
            output_instruction: meta.instruction,
            target_model_id: targetModel,
            custom_model: customModel,
            expected_output_tokens: Number(expectedOutput || 600),
            suggested_output_tokens: summary?.suggested_output_tokens,
            mode,
            validation,
            safety_gate: safetyGate,
            validation_cost_usd: validationCost,
            previous_summary: summary,
          }),
        });
        setOptimized(result.optimized_prompt || "");
        setSummary(result.summary);
        setStats(result.stats);
        setMeta({
          risk: result.risk || "-",
          instruction: result.output_instruction || "-",
          notes: result.notes || [],
        });
        setRepairCost(result.repair_cost_usd || 0);
        setValidation(null);
        setSafetyGate(null);
        setValidationCost(0);
        setDiffOpen(false);
        setStatus("Repair complete");
        showToast("Issues fixed. Run validation again.");
      } catch (error) {
        setStatus("Repair error");
        showToast(error.message);
      } finally {
        setRepairing(false);
      }
    }

    async function resetStats() {
      if (!window.confirm("Reset saved stats?")) return;
      try {
        const nextStats = await api("/api/reset-stats", { method: "POST", body: "{}" });
        setStats(nextStats);
        setSummary(null);
        setValidation(null);
        setSafetyGate(null);
        setValidationCost(0);
        setRepairCost(0);
        showToast("Stats reset.");
      } catch (error) {
        showToast(error.message);
      }
    }

    async function copyOptimized() {
      if (!optimized) {
        showToast("Nothing to copy.");
        return;
      }
      if (safetyGate?.status === "not_safe") {
        showToast("Validation says this prompt is not safe to use yet.");
        return;
      }
      try {
        await navigator.clipboard.writeText(optimized);
      } catch {
        const field = document.getElementById("optimizedPrompt");
        field.removeAttribute("readonly");
        field.select();
        document.execCommand("copy");
        field.setAttribute("readonly", "readonly");
      }
      showToast("Copied.");
    }

    useEffect(() => {
      loadInitial();
    }, []);

    useEffect(() => {
      const timer = window.setTimeout(refreshEstimate, 260);
      return () => window.clearTimeout(timer);
    }, [prompt, targetModel, expectedOutput, customModel]);

    if (!catalog || !stats) {
      return h(
        "main",
        { className: "boot-screen" },
        h("div", { className: "boot-mark" }, "EcoPrompt"),
        h("p", null, "Loading optimizer...")
      );
    }

    return h(
      "main",
      { className: "app" },
      h(
        "header",
        { className: "topbar" },
        h(
          "div",
          { className: "brand" },
          h("div", { className: "brand-mark" }, "EP"),
          h(
            "div",
            null,
            h("p", null, "EcoPrompt"),
            h("h1", null, "Prompt optimizer")
          )
        ),
        h(
          "div",
          { className: "fixed-engine" },
          h("span", null, "OpenAI optimizer"),
          h("strong", null, OPTIMIZER_MODEL)
        )
      ),

      h(
        "section",
        { className: "stats-grid" },
        h(StatCard, { label: "Net saved", value: money(stats.net_saved_usd), hint: "after optimizer cost" }),
        h(StatCard, { label: "Runs", value: fmt(stats.runs), hint: status }),
        h(StatCard, { label: "Input saved", value: fmt(stats.prompt_tokens_saved), hint: "tokens" }),
        h(StatCard, { label: "Output saved", value: fmt(stats.output_tokens_saved), hint: "tokens" })
      ),

      h(
        "section",
        { className: "control-panel" },
        h(
          "label",
          { className: "field target-field" },
          h("span", null, "Target model"),
          h(
            "select",
            {
              value: targetModel,
              onChange: (event) => {
                setTargetModel(event.target.value);
                clearValidation();
              },
            },
            Object.entries(modelsByProvider).map(([provider, providerModels]) =>
              h(
                "optgroup",
                { key: provider, label: providerNames[provider] || provider },
                providerModels.map((model) =>
                  h(
                    "option",
                    { key: model.id, value: model.id },
                    `${model.name}  $${model.input_price}/$${model.output_price}`
                  )
                )
              )
            ),
            h("option", { value: "custom" }, "Custom target model")
          )
        ),
        h(
          "div",
          { className: "field mode-field" },
          h("span", null, "Mode"),
          h(
            "div",
            { className: "mode-row" },
            Object.entries(modes)
              .filter(([id]) => VISIBLE_MODE_IDS.includes(id))
              .map(([id, config]) =>
              h(ModeButton, {
                key: id,
                id,
                active: mode === id,
                label: config.label,
                onClick: (nextMode) => {
                  setMode(nextMode);
                  clearValidation();
                },
              })
            )
          )
        ),
        h(
          "label",
          { className: "field output-field" },
          h("span", null, "Expected output"),
          h("input", {
            type: "number",
            min: "40",
            step: "20",
            value: expectedOutput,
            onChange: (event) => {
              setExpectedOutput(event.target.value);
              clearValidation();
            },
          })
        ),
        h(
          "button",
          { className: "primary-button", type: "button", disabled: busy, onClick: optimize },
          busy ? "Optimizing" : "Optimize"
        )
      ),

      h(
        "section",
        { className: "support-row" },
        h(
          "div",
          { className: `risk-banner ${riskProfile ? riskProfile.level.toLowerCase() : "low"}` },
          h("span", null, "Prompt risk"),
          h(
            "strong",
            null,
            riskProfile
              ? `${riskProfile.level}: ${riskProfile.message}`
              : "Waiting for prompt analysis"
          ),
          riskProfile?.categories?.length
            ? h("small", null, riskProfile.categories.join(", "))
            : null
        ),
        h(
          "button",
          {
            type: "button",
            className: "ghost-button",
            onClick: () => setAdvancedOpen(!advancedOpen),
          },
          advancedOpen ? "Hide advanced" : "Advanced"
        )
      ),

      advancedOpen
        ? h(
            "section",
            { className: "advanced-panel" },
            targetModel === "custom"
              ? h(
                  "div",
                  { className: "custom-panel" },
                  h("label", { className: "field" }, h("span", null, "Provider"), h("input", {
                    value: customModel.provider,
                    onChange: (event) => {
                      setCustomModel({ ...customModel, provider: event.target.value });
                      clearValidation();
                    },
                  })),
                  h("label", { className: "field" }, h("span", null, "Name"), h("input", {
                    value: customModel.name,
                    onChange: (event) => {
                      setCustomModel({ ...customModel, name: event.target.value });
                      clearValidation();
                    },
                  })),
                  h("label", { className: "field" }, h("span", null, "Input $/MTok"), h("input", {
                    type: "number",
                    min: "0",
                    step: "0.01",
                    value: customModel.input_price,
                    onChange: (event) => {
                      setCustomModel({ ...customModel, input_price: Number(event.target.value) });
                      clearValidation();
                    },
                  })),
                  h("label", { className: "field" }, h("span", null, "Output $/MTok"), h("input", {
                    type: "number",
                    min: "0",
                    step: "0.01",
                    value: customModel.output_price,
                    onChange: (event) => {
                      setCustomModel({ ...customModel, output_price: Number(event.target.value) });
                      clearValidation();
                    },
                  }))
                )
              : h("p", null, "Select Custom target model to edit pricing."),
            h(
              "button",
              { type: "button", className: "ghost-button danger-button", onClick: resetStats },
              "Reset stats"
            )
          )
        : null,

      h(
        "section",
        { className: "workspace" },
        h(
          "article",
          { className: "panel" },
          h(
            "div",
            { className: "panel-head" },
            h("div", null, h("span", null, "Input"), h("h2", null, "Original prompt")),
            h(
              "button",
              { type: "button", className: "ghost-button", onClick: () => setPrompt(samplePrompt) },
              "Sample"
            )
          ),
          h("textarea", {
            value: prompt,
            onChange: (event) => {
              setPrompt(event.target.value);
              clearValidation();
            },
            spellCheck: "true",
          }),
          h(
            "div",
            { className: "panel-foot" },
            h("span", null, estimate ? `${fmt(estimate.prompt_tokens)} tokens` : "0 tokens"),
            h("strong", null, estimate ? `${money(estimate.estimated_cost_usd)} est.` : "$0.0000 est.")
          )
        ),
        h(
          "article",
          { className: "panel" },
          h(
            "div",
            { className: "panel-head" },
            h("div", null, h("span", null, "Output"), h("h2", null, "Optimized prompt")),
            h("button", { type: "button", className: "ghost-button", onClick: copyOptimized }, "Copy")
          ),
          h("textarea", {
            id: "optimizedPrompt",
            value: optimized,
            readOnly: true,
            placeholder: "The optimized prompt will appear here.",
          }),
          h(
            "div",
            { className: "panel-foot split-foot" },
            h("span", null, `Risk: ${meta.risk}`),
            h("strong", null, summary ? `${fmt(summary.optimized_input_tokens)} tokens` : "-")
          )
        )
      ),

      optimized && diff
        ? h(
            "section",
            { className: "diff-panel" },
            h(
              "div",
              { className: "section-head" },
              h("div", null, h("span", null, "Before / after"), h("h2", null, "Prompt diff")),
              h(
                "button",
                {
                  type: "button",
                  className: "ghost-button",
                  onClick: () => setDiffOpen(!diffOpen),
                },
                diffOpen ? "Hide diff" : "Show diff"
              )
            ),
            diffOpen
              ? h(
                  "div",
                  { className: "diff-grid" },
                  h(
                    "div",
                    { className: "diff-box" },
                    h("span", null, "Removed from original"),
                    h(DiffText, { parts: diff.beforeParts })
                  ),
                  h(
                    "div",
                    { className: "diff-box" },
                    h("span", null, "Added in optimized"),
                    h(DiffText, { parts: diff.afterParts })
                  )
                )
              : null
          )
        : null,

      optimized
        ? h(
            "section",
            { className: "validation-panel" },
            h(
              "div",
              { className: "section-head" },
              h("div", null, h("span", null, "Quality check"), h("h2", null, "Validation")),
              h(
                "div",
                { className: "section-actions" },
                safetyGate && safetyGate.status !== "safe"
                  ? h(
                      "button",
                      {
                        type: "button",
                        className: "primary-button",
                        disabled: repairing,
                        onClick: fixIssues,
                      },
                      repairing ? "Fixing" : "Fix issues"
                    )
                  : null,
                h(
                  "button",
                  {
                    type: "button",
                    className: "ghost-button",
                    disabled: validating,
                    onClick: validateOptimized,
                  },
                  validating ? "Validating" : "Validate"
                )
              )
            ),
            safetyGate
              ? h(
                  "div",
                  { className: `safety-banner ${safetyGate.status}` },
                  h("strong", null, safetyGate.label),
                  h("span", null, safetyGate.message)
                )
              : null,
            h(
              "div",
              { className: "quality-grid" },
              h(StatCard, {
                label: "Intent match",
                value: validation ? `${validation.intent_match}%` : "-",
                hint: "original vs optimized",
              }),
              h(StatCard, {
                label: "Constraints",
                value: validation ? `${validation.constraint_preservation}%` : "-",
                hint: "preservation score",
              }),
              h(StatCard, {
                label: "Format",
                value: validation
                  ? validation.output_format_preserved
                    ? "Yes"
                    : "No"
                  : "-",
                hint: "output contract",
              }),
              h(StatCard, {
                label: "Safety",
                value: safetyGate ? safetyGate.label : "-",
                hint: "copy gate",
              }),
              h(StatCard, {
                label: "QA cost",
                value: validation ? money(validationCost) : "$0.0000",
                hint: "OpenAI validation",
              }),
              h(StatCard, {
                label: "Repair cost",
                value: repairCost ? money(repairCost) : "$0.0000",
                hint: "fix issues",
              })
            ),
            validation
              ? h(
                  "div",
                  { className: "validation-details" },
                  h(ValidationList, { title: "Preserved", items: validation.preserved }),
                  h(ValidationList, {
                    title: "Changed / removed",
                    items: validation.changed_or_removed,
                  }),
                  h(ValidationList, { title: "Warnings", items: validation.warnings }),
                  h(
                    "div",
                    { className: "validation-list recommendation" },
                    h("span", null, "Recommendation"),
                    h("p", null, validation.recommendation || "-")
                  )
                )
              : null
          )
        : null,

      h(
        "section",
        { className: "result-strip" },
        h(StatCard, { label: "Input delta", value: summary ? fmt(summary.prompt_tokens_saved) : "0", hint: "tokens saved" }),
        h(StatCard, { label: "Output cap", value: summary ? fmt(summary.suggested_output_tokens) : "0", hint: "suggested tokens" }),
        h(StatCard, { label: "Gross saved", value: summary ? money(summary.gross_saved_usd) : "$0.0000", hint: "target model" }),
        h(StatCard, { label: "Net saved", value: summary ? money(summary.net_saved_usd) : "$0.0000", hint: "after OpenAI cost" })
      ),

      h(
        "section",
        { className: "notes-panel" },
        h("div", null, h("span", null, "Output instruction"), h("strong", null, meta.instruction))
      ),

      toast ? h("div", { className: "toast" }, toast) : null
    );
  }

  ReactDOM.createRoot(document.getElementById("root")).render(h(App));
})();

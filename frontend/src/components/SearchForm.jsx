import React from "react";

export default function SearchForm({ states, config, form, setForm, onSubmit, running }) {
  const update = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  return (
    <form className="card search-form" onSubmit={onSubmit}>
      <div className="grid">
        <label>
          State
          <select value={form.state} onChange={update("state")}>
            {states.map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
        </label>

        <label>
          City
          <input value={form.city} onChange={update("city")} placeholder="e.g. Austin" />
        </label>

        <label>
          Niche
          <input value={form.niche} onChange={update("niche")} placeholder="e.g. plumbers" />
        </label>

        <label>
          Max results
          <input
            type="number"
            min="1"
            max={config?.max_results_cap || 60}
            value={form.max_results}
            onChange={update("max_results")}
          />
        </label>
      </div>

      <div className="row options">
        <label className="inline">
          Analysis mode:
          <select
            value={form.analysis_mode}
            onChange={update("analysis_mode")}
            disabled={!config?.llm_available && form.analysis_mode !== "llm"}
          >
            <option value="free">FREE (rules, $0)</option>
            <option value="llm" disabled={!config?.llm_available}>
              LLM {config?.llm_available ? "(Claude)" : "(set ANTHROPIC_API_KEY)"}
            </option>
          </select>
        </label>

        <label className="inline checkbox">
          <input
            type="checkbox"
            checked={form.force}
            onChange={(e) => setForm({ ...form, force: e.target.checked })}
          />
          Force re-scrape (ignore cache)
        </label>

        <button type="submit" disabled={running}>
          {running ? "Running…" : "Find leads"}
        </button>
      </div>

      <p className="hint">
        Browser runs {config?.headed ? "headed (visible)" : "headless"}. Keep batches modest
        and delays on to avoid Google rate-limiting.
      </p>
    </form>
  );
}

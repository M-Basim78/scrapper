import React, { useEffect, useRef, useState } from "react";
import SearchForm from "./components/SearchForm.jsx";
import LiveLog from "./components/LiveLog.jsx";
import ResultsTable from "./components/ResultsTable.jsx";
import { getConfig, getStates, startSearch, getResults, exportCsvUrl } from "./api.js";

export default function App() {
  const [config, setConfig] = useState(null);
  const [states, setStates] = useState([]);
  const [form, setForm] = useState({
    state: "California",
    city: "",
    niche: "",
    max_results: 20,
    analysis_mode: "free",
    force: false,
  });

  const [running, setRunning] = useState(false);
  const [logs, setLogs] = useState([]);
  const [progress, setProgress] = useState({ processed: 0, total: 0 });
  const [error, setError] = useState("");

  const [searchId, setSearchId] = useState(null);
  const [results, setResults] = useState([]);
  const [filters, setFilters] = useState({ hotOnly: false, hasEmail: false, offer: "" });
  const esRef = useRef(null);

  useEffect(() => {
    getConfig().then((c) => {
      setConfig(c);
      setForm((f) => ({ ...f, analysis_mode: c.default_mode || "free" }));
    });
    getStates().then(setStates);
    return () => esRef.current?.close();
  }, []);

  // Refetch results whenever filters change (and we have a completed search).
  useEffect(() => {
    if (searchId) {
      getResults(searchId, filters).then((d) => setResults(d.results));
    }
  }, [filters, searchId]);

  async function onSubmit(e) {
    e.preventDefault();
    setError("");
    setLogs([]);
    setResults([]);
    setSearchId(null);
    setProgress({ processed: 0, total: 0 });
    setRunning(true);

    let job;
    try {
      job = await startSearch({ ...form, max_results: Number(form.max_results) });
    } catch (err) {
      setError(err.message);
      setRunning(false);
      return;
    }

    const es = new EventSource(`/api/jobs/${job.job_id}/stream`);
    esRef.current = es;

    es.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.type === "log") {
        setLogs((prev) => [...prev, msg.message]);
      } else if (msg.type === "progress") {
        setProgress({ processed: msg.processed, total: msg.total });
      } else if (msg.type === "done") {
        es.close();
        setRunning(false);
        if (msg.status === "error") {
          setError(msg.error || "The run failed.");
        }
        if (msg.search_id) {
          setSearchId(msg.search_id);
          getResults(msg.search_id, filters).then((d) => setResults(d.results));
        }
      }
    };

    es.onerror = () => {
      es.close();
      setRunning(false);
    };
  }

  return (
    <div className="app">
      <header>
        <h1>Local B2B Lead Generator</h1>
        <p className="sub">
          Google Maps → website contact extraction → pre-qualified leads with a suggested
          offer. 100% local. Public data only.
        </p>
      </header>

      {config && (
        <SearchForm
          states={states}
          config={config}
          form={form}
          setForm={setForm}
          onSubmit={onSubmit}
          running={running}
        />
      )}

      {error && <div className="card error">⚠️ {error}</div>}

      <LiveLog logs={logs} progress={progress} running={running} />

      {searchId && (
        <div className="card results">
          <div className="results-header">
            <strong>Results ({results.length})</strong>
            <div className="filters">
              <label className="inline checkbox">
                <input
                  type="checkbox"
                  checked={filters.hotOnly}
                  onChange={(e) => setFilters({ ...filters, hotOnly: e.target.checked })}
                />
                HOT only
              </label>
              <label className="inline checkbox">
                <input
                  type="checkbox"
                  checked={filters.hasEmail}
                  onChange={(e) => setFilters({ ...filters, hasEmail: e.target.checked })}
                />
                Has email
              </label>
              <select
                value={filters.offer}
                onChange={(e) => setFilters({ ...filters, offer: e.target.value })}
              >
                <option value="">All offers</option>
                {(config?.offers || []).map((o) => (
                  <option key={o} value={o}>{o}</option>
                ))}
              </select>
              <a className="button" href={exportCsvUrl(searchId, filters)}>
                Export CSV
              </a>
            </div>
          </div>
          <ResultsTable results={results} />
        </div>
      )}
    </div>
  );
}

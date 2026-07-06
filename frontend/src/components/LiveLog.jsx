import React, { useEffect, useRef } from "react";

export default function LiveLog({ logs, progress, running }) {
  const endRef = useRef(null);
  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [logs]);

  if (!logs.length) return null;

  const pct = progress.total ? Math.round((progress.processed / progress.total) * 100) : 0;

  return (
    <div className="card log">
      <div className="log-header">
        <strong>Live progress</strong>
        {progress.total > 0 && (
          <span className="progress-text">
            {progress.processed}/{progress.total} ({pct}%)
          </span>
        )}
        {running && <span className="spinner" />}
      </div>
      {progress.total > 0 && (
        <div className="progress-bar">
          <div className="progress-fill" style={{ width: `${pct}%` }} />
        </div>
      )}
      <pre className="log-body">
        {logs.join("\n")}
        <span ref={endRef} />
      </pre>
    </div>
  );
}

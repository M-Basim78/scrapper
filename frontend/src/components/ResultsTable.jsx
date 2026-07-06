import React from "react";

export default function ResultsTable({ results }) {
  if (!results.length) {
    return <p className="empty">No leads match the current filters.</p>;
  }

  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Business</th>
            <th>Owner</th>
            <th>Email</th>
            <th>Phone</th>
            <th>Website</th>
            <th>Rating</th>
            <th>HOT</th>
            <th>Problems</th>
            <th>Offer</th>
            <th>Pitch</th>
          </tr>
        </thead>
        <tbody>
          {results.map((r, i) => (
            <tr key={i} className={r.hot ? "hot-row" : ""}>
              <td>{r.name}</td>
              <td>{r.owner_name}</td>
              <td>{r.email}</td>
              <td>{r.phone}</td>
              <td>
                {r.website ? (
                  <a href={r.website} target="_blank" rel="noreferrer">
                    {shortUrl(r.website)}
                  </a>
                ) : (
                  <span className="muted">—</span>
                )}
              </td>
              <td>
                {r.rating ?? "—"}
                {r.review_count ? <span className="muted"> ({r.review_count})</span> : null}
              </td>
              <td>{r.hot ? <span className="badge hot">HOT</span> : ""}</td>
              <td className="problems">{r.problems}</td>
              <td><span className="badge offer">{r.offer}</span></td>
              <td className="pitch">{r.pitch}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function shortUrl(u) {
  try {
    return new URL(u).hostname.replace("www.", "");
  } catch {
    return u;
  }
}

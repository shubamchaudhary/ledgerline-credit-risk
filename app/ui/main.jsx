import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";

const views = [
  "Portfolio overview",
  "Account explorer",
  "Anomaly review",
  "Ask the portfolio",
  "Model performance",
];
const dims = {
  loan_type: "Loan type",
  region: "Region",
  income_band: "Annual income",
  employment_type: "Employment",
  age_band: "Age",
  risk_band: "Risk segment",
};
const icons = ["▦", "▤", "◎", "✧", "◩"];
const descriptions = [
  "Exposure, observed defaults and concentrations across your lending book.",
  "Inspect an individual account, its risk drivers and repayment history.",
  "Investigate unusual repayment behavior and record a decision.",
  "Ask a portfolio question and inspect the figures behind the answer.",
  "Compare the two models on customers held out from training.",
];
const integer = (n) =>
  Number(n ?? 0).toLocaleString("en-US", { maximumFractionDigits: 0 });
const usd = (n) =>
  Number(n ?? 0).toLocaleString("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 2,
  });
const compact = (n) =>
  new Intl.NumberFormat("en-US", {
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(n ?? 0);
const pct = (n) => ((n ?? 0) * 100).toFixed(1) + "%";
async function api(path, init) {
  const res = await fetch(path, init);
  const data = await res.json();
  if (!res.ok)
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : "Request failed. Please try again.",
    );
  return data;
}
function useData(path, tick = 0) {
  const [state, set] = useState({});
  useEffect(() => {
    let live = true;
    set({});
    api(path)
      .then((data) => live && set({ data }))
      .catch((e) => live && set({ error: e.message }));
    return () => {
      live = false;
    };
  }, [path, tick]);
  return state;
}
function Load({ state, children }) {
  return state.error ? (
    <p role="alert">{state.error}</p>
  ) : state.data ? (
    children(state.data)
  ) : (
    <p className="loading">Loading…</p>
  );
}
function Select({ label, value, items, onChange, all }) {
  return (
    <label>
      {label}
      <select
        aria-label={label}
        value={value}
        onChange={(e) => onChange(e.target.value)}
      >
        {all && <option value="">{all}</option>}
        {items.map(([k, v]) => (
          <option value={k} key={k}>
            {v}
          </option>
        ))}
      </select>
    </label>
  );
}
function Card({ title, note, children, extra }) {
  return (
    <section className="card">
      <div className="cardhead">
        <div>
          <h2>{title}</h2>
          {note && <p>{note}</p>}
        </div>
        {extra}
      </div>
      {children}
    </section>
  );
}
function Stat({ label, value, sub, accent }) {
  return (
    <div className={"stat " + (accent ? "accent" : "")}>
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{sub}</small>
    </div>
  );
}
function Pager({ offset, set, total }) {
  return (
    <div className="pager">
      <small>
        {total
          ? `${offset + 1}–${Math.min(offset + 20, total)} of ${integer(total)}`
          : "0 results"}
      </small>
      <button disabled={!offset} onClick={() => set(offset - 20)}>
        Previous
      </button>
      <button disabled={offset + 20 >= total} onClick={() => set(offset + 20)}>
        Next
      </button>
    </div>
  );
}
function Table({ heads, rows }) {
  return (
    <div className="scroll">
      <table>
        <thead>
          <tr>
            {heads.map((h) => (
              <th key={h}>{h}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, i) => (
            <tr key={i}>
              {row.map((x, j) => (
                <td key={j}>{x}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
function Trend({ points }) {
  if (!points.length) return null;
  const w = 640,
    h = 192,
    l = 46,
    r = 18,
    t = 16,
    b = 32,
    max = Math.max(
      0.05,
      Math.ceil(Math.max(...points.map((v) => v.rate)) * 20) / 20,
    );
  const x = (i) => l + (i * (w - l - r)) / Math.max(points.length - 1, 1),
    y = (v) => t + ((max - v) * (h - t - b)) / max;
  const path = points
    .map((v, i) => (i ? "L" : "M") + x(i) + "," + y(v.rate))
    .join(" ");
  return (
    <svg
      className="trend"
      viewBox={`0 0 ${w} ${h}`}
      role="img"
      aria-label="Observed default rate by origination year"
    >
      <defs>
        <linearGradient id="filltrend" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stopColor="#44ab86" stopOpacity=".28" />
          <stop offset="100%" stopColor="#44ab86" stopOpacity=".02" />
        </linearGradient>
      </defs>
      {[0, 1, 2, 3, 4].map((i) => (
        <g key={i}>
          <line
            x1={l}
            x2={w - r}
            y1={y((max * i) / 4)}
            y2={y((max * i) / 4)}
            stroke="#e0e6e0"
            strokeDasharray="3 4"
          />
          <text x={l - 8} y={y((max * i) / 4) + 4} textAnchor="end">
            {Math.round(max * i * 25)}%
          </text>
        </g>
      ))}
      <path
        d={path + ` L${x(points.length - 1)},${h - b} L${l},${h - b} Z`}
        fill="url(#filltrend)"
      />
      <path d={path} fill="none" stroke="#218368" strokeWidth="3" />
      {points.map((p, i) => (
        <g key={p.year}>
          <circle
            cx={x(i)}
            cy={y(p.rate)}
            r="4"
            fill="#fff"
            stroke="#218368"
            strokeWidth="2"
          >
            <title>
              {p.year}: {pct(p.rate)} · {integer(p.n)} accounts
            </title>
          </circle>
          <text x={x(i)} y={h - 8} textAnchor="middle">
            {p.year}
          </text>
        </g>
      ))}
    </svg>
  );
}
function Overview({ query, dim, setDim }) {
  const state = useData("/api/portfolio?" + query + "&dimension=" + dim);
  return (
    <Load state={state}>
      {(data) => {
        const s = data.summary;
        return (
          <>
            <div className="stats">
              <Stat
                label="Outstanding exposure"
                value={"$" + compact(s.exposure)}
                sub="Balance at month 12"
                accent
              />
              <Stat
                label="Loan accounts"
                value={integer(s.accounts)}
                sub={integer(s.customers) + " unique customers"}
              />
              <Stat
                label="Observed default rate"
                value={s.accounts ? pct(s.rate) : "—"}
                sub={integer(s.defaults) + " defaulted accounts"}
              />
            </div>
            <div className="grid">
              <Card
                title="Default rate by vintage"
                note="Observed outcomes grouped by origination year"
              >
                <Trend points={data.trend} />
              </Card>
              <Card
                title="Risk distribution"
                note="Share of accounts by month-three score"
              >
                <div className="bandlist">
                  {["Lower", "Watch", "Elevated"].map((band, i) => {
                    const n =
                      data.bands.find((b) => b.label === band)?.accounts || 0;
                    return (
                      <div key={band}>
                        <div className="barlabel">
                          <span>
                            <i className={"dot d" + i} />
                            {band}
                          </span>
                          <b>{pct(n / (s.accounts || 1))}</b>
                        </div>
                        <div className="track">
                          <div
                            className={"bar d" + i}
                            style={{ width: pct(n / (s.accounts || 1)) }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </Card>
            </div>
            <Card
              title="Segment comparison"
              note="Account-weighted performance within the selected portfolio"
              extra={
                <Select
                  label="Group by"
                  value={dim}
                  items={Object.entries(dims)}
                  onChange={setDim}
                />
              }
            >
              <Table
                heads={[
                  dims[dim],
                  "Accounts",
                  "Defaults",
                  "Default rate",
                  "Outstanding exposure",
                ]}
                rows={data.segments.map((v) => [
                  v.label,
                  integer(v.accounts),
                  integer(v.defaults),
                  pct(v.rate),
                  usd(v.exposure),
                ])}
              />
            </Card>
            <Card
              title="Portfolio insights"
              note="Recalculated for the active filters"
            >
              <div className="insights">
                {data.insights.map((v) => (
                  <article key={v.title}>
                    <h3>{v.title}</h3>
                    <p>{v.body}</p>
                  </article>
                ))}
              </div>
            </Card>
          </>
        );
      }}
    </Load>
  );
}
function AccountDetail({ id }) {
  const state = useData("/api/accounts/" + encodeURIComponent(id));
  return (
    <Load state={state}>
      {(a) => (
        <>
          <Card
            title={a.account_id}
            note={
              a.loan_type +
              " · " +
              a.region +
              " · Originated " +
              a.origination_date
            }
          >
            <div className="stats embedded">
              <Stat
                label="Estimated default risk"
                value={pct(a.score)}
                sub={a.risk_band + " · month-three score"}
              />
              <Stat
                label="Outstanding balance"
                value={usd(a.exposure)}
                sub="Month 12"
              />
              <Stat
                label="Collections actions"
                value={integer(a.collection_actions)}
                sub={usd(a.recovered) + " recovered"}
              />
            </div>
            <h3>Key score drivers</h3>
            <p>
              Largest contributions relative to the training average. Positive
              log-odds raise the estimate.
            </p>
            <Table
              heads={["Feature", "Account value", "Log-odds effect"]}
              rows={a.drivers.slice(0, 3).map((d) => [
                d.feature,
                Number(d.value).toLocaleString("en-US", {
                  maximumFractionDigits: 3,
                }),
                (d.effect >= 0 ? "+" : "") + d.effect.toFixed(3),
              ])}
            />
          </Card>
          <Card title="Repayment history" note="Monthly installments in USD">
            <Table
              heads={["Month", "Scheduled", "Paid", "Days past due"]}
              rows={a.payments.map((p) => [
                p.payment_month,
                usd(p.emi_due),
                usd(p.emi_paid),
                p.days_past_due,
              ])}
            />
          </Card>
        </>
      )}
    </Load>
  );
}
function Accounts({ query, selected, setSelected }) {
  const [search, setSearch] = useState(""),
    [offset, setOffset] = useState(0);
  const state = useData(
    "/api/accounts?" +
      query +
      "&offset=" +
      offset +
      "&search=" +
      encodeURIComponent(search),
  );
  if (selected)
    return (
      <>
        <button className="back" onClick={() => setSelected("")}>
          ‹ All accounts
        </button>
        <AccountDetail id={selected} />
      </>
    );
  return (
    <Card title="Account directory" note="Highest model scores first">
      <label>
        Find account
        <input
          value={search}
          placeholder="Search account ID"
          onChange={(e) => {
            setSearch(e.target.value);
            setOffset(0);
          }}
        />
      </label>
      <Load state={state}>
        {(v) => (
          <>
            <Table
              heads={[
                "Account",
                "Loan type",
                "Region",
                "Risk score",
                "Segment",
                "Exposure",
              ]}
              rows={v.rows.map((a) => [
                <button
                  className="link"
                  onClick={() => setSelected(a.account_id)}
                >
                  {a.account_id}
                </button>,
                a.loan_type,
                a.region,
                pct(a.score),
                a.risk_band,
                usd(a.exposure),
              ])}
            />
            <Pager offset={offset} set={setOffset} total={v.total} />
          </>
        )}
      </Load>
    </Card>
  );
}
function Flags({ query, openAccount }) {
  const [status, setStatus] = useState("Pending"),
    [offset, setOffset] = useState(0),
    [tick, setTick] = useState(0),
    [msg, setMsg] = useState("");
  const state = useData(
    "/api/flags?" + query + "&status=" + status + "&offset=" + offset,
    tick,
  );
  async function save(id, decision) {
    try {
      await api("/api/flags/" + id, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision }),
      });
      setMsg(id + " marked " + decision.toLowerCase() + ".");
      setOffset(0);
      setTick((n) => n + 1);
    } catch (e) {
      setMsg(e.message);
    }
  }
  return (
    <>
      <Card
        title="Repayment spike rule"
        note="Triggered when month 12 is at least 30 days late and at least 20 days above the account’s months 1–11 average."
      >
        <p>
          A posting delay can create a false alert. Gradual deterioration can
          stay below the threshold. Open the account, inspect its payment
          history, then confirm or dismiss the flag.
        </p>
      </Card>
      <Card
        title="Review queue"
        extra={
          <Select
            label="Review status"
            value={status}
            items={["Pending", "Confirmed", "Dismissed", "All"].map((v) => [
              v,
              v,
            ])}
            onChange={(v) => {
              setStatus(v);
              setOffset(0);
            }}
          />
        }
      >
        {msg && <p role="status">{msg}</p>}
        <Load state={state}>
          {(v) => (
            <>
              <Table
                heads={[
                  "Account",
                  "Prior avg. DPD",
                  "Month 12 DPD",
                  "Increase",
                  "Status",
                  "Decision",
                ]}
                rows={v.rows.map((a) => [
                  <button
                    className="link"
                    onClick={() => openAccount(a.account_id)}
                  >
                    {a.account_id}
                  </button>,
                  a.prior_dpd.toFixed(1),
                  a.latest_dpd,
                  "+" + a.change_dpd.toFixed(1),
                  a.decision,
                  <div className="actions">
                    <button onClick={() => save(a.account_id, "Confirmed")}>
                      Confirm
                    </button>
                    <button onClick={() => save(a.account_id, "Dismissed")}>
                      Dismiss
                    </button>
                  </div>,
                ])}
              />
              <Pager offset={offset} set={setOffset} total={v.total} />
            </>
          )}
        </Load>
      </Card>
    </>
  );
}
function Ask({ region, loan, enabled }) {
  const [q, setQ] = useState(""),
    [a, setA] = useState(null),
    [busy, setBusy] = useState(false);
  const choices = [
    "Which loan type has the highest default rate?",
    "What is the outstanding exposure by region?",
    "How many customers are in the portfolio?",
  ];
  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setA(null);
    try {
      const question = q.trim();
      const response = await api("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question, region, loan_type: loan }),
      });
      setA({ ...response, question });
    } catch (e) {
      setA({ answer: e.message });
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Card
        title="Portfolio question"
        note="Ask about account counts, observed defaults or outstanding balances. The current filters apply."
      >
        <div className="examples">
          {choices.map((s) => (
            <button key={s} onClick={() => setQ(s)}>
              {s}
            </button>
          ))}
        </div>
        <form onSubmit={submit}>
          <label>
            Your question
            <textarea
              maxLength={500}
              required
              minLength={2}
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder="Which loan type has the highest default rate?"
            />
          </label>
          <button
            className="primary"
            disabled={busy || !enabled || q.trim().length < 2}
          >
            {busy ? "Calculating…" : "Ask the portfolio"}
          </button>
        </form>
        {!enabled && (
          <p role="status">
            Groq is offline. Set GROQ_API_KEY on the server and refresh this
            page.
          </p>
        )}
      </Card>
      {a && (
        <Card title="Answer" note={a.question}>
          <p className="answer">{a.answer}</p>
          {a.source && (
            <>
              {a.evidence && (
                <Table
                  heads={[
                    dims[a.group_by] || "Scope",
                    a.measure,
                    ...(a.metric === "default_rate"
                      ? ["Defaults", "Accounts"]
                      : []),
                  ]}
                  rows={a.evidence.map((row) => [
                    row.segment,
                    row.figure,
                    ...(a.metric === "default_rate"
                      ? [integer(row.defaults), integer(row.accounts)]
                      : []),
                  ])}
                />
              )}
              <p>
                <b>Source</b> · {a.source}
              </p>
              <p>
                <b>Filters</b> ·{" "}
                {Object.entries(a.filters)
                  .map(([k, v]) => dims[k] + " = " + v)
                  .join(", ") || "Full portfolio"}
              </p>
            </>
          )}
        </Card>
      )}
      <Card title="Analyst review">
        <p>
          Submitting a question triggers Groq to select a metric and grouping.
          SQL calculates the answer. A misread grouping can produce a valid
          figure for the wrong question. An overly cautious decline can miss a
          valid question. Check the scope and figures against the portfolio view
          before using them.
        </p>
      </Card>
    </>
  );
}
function Models({ model }) {
  return (
    <>
      <Card
        title="Held-out performance"
        note={
          integer(model.test_accounts) +
          " accounts · " +
          integer(model.test_customers) +
          " customers · customer-disjoint split"
        }
      >
        <Table
          heads={["Model", "AUC", "KS", "Gini"]}
          rows={model.metrics.map((m) => [
            m.model,
            m.auc.toFixed(3),
            m.ks.toFixed(3),
            m.gini.toFixed(3),
          ])}
        />
        <p>
          The dashboard uses logistic regression. Each coefficient gives an
          auditable contribution to the score. The challenger is a depth-four
          decision tree.
        </p>
      </Card>
      <Card
        title="Feature importance"
        note="Logistic coefficients per training standard deviation; tree shares of impurity reduction"
      >
        <Table
          heads={["Feature", "Logistic coefficient", "Tree importance"]}
          rows={[...model.importance]
            .sort((a, b) => Math.abs(b.coefficient) - Math.abs(a.coefficient))
            .map((i) => [
              i.feature,
              i.coefficient.toFixed(3),
              pct(i.tree_importance),
            ])}
        />
      </Card>
      <Card title="Interpretation and monitoring">
        <p>
          Month-three features use early repayments, dated bureau records and
          origination inputs. The target has no event date, so these results
          measure retrospective separation. The score bands are lower below 10%,
          watch from 10% to below 30%, and elevated from 30%.
        </p>
        <p>
          Each month, compare score and input distributions, missingness and
          segment mix with training. When outcomes mature, check AUC, KS, Gini,
          calibration and observed defaults per band. Investigate deterioration
          by vintage and segment before retraining.
        </p>
      </Card>
    </>
  );
}
function App() {
  const settings = useData("/api/settings"),
    [view, setView] = useState(0),
    [region, setRegion] = useState(""),
    [loan, setLoan] = useState(""),
    [dim, setDim] = useState("loan_type"),
    [selected, setSelected] = useState("");
  const query = new URLSearchParams({ region, loan_type: loan }).toString();
  function navigate(i) {
    setView(i);
    setSelected("");
    window.scrollTo(0, 0);
  }
  return (
    <div className="shell">
      <aside>
        <div className="brand">
          <img src="/static/mark.svg" alt="" />
          <b>Ledgerline</b>
        </div>
        <div className="railLabel">WORKSPACE</div>
        <nav>
          {views.map((v, i) => (
            <button
              key={v}
              aria-current={i === view ? "page" : undefined}
              onClick={() => navigate(i)}
            >
              <span aria-hidden="true">{icons[i]}</span>
              {v}
            </button>
          ))}
        </nav>
        <div className="railfoot">
          <i /> Synthetic banking data
        </div>
      </aside>
      <main>
        <div className="crumb">
          Credit risk <span>/</span> {views[view]}
        </div>
        <header>
          <h1>{views[view]}</h1>
          <p>{descriptions[view]}</p>
        </header>
        <Load state={settings}>
          {(s) => (
            <>
              {view !== 4 && (
                <div className="filters">
                  <Select
                    label="Region"
                    all="All regions"
                    value={region}
                    items={s.choices.region.map((v) => [v, v])}
                    onChange={(v) => {
                      setRegion(v);
                      setSelected("");
                    }}
                  />
                  <Select
                    label="Loan type"
                    all="All loan types"
                    value={loan}
                    items={s.choices.loan_type.map((v) => [v, v])}
                    onChange={(v) => {
                      setLoan(v);
                      setSelected("");
                    }}
                  />
                  {(region || loan) && (
                    <button
                      onClick={() => {
                        setRegion("");
                        setLoan("");
                        setSelected("");
                      }}
                    >
                      Reset filters
                    </button>
                  )}
                </div>
              )}
              {view === 0 && (
                <Overview query={query} dim={dim} setDim={setDim} />
              )}
              {view === 1 && (
                <Accounts
                  key={query}
                  query={query}
                  selected={selected}
                  setSelected={setSelected}
                />
              )}
              {view === 2 && (
                <Flags
                  key={query}
                  query={query}
                  openAccount={(id) => {
                    navigate(1);
                    setSelected(id);
                  }}
                />
              )}
              {view === 3 && (
                <Ask
                  key={query}
                  region={region}
                  loan={loan}
                  enabled={s.ask_enabled}
                />
              )}
              {view === 4 && <Models model={s.model} />}
            </>
          )}
        </Load>
      </main>
    </div>
  );
}
createRoot(document.getElementById("root")).render(<App />);

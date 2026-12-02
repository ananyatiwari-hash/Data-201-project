"""
NYC 311 Service Requests dashboard (DATA 201 final project).

Every chart runs a live SQL query against the MySQL database nyc_311_database.
Run once before starting:
    1. SQL Analysis/Advanced/05_ananya_advanced_analysis.sql   (creates the view + indexes)
    2. dashboard/dashboard_setup.sql                            (creates the summary tables)
(dashboard_setup.sql takes about 20 minutes on the 22.7M-row v1.1 database.)
Then:
    pip install -r requirements.txt
    python app.py
and open http://127.0.0.1:8050 in a browser.
"""

import os
import decimal
import getpass
import numbers
from datetime import date, timedelta
from functools import lru_cache

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
from dash import Dash, dcc, html, Input, Output
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

import godwin_charts

# ---------------------------------------------------------------- database

DB_USER = os.environ.get("DB_USER", "root")
DB_HOST = os.environ.get("DB_HOST", "127.0.0.1")
DB_PORT = int(os.environ.get("DB_PORT", "3306"))
DB_NAME = os.environ.get("DB_NAME", "nyc_311_database")
DB_PASSWORD = os.environ.get("DB_PASSWORD")
if DB_PASSWORD is None:
    DB_PASSWORD = getpass.getpass(f"MySQL password for {DB_USER}@{DB_HOST}: ")

engine = create_engine(
    URL.create("mysql+pymysql", username=DB_USER, password=DB_PASSWORD,
               host=DB_HOST, port=DB_PORT, database=DB_NAME),
    pool_pre_ping=True,
)


@lru_cache(maxsize=512)
def _cached_query(sql, frozen_params):
    with engine.connect() as conn:
        return pd.read_sql(text(sql), conn, params=dict(frozen_params))


def run_query(sql, params=None):
    """Run a SQL query and return a DataFrame. Results are cached per filter combination."""
    return _cached_query(sql, tuple(sorted((params or {}).items()))).copy()


def build_filters(start_date, end_date, borough, agency, date_col="RequestDate", monthly=False):
    """Turn the filter bar into a SQL WHERE clause plus its parameters."""
    start = date.fromisoformat(start_date[:10]) if start_date else date(2020, 1, 1)
    end = date.fromisoformat(end_date[:10]) if end_date else date(2020, 12, 31)
    if monthly:  # dash_hourly stores the first day of each month
        start = start.replace(day=1)
    params = {"start": start.isoformat(), "end_excl": (end + timedelta(days=1)).isoformat()}
    clauses = [f"{date_col} >= :start", f"{date_col} < :end_excl"]
    if borough and borough != "ALL":
        clauses.append("Borough = :borough")
        params["borough"] = borough
    if agency and agency != "ALL":
        clauses.append("AgencyCode = :agency")
        params["agency"] = agency
    return " AND ".join(clauses), params


# ---------------------------------------------------------------- look and feel

FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'
INK, INK2, GRID, AXIS = "#191919", "#666666", "#e7e7e7", "#c2c2c2"
BLUE = "#257de0"
RED = "#ec4647"
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
SEQ_BLUE = [[0, "#f4f8fe"], [0.15, "#cce3fd"], [0.35, "#84b9f3"], [0.55, "#338ced"],
            [0.75, "#1b64be"], [1, "#0e3d7e"]]
DIVERGING = [[0, "#1757ac"], [0.25, "#84b9f3"], [0.5, "#efefef"], [0.75, "#f4a3a3"], [1, "#b42324"]]
BOROUGHS = ["BRONX", "BROOKLYN", "MANHATTAN", "QUEENS", "STATEN ISLAND"]


def style(fig, height=380, **layout):
    legend = {"font": {"color": INK2}, **layout.pop("legend", {})}
    margin = {"l": 10, "r": 20, "t": 10, "b": 10, **layout.pop("margin", {})}
    fig.update_layout(
        template="plotly_white", height=height, font=dict(family=FONT, color=INK, size=13),
        margin=margin, paper_bgcolor="white", plot_bgcolor="white",
        hoverlabel=dict(bgcolor="white", font=dict(family=FONT, color=INK)),
        legend=legend, **layout)
    fig.update_xaxes(gridcolor=GRID, linecolor=AXIS, tickfont=dict(color=INK2), title_font=dict(color=INK2))
    fig.update_yaxes(gridcolor=GRID, linecolor=AXIS, tickfont=dict(color=INK2), title_font=dict(color=INK2))
    return fig


def same_case(df, col="Problem"):
    """MySQL groups text case-insensitively ('PLUMBING' = 'Plumbing') but may return either spelling
    from row to row, so give every row of one group the same spelling before pandas pivots it."""
    if df.empty:
        return df
    first = {}
    for v in df[col]:
        first.setdefault(str(v).lower(), v)
    df[col] = [first[str(v).lower()] for v in df[col]]
    return df


def empty_fig(message="No data for these filters"):
    fig = go.Figure()
    fig.add_annotation(text=message, showarrow=False, font=dict(color=INK2, size=14))
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    return style(fig, height=300)


def problem_colors(problems):
    """Fixed colour per complaint type: the 8 biggest types citywide keep their slot under any filter."""
    colours, used = {}, set()
    for p in problems:
        if p in TOP_PROBLEM_COLOURS:
            colours[p] = TOP_PROBLEM_COLOURS[p]
            used.add(colours[p])
    spare = [c for c in SERIES if c not in used]
    for p in problems:
        if p not in colours:
            colours[p] = spare.pop(0) if spare else "#8c8c8c"
    return colours


def fmt(v, col=""):
    """Format a table cell: thousands separators, at most 2 decimals, blank for NULL."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return ""
    if col.endswith(("Year", "Month", "Hour")) and isinstance(v, numbers.Real):
        return str(int(v))
    if isinstance(v, numbers.Integral):
        return f"{v:,}"
    if isinstance(v, (numbers.Real, decimal.Decimal)):
        v = float(v)
        return f"{v:,.0f}" if v.is_integer() else f"{v:,.2f}"
    return str(v)


def sql_and_data(sql, params, df, max_rows=25):
    """Collapsible block showing the exact SQL that ran and the rows it returned."""
    shown = df.head(max_rows)
    table = html.Table(
        [html.Thead(html.Tr([html.Th(c) for c in shown.columns]))] +
        [html.Tbody([html.Tr([html.Td(fmt(v, c)) for v, c in zip(row, shown.columns)])
                     for row in shown.itertuples(index=False)])],
        className="data-table")
    note = f"Showing {len(shown)} of {len(df)} rows." if len(df) > max_rows else f"{len(df)} rows."
    return html.Details([
        html.Summary("Show SQL and data"),
        html.Pre(sql.strip(), className="sql"),
        html.P("Parameters: " + ", ".join(f"{k} = {v}" for k, v in params.items()), className="params"),
        table, html.P(note, className="params"),
    ])


def card(card_id, title, subtitle, controls=None, wide=False):
    return html.Div(className="card wide" if wide else "card", children=[
        html.H3(title),
        html.P(subtitle, className="subtitle"),
        html.Div(controls, className="controls") if controls else None,
        dcc.Loading(dcc.Graph(id=f"{card_id}-graph", config={"displaylogo": False}), type="dot"),
        html.Div(id=f"{card_id}-sql"),
    ])


# ---------------------------------------------------------------- startup lookups

AGENCIES = run_query("SELECT AgencyCode, AgencyName FROM agency ORDER BY AgencyCode")
TOP_PROBLEMS = run_query(
    "SELECT Problem, SUM(Requests) AS Requests FROM dash_daily GROUP BY Problem ORDER BY Requests DESC LIMIT 8")
TOP_PROBLEM_COLOURS = dict(zip(TOP_PROBLEMS["Problem"], SERIES))
DATE_RANGE = run_query("SELECT MIN(RequestDate) AS lo, MAX(RequestDate) AS hi, "
                       "SUM(Requests) AS total FROM dash_daily").iloc[0]

FILTERS = [Input("date-range", "start_date"), Input("date-range", "end_date"),
           Input("borough", "value"), Input("agency", "value")]

# ---------------------------------------------------------------- layout

app = Dash(__name__, title="NYC 311 Dashboard")

filter_bar = html.Div(className="filters", children=[
    html.Div([html.Label("Created date"),
              dcc.DatePickerRange(id="date-range", min_date_allowed=DATE_RANGE["lo"],
                                  max_date_allowed=DATE_RANGE["hi"],
                                  start_date=os.environ.get("DEFAULT_START", "2020-01-01"),
                                  end_date=os.environ.get("DEFAULT_END", "2020-12-31"), display_format="MMM D, YYYY")]),
    html.Div([html.Label("Borough"),
              dcc.Dropdown(id="borough", clearable=False, value="ALL",
                           options=[{"label": "All boroughs", "value": "ALL"}] +
                                   [{"label": b.title(), "value": b} for b in BOROUGHS])],
             className="dd"),
    html.Div([html.Label("Agency"),
              dcc.Dropdown(id="agency", clearable=False, value="ALL",
                           options=[{"label": "All agencies", "value": "ALL"}] +
                                   [{"label": f"{r.AgencyCode} - {r.AgencyName}", "value": r.AgencyCode}
                                    for r in AGENCIES.itertuples()])],
             className="dd wide-dd"),
])

ananya_tab = html.Div(className="grid", children=[
    card("monthly", "How did request volume change month to month?",
         "A1 · monthly totals and month-over-month change (LAG window function)", wide=True),
    card("channels", "How do New Yorkers submit requests?",
         "B1 · share of requests by channel (scalar subquery for the total)"),
    card("agency", "Which agencies take longest to close requests?",
         "B2 · average days to close, log scale (JOIN, WHERE, GROUP BY, HAVING)",
         controls=[html.Label("Minimum closed requests (HAVING)"),
                   dcc.RadioItems(id="agency-min", value=1000, inline=True,
                                  options=[{"label": f" {v:,}", "value": v} for v in (100, 1000, 10000)])]),
    card("topn", "What are the top complaints in each borough?",
         "A2 · top N per borough (CTE used twice in a self-join + HAVING COUNT(*) <= N)", wide=True,
         controls=[html.Label("Top N"),
                   dcc.Slider(id="topn-n", min=1, max=5, step=1, value=3,
                              marks={i: str(i) for i in range(1, 6)})]),
    card("ratio", "Do some boroughs wait longer for the same agency?",
         "A3 · borough average close time ÷ agency's citywide average (CTEs); compares all boroughs, so the borough filter is not applied"),
    card("hours", "When in the day does each complaint peak?",
         "A4 · share of each complaint's requests by hour (SUM() OVER PARTITION BY)",
         controls=[html.Label("Complaint types shown"),
                   dcc.Slider(id="hours-k", min=5, max=15, step=5, value=10,
                              marks={5: "5", 10: "10", 15: "15"})]),
    card("daily", "Which complaints spiked, and when?",
         "A5 · daily requests for the 5 largest complaint types (built on the v_request_detail view + date index)",
         wide=True),
])

app.layout = html.Div(className="page", children=[
    html.Header([
        html.H1("NYC 311 Service Requests"),
        html.P("DATA 201 final project · Ananya Tiwari & Godwin Otabor · every chart queries MySQL "
               "(nyc_311_database) live"),
    ]),
    filter_bar,
    html.Div(id="kpis", className="kpis"),
    dcc.Tabs(className="tabs", children=[
        dcc.Tab(label="Ananya's analysis", children=ananya_tab),
        dcc.Tab(label="Godwin's analysis", children=html.Div(className="grid", children=godwin_charts.layout(card))),
    ]),
    html.Footer(f"Data: NYC Open Data, 311 Service Requests from 2020 to Present (erm2-nwe9). "
                f"{int(DATE_RANGE['total']):,} requests created {DATE_RANGE['lo']:%b %d, %Y} "
                f"to {DATE_RANGE['hi']:%b %d, %Y}."),
])

# ---------------------------------------------------------------- callbacks


@app.callback(Output("kpis", "children"), *FILTERS)
def update_kpis(start, end, borough, agency):
    where, params = build_filters(start, end, borough, agency)
    sql = f"""
SELECT SUM(Requests) AS Requests,
       SUM(OpenRequests) AS OpenRequests,
       SUM(TotalHoursToClose) / SUM(ClosedValid) AS AvgHoursToClose,
       COUNT(DISTINCT AgencyCode) AS Agencies
FROM dash_daily
WHERE {where}"""
    r = run_query(sql, params).iloc[0]
    total = int(r["Requests"] or 0)
    tiles = [
        ("Requests", f"{total:,}"),
        ("Still open", f"{int(r['OpenRequests'] or 0):,}"),
        ("Average time to close", "-" if pd.isna(r["AvgHoursToClose"]) else
         f"{float(r['AvgHoursToClose']) / 24:,.1f} days"),
        ("Agencies involved", f"{int(r['Agencies'] or 0)}"),
    ]
    return [html.Div([html.P(label), html.Strong(value)], className="kpi") for label, value in tiles]


@app.callback(Output("monthly-graph", "figure"), Output("monthly-sql", "children"), *FILTERS)
def update_monthly(start, end, borough, agency):
    where, params = build_filters(start, end, borough, agency)
    sql = f"""
SELECT RequestYear, RequestMonth, TotalRequests,
       LAG(TotalRequests) OVER (ORDER BY RequestYear, RequestMonth) AS PrevMonthRequests,
       ROUND(100 * (TotalRequests - LAG(TotalRequests) OVER (ORDER BY RequestYear, RequestMonth))
             / LAG(TotalRequests) OVER (ORDER BY RequestYear, RequestMonth), 1) AS PctChange
FROM (
    SELECT YEAR(RequestDate) AS RequestYear, MONTH(RequestDate) AS RequestMonth,
           SUM(Requests) AS TotalRequests
    FROM dash_daily
    WHERE {where}
    GROUP BY YEAR(RequestDate), MONTH(RequestDate)
) AS monthly
ORDER BY RequestYear, RequestMonth"""
    df = run_query(sql, params)
    if df.empty:
        return empty_fig(), sql_and_data(sql, params, df)
    df["Month"] = pd.to_datetime(dict(year=df.RequestYear, month=df.RequestMonth, day=1))
    # the data's last month may be cut short (v1.1 ends on Oct 1, 2026): leave it out of the trend
    last_day = pd.Timestamp(DATE_RANGE["hi"])
    if last_day != last_day + pd.offsets.MonthEnd(0):
        df = df[df.Month < last_day.replace(day=1)]
        if df.empty:
            return empty_fig("Only a partial month in this range"), sql_and_data(sql, params, df)
    df["TotalRequests"] = df["TotalRequests"].astype(float)
    df["PctChange"] = pd.to_numeric(df["PctChange"], errors="coerce")
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.62, 0.38], vertical_spacing=0.08,
                        subplot_titles=("Requests per month", "Change from previous month (%)"))
    fig.add_trace(go.Scatter(x=df.Month, y=df.TotalRequests, mode="lines+markers", name="Requests",
                             line=dict(color=BLUE, width=2), marker=dict(size=8),
                             hovertemplate="%{x|%B %Y}<br>%{y:,.0f} requests<extra></extra>"), 1, 1)
    fig.add_trace(go.Bar(x=df.Month, y=df.PctChange, name="% change",
                         marker=dict(color=[BLUE if v >= 0 else RED for v in df.PctChange.fillna(0)],
                                     cornerradius=4),
                         hovertemplate="%{x|%B %Y}<br>%{y:+.1f}% vs previous month<extra></extra>"), 2, 1)
    peak = df.loc[df.TotalRequests.idxmax()]
    fig.add_annotation(x=peak.Month, y=peak.TotalRequests, row=1, col=1, text=f"Peak: {peak.Month:%b %Y}",
                       showarrow=True, arrowhead=0, ay=-28, font=dict(color=INK2))
    style(fig, height=470, showlegend=False, margin=dict(t=36))
    fig.update_annotations(font=dict(color=INK2, size=13))
    return fig, sql_and_data(sql, params, df.drop(columns="Month"))


@app.callback(Output("channels-graph", "figure"), Output("channels-sql", "children"), *FILTERS)
def update_channels(start, end, borough, agency):
    where, params = build_filters(start, end, borough, agency)
    sql = f"""
SELECT Channel,
       SUM(Requests) AS TotalRequests,
       ROUND(100 * SUM(Requests) / (SELECT SUM(Requests) FROM dash_daily WHERE {where}), 2) AS PctOfAllRequests
FROM dash_daily
WHERE {where}
GROUP BY Channel
ORDER BY TotalRequests DESC"""
    df = run_query(sql, params)
    if df.empty:
        return empty_fig(), sql_and_data(sql, params, df)
    df = df.iloc[::-1]
    fig = go.Figure(go.Bar(
        x=df.PctOfAllRequests, y=df.Channel.str.title(), orientation="h",
        marker=dict(color=BLUE, cornerradius=4), text=[f"{v:.1f}%" for v in df.PctOfAllRequests],
        textposition="outside", cliponaxis=False, textfont=dict(color=INK),
        customdata=df.TotalRequests,
        hovertemplate="%{y}<br>%{x:.2f}% of requests<br>%{customdata:,.0f} requests<extra></extra>"))
    style(fig, xaxis_title="% of requests", bargap=0.35)
    fig.update_xaxes(range=[0, float(df.PctOfAllRequests.max()) * 1.18])
    return fig, sql_and_data(sql, params, df.iloc[::-1])


@app.callback(Output("agency-graph", "figure"), Output("agency-sql", "children"),
              *FILTERS, Input("agency-min", "value"))
def update_agency(start, end, borough, agency, min_closed):
    where, params = build_filters(start, end, borough, agency)
    params["min_closed"] = min_closed
    sql = f"""
SELECT d.AgencyCode, a.AgencyName,
       SUM(d.ClosedValid) AS ClosedRequests,
       ROUND(SUM(d.TotalHoursToClose) / SUM(d.ClosedValid), 1) AS AvgHoursToClose,
       ROUND(MAX(d.MaxHoursToClose) / 24, 1) AS MaxDaysToClose
FROM dash_daily AS d
JOIN agency AS a ON d.AgencyCode = a.AgencyCode
WHERE {where.replace('AgencyCode', 'd.AgencyCode')}
GROUP BY d.AgencyCode, a.AgencyName
HAVING SUM(d.ClosedValid) >= :min_closed
ORDER BY AvgHoursToClose DESC"""
    df = run_query(sql, params)
    if df.empty:
        return empty_fig("No agency meets the minimum for these filters"), sql_and_data(sql, params, df)
    df["AvgDays"] = df.AvgHoursToClose.astype(float) / 24
    df = df.iloc[::-1]
    fig = go.Figure(go.Bar(
        x=df.AvgDays, y=df.AgencyCode, orientation="h", marker=dict(color=BLUE, cornerradius=4),
        customdata=df[["AgencyName", "ClosedRequests", "AvgHoursToClose", "MaxDaysToClose"]].values,
        hovertemplate="<b>%{customdata[0]}</b><br>%{customdata[1]:,} closed requests<br>"
                      "Average %{customdata[2]:,.1f} hours (%{x:,.1f} days)<br>"
                      "Longest %{customdata[3]:,.0f} days<extra></extra>"))
    style(fig, height=max(320, 26 * len(df) + 80), xaxis_title="Average days to close (log scale)", bargap=0.3)
    fig.update_xaxes(type="log", tickvals=[0.1, 1, 10, 100, 1000],
                     ticktext=["0.1", "1", "10", "100", "1,000"])
    return fig, sql_and_data(sql, params, df.iloc[::-1].drop(columns="AvgDays"))


@app.callback(Output("topn-graph", "figure"), Output("topn-sql", "children"),
              *FILTERS, Input("topn-n", "value"))
def update_topn(start, end, borough, agency, n):
    where, params = build_filters(start, end, borough, agency)
    params["n"] = n
    sql = f"""
WITH borough_problem AS (
    SELECT Borough, Problem, SUM(Requests) AS TotalRequests
    FROM dash_daily
    WHERE {where}
      AND Borough IN ('BRONX', 'BROOKLYN', 'MANHATTAN', 'QUEENS', 'STATEN ISLAND')
    GROUP BY Borough, Problem
)
SELECT a.Borough, a.Problem, a.TotalRequests, COUNT(*) AS RankInBorough
FROM borough_problem AS a
JOIN borough_problem AS b
    ON b.Borough = a.Borough
   AND b.TotalRequests >= a.TotalRequests
GROUP BY a.Borough, a.Problem, a.TotalRequests
HAVING COUNT(*) <= :n
ORDER BY a.Borough, RankInBorough"""
    df = run_query(sql, params)
    if df.empty:
        return empty_fig(), sql_and_data(sql, params, df)
    df = same_case(df)
    boroughs = [b for b in BOROUGHS if b in set(df.Borough)]
    colours = problem_colors(list(dict.fromkeys(df.sort_values("TotalRequests", ascending=False).Problem)))
    fig = make_subplots(rows=len(boroughs), cols=1, shared_xaxes=True, vertical_spacing=0.25 / len(boroughs),
                        subplot_titles=[b.title() for b in boroughs])
    for i, b in enumerate(boroughs, start=1):
        sub = df[df.Borough == b].sort_values("RankInBorough", ascending=False)
        fig.add_trace(go.Bar(
            x=sub.TotalRequests, y=[f"#{r}  {p}" for r, p in zip(sub.RankInBorough, sub.Problem)],
            orientation="h", marker=dict(color=[colours[p] for p in sub.Problem], cornerradius=4),
            text=[f"{v:,.0f}" for v in sub.TotalRequests], textposition="outside", cliponaxis=False,
            textfont=dict(color=INK), showlegend=False,
            hovertemplate=f"<b>{b.title()}</b><br>" + "%{y}<br>%{x:,.0f} requests<extra></extra>"), i, 1)
    style(fig, height=len(boroughs) * (34 * n + 46) + 50, bargap=0.25, margin=dict(t=28, r=70))
    fig.update_xaxes(tickformat="~s")
    fig.update_yaxes(tickfont=dict(color=INK, size=12))
    fig.update_annotations(font=dict(color=INK, size=13), x=0, xanchor="left")
    return fig, sql_and_data(sql, params, df)


@app.callback(Output("ratio-graph", "figure"), Output("ratio-sql", "children"), *FILTERS)
def update_ratio(start, end, borough, agency):
    where, params = build_filters(start, end, "ALL", agency)  # needs every borough to compare
    sql = f"""
WITH borough_agency AS (
    SELECT AgencyCode, Borough,
           SUM(ClosedValid) AS ClosedRequests,
           SUM(TotalHoursToClose) / SUM(ClosedValid) AS BoroughAvgHours
    FROM dash_daily
    WHERE {where}
      AND Borough IN ('BRONX', 'BROOKLYN', 'MANHATTAN', 'QUEENS', 'STATEN ISLAND')
    GROUP BY AgencyCode, Borough
    HAVING SUM(ClosedValid) >= 1000
),
agency_city AS (
    SELECT AgencyCode, SUM(TotalHoursToClose) / SUM(ClosedValid) AS CityAvgHours
    FROM dash_daily
    WHERE {where}
      AND Borough IN ('BRONX', 'BROOKLYN', 'MANHATTAN', 'QUEENS', 'STATEN ISLAND')
    GROUP BY AgencyCode
)
SELECT b.AgencyCode, b.Borough, b.ClosedRequests,
       ROUND(b.BoroughAvgHours, 1) AS BoroughAvgHours,
       ROUND(c.CityAvgHours, 1) AS CityAvgHours,
       ROUND(b.BoroughAvgHours / c.CityAvgHours, 2) AS TimesCityAvg
FROM borough_agency AS b
JOIN agency_city AS c ON b.AgencyCode = c.AgencyCode
ORDER BY b.AgencyCode, b.Borough"""
    df = run_query(sql, params)
    df = df[df.TimesCityAvg.notna() & (df.TimesCityAvg > 0)]
    if df.empty:
        return empty_fig("Not enough closed requests (1,000 per borough) for these filters"), \
            sql_and_data(sql, params, df)
    df["TimesCityAvg"] = df.TimesCityAvg.astype(float)
    grid = df.pivot(index="AgencyCode", columns="Borough", values="TimesCityAvg").reindex(columns=BOROUGHS)
    grid = grid.loc[grid.max(axis=1).sort_values().index]
    z = np.log2(grid.values.astype(float))
    fig = go.Figure(go.Heatmap(
        z=z, x=[b.title() for b in grid.columns], y=grid.index, zmid=0, zmin=-1.5, zmax=1.5,
        colorscale=DIVERGING, xgap=2, ygap=2,
        text=[[("" if pd.isna(v) else f"{v:.2f}×") for v in row] for row in grid.values],
        texttemplate="%{text}", textfont=dict(size=12),
        hovertemplate="%{y} in %{x}<br>%{text} the agency's citywide average<extra></extra>",
        colorbar=dict(title=dict(text="vs city", font=dict(color=INK2)), tickvals=[-1, 0, 1],
                      ticktext=["½× (faster)", "1×", "2× (slower)"], tickfont=dict(color=INK2))))
    style(fig, height=max(340, 30 * len(grid) + 90))
    fig.update_xaxes(side="top", showgrid=False)
    fig.update_yaxes(showgrid=False)
    return fig, sql_and_data(sql, params, df)


@app.callback(Output("hours-graph", "figure"), Output("hours-sql", "children"),
              *FILTERS, Input("hours-k", "value"))
def update_hours(start, end, borough, agency, k):
    where, params = build_filters(start, end, borough, agency, date_col="RequestMonth", monthly=True)
    params["k"] = k
    sql = f"""
SELECT Problem, RequestHour, HourRequests, PctOfProblem
FROM (
    SELECT Problem, RequestHour, HourRequests, PctOfProblem,
           DENSE_RANK() OVER (ORDER BY ProblemTotal DESC, Problem) AS SizeRank
    FROM (
        SELECT Problem, RequestHour,
               SUM(Requests) AS HourRequests,
               SUM(SUM(Requests)) OVER (PARTITION BY Problem) AS ProblemTotal,
               ROUND(100 * SUM(Requests) / SUM(SUM(Requests)) OVER (PARTITION BY Problem), 2) AS PctOfProblem
        FROM dash_hourly
        WHERE {where}
        GROUP BY Problem, RequestHour
    ) AS by_hour
) AS ranked
WHERE SizeRank <= :k
ORDER BY SizeRank, RequestHour"""
    df = run_query(sql, params)
    if df.empty:
        return empty_fig(), sql_and_data(sql, params, df)
    df = same_case(df)
    order = list(dict.fromkeys(df.Problem))
    grid = df.pivot(index="Problem", columns="RequestHour", values="PctOfProblem").reindex(
        index=order[::-1], columns=range(24)).astype(float)
    hour_labels = [f"{h % 12 or 12}{'am' if h < 12 else 'pm'}" for h in range(24)]
    fig = go.Figure(go.Heatmap(
        z=grid.values, x=hour_labels, y=grid.index, colorscale=SEQ_BLUE, xgap=2, ygap=2,
        hovertemplate="%{y}<br>%{x}: %{z:.1f}% of this complaint's requests<extra></extra>",
        colorbar=dict(title=dict(text="% of type", font=dict(color=INK2)), tickfont=dict(color=INK2))))
    style(fig, height=max(340, 28 * len(grid) + 90))
    fig.update_xaxes(showgrid=False, tickangle=0, dtick=3)
    fig.update_yaxes(showgrid=False)
    return fig, sql_and_data(sql, params, df)


@app.callback(Output("daily-graph", "figure"), Output("daily-sql", "children"), *FILTERS)
def update_daily(start, end, borough, agency):
    where, params = build_filters(start, end, borough, agency)
    sql = f"""
WITH top_problems AS (
    SELECT Problem
    FROM dash_daily
    WHERE {where}
    GROUP BY Problem
    ORDER BY SUM(Requests) DESC
    LIMIT 5
)
SELECT d.RequestDate, d.Problem, SUM(d.Requests) AS Requests
FROM dash_daily AS d
JOIN top_problems AS t ON d.Problem = t.Problem
WHERE {where.replace('RequestDate', 'd.RequestDate').replace('Borough', 'd.Borough').replace('AgencyCode', 'd.AgencyCode')}
GROUP BY d.RequestDate, d.Problem
ORDER BY d.RequestDate"""
    df = run_query(sql, params)
    if df.empty:
        return empty_fig(), sql_and_data(sql, params, df)
    df = same_case(df)
    df["RequestDate"] = pd.to_datetime(df.RequestDate)
    df["Requests"] = df.Requests.astype(float)
    order = list(df.groupby("Problem").Requests.sum().sort_values(ascending=False).index)
    colours = problem_colors(order)
    fig = go.Figure()
    for p in order:
        sub = df[df.Problem == p]
        fig.add_trace(go.Scatter(x=sub.RequestDate, y=sub.Requests, name=p, mode="lines",
                                 line=dict(color=colours[p], width=2),
                                 hovertemplate="%{x|%a %b %d, %Y}<br>" + p + ": %{y:,.0f}<extra></extra>"))
    spike = df.loc[df.Requests.idxmax()]
    fig.add_annotation(x=spike.RequestDate, y=spike.Requests,
                       text=f"{spike.RequestDate:%b %d, %Y}: {spike.Requests:,.0f} {spike.Problem}",
                       showarrow=True, arrowhead=0, ax=60, ay=10, xanchor="left", font=dict(color=INK2))
    style(fig, height=420, hovermode="x unified", yaxis_title="Requests per day",
          legend=dict(orientation="h", y=-0.15, x=0, font=dict(color=INK2)))
    return fig, sql_and_data(sql, params, df.assign(RequestDate=df.RequestDate.dt.date))


godwin_charts.register_callbacks(app, run_query, build_filters, FILTERS, style, empty_fig, sql_and_data)


def warm_cache():
    """Run the default and full-range views once at startup so the demo opens instantly."""
    full = ("2020-01-01", str(DATE_RANGE["hi"]), "ALL", "ALL")
    for filters in [("2020-01-01", "2020-12-31", "ALL", "ALL"), full]:
        for fn, extra in [(update_kpis, []), (update_monthly, []), (update_channels, []),
                          (update_agency, [1000]), (update_topn, [3]), (update_ratio, []),
                          (update_hours, [10]), (update_daily, [])]:
            try:
                fn(*filters, *extra)
            except Exception as exc:  # a failed warm-up only means that view loads on first use
                print("warm-up skipped:", fn.__name__, exc)


if __name__ == "__main__":
    import threading
    threading.Thread(target=warm_cache, daemon=True).start()
    app.run(debug=False, host="127.0.0.1", port=int(os.environ.get("PORT", "8050")))

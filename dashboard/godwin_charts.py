"""
Godwin's dashboard tab.

How to add a chart:
  1. Add a card(...) to layout() below. Its first argument is an id, e.g. "gw-boroughs".
  2. Add a callback in register_callbacks() with
         Output("<id>-graph", "figure"), Output("<id>-sql", "children"), *filters
     that builds the WHERE clause with build_filters(...), runs your SQL with run_query(...),
     and returns (figure, sql_and_data(sql, params, df)).
  3. Query the summary tables (fast):
         dash_daily  : RequestDate, Borough, AgencyCode, Problem, Channel,
                       Requests, OpenRequests, ClosedValid, TotalHoursToClose, MaxHoursToClose
         dash_hourly : RequestMonth, RequestHour, Borough, AgencyCode, Problem, Requests
     or the view v_request_detail / the base tables (slower, one row per request).

Charts: B1 (requests by borough), A4 (Pareto: complaint types making up 80% of requests),
A5 (agencies' digital share vs the citywide rate).
"""

import plotly.graph_objects as go
from dash import Output

BLUE = "#257de0"
GRAY = "#b0b0b0"
INK2 = "#666666"


def same_case(df, col="Problem"):
    """MySQL groups 'PLUMBING' and 'Plumbing' together but may return either spelling."""
    first = {}
    for v in df[col]:
        first.setdefault(str(v).lower(), v)
    df[col] = [first[str(v).lower()] for v in df[col]]
    return df


def layout(card):
    return [
        card("gw-pareto", "Which complaint types make up 80% of all requests?",
             "Godwin A4 · Pareto analysis (CTEs + running total with SUM() OVER ORDER BY)", wide=True),
        card("gw-digital", "Which agencies get more online and mobile requests than the city average?",
             "Godwin A5 · digital share by agency vs citywide rate (CTEs + SUM() OVER ())"),
        card("gw-boroughs", "Which boroughs file the most requests?",
             "Godwin B1 · total requests by borough (GROUP BY, COUNT)"),
    ]


def register_callbacks(app, run_query, build_filters, filters, style, empty_fig, sql_and_data):

    @app.callback(Output("gw-pareto-graph", "figure"), Output("gw-pareto-sql", "children"), *filters)
    def update_pareto(start, end, borough, agency):
        where, params = build_filters(start, end, borough, agency)
        sql = f"""
WITH ComplaintTotals AS (
    SELECT Problem, SUM(Requests) AS TotalRequests
    FROM dash_daily
    WHERE {where}
    GROUP BY Problem
),
RunningTotals AS (
    SELECT Problem, TotalRequests,
           SUM(TotalRequests) OVER () AS GrandTotal,
           SUM(TotalRequests) OVER (ORDER BY TotalRequests DESC, Problem
                                    ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS RunningTotal,
           ROW_NUMBER() OVER (ORDER BY TotalRequests DESC, Problem) AS TypeRank
    FROM ComplaintTotals
)
SELECT TypeRank, Problem, TotalRequests,
       ROUND(100 * TotalRequests / GrandTotal, 2) AS RequestPercentage,
       ROUND(100 * RunningTotal / GrandTotal, 2) AS CumulativePercentage,
       100 * (RunningTotal - TotalRequests) / GrandTotal < 80 AS InTop80
FROM RunningTotals
ORDER BY TypeRank"""
        df = run_query(sql, params)
        if df.empty:
            return empty_fig(), sql_and_data(sql, params, df)
        df = same_case(df)
        df["CumulativePercentage"] = df.CumulativePercentage.astype(float)
        n80 = int(df.InTop80.astype(int).sum())
        shown = df.head(max(n80 + 15, 40))  # the 80% set plus a tail, so the curve's flattening shows
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=shown.TypeRank, y=shown.CumulativePercentage, mode="lines+markers", name="Cumulative %",
            line=dict(color=BLUE, width=2),
            marker=dict(size=8, color=[BLUE if v else GRAY for v in shown.InTop80.astype(bool)]),
            customdata=shown[["Problem", "TotalRequests", "RequestPercentage"]].values,
            hovertemplate="#%{x} %{customdata[0]}<br>%{customdata[1]:,.0f} requests "
                          "(%{customdata[2]:.2f}%)<br>Cumulative: %{y:.1f}%<extra></extra>"))
        fig.add_hline(y=80, line=dict(color=INK2, width=1, dash="dash"))
        fig.add_annotation(x=n80, y=float(df.CumulativePercentage.iloc[n80 - 1]),
                           text=f"{n80} of {len(df):,} complaint types reach 80% of requests",
                           showarrow=True, arrowhead=0, ax=60, ay=40, xanchor="left",
                           font=dict(color=INK2))
        style(fig, height=420, showlegend=False,
              xaxis_title="Complaint types, largest first", yaxis_title="Cumulative % of requests")
        fig.update_yaxes(range=[0, 101], ticksuffix="%")
        return fig, sql_and_data(sql, params, df.drop(columns="InTop80"))

    @app.callback(Output("gw-digital-graph", "figure"), Output("gw-digital-sql", "children"), *filters)
    def update_digital(start, end, borough, agency):
        where, params = build_filters(start, end, borough, "ALL")  # compares agencies, so ignore that filter
        sql = f"""
WITH AgencyTotals AS (
    SELECT AgencyCode,
           SUM(Requests) AS TotalRequests,
           SUM(CASE WHEN Channel IN ('ONLINE', 'MOBILE') THEN Requests ELSE 0 END) AS DigitalRequests
    FROM dash_daily
    WHERE {where}
    GROUP BY AgencyCode
),
AgencyPercentages AS (
    SELECT AgencyCode, TotalRequests, DigitalRequests,
           100 * DigitalRequests / TotalRequests AS DigitalRate,
           100 * SUM(DigitalRequests) OVER () / SUM(TotalRequests) OVER () AS CitywideRate
    FROM AgencyTotals
)
SELECT ap.AgencyCode, a.AgencyName, ap.TotalRequests, ap.DigitalRequests,
       ROUND(ap.DigitalRate, 2) AS DigitalRate, ROUND(ap.CitywideRate, 2) AS CitywideRate
FROM AgencyPercentages AS ap
JOIN agency AS a ON ap.AgencyCode = a.AgencyCode
WHERE ap.TotalRequests >= 1000
ORDER BY DigitalRate DESC"""
        df = run_query(sql, params)
        if df.empty:
            return empty_fig(), sql_and_data(sql, params, df)
        df["DigitalRate"] = df.DigitalRate.astype(float)
        city = float(df.CitywideRate.iloc[0])
        df = df.iloc[::-1]
        above = df.DigitalRate > city
        fig = go.Figure(go.Bar(
            x=df.DigitalRate, y=df.AgencyCode, orientation="h",
            marker=dict(color=[BLUE if a else GRAY for a in above], cornerradius=4),
            customdata=df[["AgencyName", "DigitalRequests", "TotalRequests"]].values,
            hovertemplate="<b>%{customdata[0]}</b><br>%{x:.1f}% digital<br>"
                          "%{customdata[1]:,.0f} of %{customdata[2]:,.0f} requests<extra></extra>"))
        fig.add_vline(x=city, line=dict(color=INK2, width=1, dash="dash"))
        fig.add_annotation(x=city, y=1.0, yref="paper", yanchor="bottom", yshift=6, text=f"Citywide {city:.1f}%",
                           showarrow=False, xanchor="center", font=dict(color=INK2))
        style(fig, height=max(340, 26 * len(df) + 90), bargap=0.3,
              xaxis_title="% of requests submitted online or by mobile app (blue = above citywide)",
              margin=dict(t=44))
        fig.update_xaxes(range=[0, 100], ticksuffix="%")
        return fig, sql_and_data(sql, params, df.iloc[::-1])

    @app.callback(Output("gw-boroughs-graph", "figure"), Output("gw-boroughs-sql", "children"), *filters)
    def update_boroughs(start, end, borough, agency):
        where, params = build_filters(start, end, "ALL", agency)  # compares boroughs, so ignore that filter
        sql = f"""
SELECT Borough, SUM(Requests) AS TotalRequests
FROM dash_daily
WHERE {where}
GROUP BY Borough
ORDER BY TotalRequests DESC"""
        df = run_query(sql, params)
        if df.empty:
            return empty_fig(), sql_and_data(sql, params, df)
        df = df.iloc[::-1]
        fig = go.Figure(go.Bar(
            x=df.TotalRequests, y=df.Borough.str.title(), orientation="h",
            marker=dict(color=BLUE, cornerradius=4),
            hovertemplate="%{y}<br>%{x:,.0f} requests<extra></extra>"))
        style(fig, xaxis_title="Requests", bargap=0.35)
        return fig, sql_and_data(sql, params, df.iloc[::-1])

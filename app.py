import os
import json
import threading
import re
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from quality_agent import run_agent, MODEL

st.set_page_config(
    page_title="Manufacturing Quality AI Agent",
    layout="wide"
)

st.markdown("""
<style>
.block-container {
    max-width: 1400px;
    padding-top: 2.5rem;
    padding-bottom: 3rem;
}
</style>
""", unsafe_allow_html=True)

import altair as alt


TABLE_LABELS = {
    "day": "일자",
    "equipment_id": "설비 ID",
    "measurement_name": "계측 항목",
    "unit": "단위",
    "avg_value": "평균",
    "min_value": "최소",
    "max_value": "최대",
    "lot_count": "Lot 수",
    "abnormal_count": "규격 이탈 Lot",
    "target_value": "목표값",
    "lsl": "하한 규격",
    "usl": "상한 규격",
    "lot_id": "Lot ID",
    "process_time": "공정 일시",
    "measurement_value": "계측값",
    "wafer_qty": "Wafer 수",
    "violation": "이탈 방향",
    "deviation": "규격 초과량",
    "total_matches": "전체 이탈 계측 행 수",
    "total_wafers": "총 Wafer",
    "defective_wafers": "불량 Wafer",
    "defect_rate_pct": "불량률 (%)",
    "alarm_code": "알람 코드",
    "alarm_message": "알람 내용",
    "severity": "심각도",
    "alarm_time": "알람 일시",
    "symptom": "이상 증상",
    "root_cause": "원인",
    "corrective_action": "조치 내용",
    "result": "조치 결과",
    "created_at": "등록 일시"
}


def display_table(data=None, *args, **kwargs):
    if isinstance(data, pd.DataFrame) and not args and not any(
        k in kwargs for k in ("column_config", "column_order")
    ):
        data = data.copy()

        if "day" in data.columns:
            data = data.drop(columns=["day_label"], errors="ignore")
            data["day"] = pd.to_datetime(data["day"]).dt.strftime("%Y-%m-%d")

        data = data.rename(columns=TABLE_LABELS)

    return st.dataframe(data, *args, **kwargs)


def period_groups(result):
    groups = {}

    for t in result["trace"]:
        p = t["result"]["analysis_period"]
        end = date.fromisoformat(str(p["end"])[:10]) - timedelta(days=1)
        key = (p["process"], str(p["start"])[:10], str(end))
        groups.setdefault(key, {})[t["tool"]] = t["result"]["data"]

    return groups


def period_lines(result):
    return [
        f"- {p}: {start} ~ {end} (종료일 포함)"
        for p, start, end in period_groups(result)
    ] or ["- 조회된 데이터 범위 없음"]


def render_summary(result):
    st.subheader("핵심 품질 판단 결과")
    groups = period_groups(result)

    if not groups:
        st.info("분석 도구 조회 결과가 없습니다.")
        return

    for (process, start, end), tools in groups.items():

        st.caption(f"{process} | {start} ~ {end} (종료일 포함)")

        quality = tools.get("quality_summary", [])
        defects = tools.get("defect_summary", [])

        rates = [
            r for r in defects
            if r["defect_rate_pct"] is not None
        ]

        best = max(
            rates,
            key=lambda r: float(r["defect_rate_pct"])
        ) if rates else None

        def show_rate(col):
            col.metric(
                "최고 설비 불량률",
                f"{float(best['defect_rate_pct']):.2f}%"
                if best else "미산출"
            )

            if best:
                col.caption(best["equipment_id"])

        if quality:

            for (measurement, unit), g in pd.DataFrame(quality).groupby(
                ["measurement_name", "unit"], sort=False
            ):

                count = pd.to_numeric(g["abnormal_count"])

                names = sorted(
                    g.loc[count > 0, "equipment_id"].unique()
                )

                label = (
                    "산화막 두께 (Thickness)"
                    if process == "FUR" and measurement == "Thickness"
                    else measurement
                )

                st.write(f"**{label} ({unit})**")

                c1, c2, c3 = st.columns(3)

                c1.metric(
                    "규격 이탈 설비",
                    names[0] if len(names) == 1 else f"{len(names)}대"
                )

                if len(names) > 1:
                    c1.caption(", ".join(names))

                c2.metric(
                    "규격 이탈 Lot (집계 합계)",
                    f"{int(count.sum()):,}건"
                )

                show_rate(c3)

        elif defects:

            c1, c2, c3 = st.columns(3)

            totals = [r["total_wafers"] for r in defects]
            quantities = [r["defective_wafers"] for r in defects]

            c1.metric(
                "조회 Wafer 수",
                f"{sum(int(v) for v in totals):,}"
                if all(v is not None for v in totals) else "미산출"
            )

            c2.metric(
                "불량 Wafer 수",
                f"{sum(int(v) for v in quantities):,}"
                if all(v is not None for v in quantities) else "미산출"
            )

            show_rate(c3)

        else:
            st.caption(
                "품질 요약 및 불량률 조회 결과가 없어 "
                "해당 지표는 표시하지 않습니다."
            )

    st.caption(
        "계측 규격 이탈 Lot과 불량 Wafer는 서로 다른 지표입니다. "
        "동일 공정·기간·도구의 반복 조회는 마지막 결과를 표시합니다."
    )


def review_lines(result):

    lines = []

    for r in result.get("evidence_review", []):

        end = date.fromisoformat(
            str(r["end_exclusive"])[:10]
        ) - timedelta(days=1)

        line = (
            f"{r['process']} | {r['start']} ~ {end} | "
            f"조회 도구 {len(r['tools'])}/6개 | "
            f"품질 집계 비교: {r['quality_count_check']}"
        )

        if r["empty_tools"]:
            line += " | 조회 0건: " + ", ".join(
                TOOL_LABELS.get(t, t)
                for t in r["empty_tools"]
            )

        lines.append(line)

    return lines or ["분석 근거 점검 결과 없음"]


def render_reviews(result):

    st.subheader("분석 근거 점검")

    for line in review_lines(result):

        if "품질 집계 비교: 불일치" in line:
            st.warning(line)
        else:
            st.write(line)

    st.caption(
        "품질 요약과 일별 집계 비교 결과입니다. "
        "비교 미실시는 검증 완료를 의미하지 않으며, "
        "집계 일치는 원인 확정을 의미하지 않습니다."
    )



TOOL_LABELS = {
    "quality_summary": "품질 계측 데이터 분석",
    "defect_summary": "설비별 불량률 분석",
    "alarm_history": "설비 알람 이력 조회",
    "search_rca": "과거 RCA 사례 검색"
}

TOOL_LABELS.update({

    "quality_trend": "\uc77c\uc790\ubcc4 \uacc4\uce21 \ucd94\uc138 \ubd84\uc11d",

    "abnormal_lots": "\uaddc\uaca9 \uc774\ud0c8 Lot \uc0c1\uc138 \uc870\ud68c"

})





def render_quality_bars(group, measurement):
    keys = ["unit", "lsl", "usl"]
    for (unit, lsl, usl), data in group.groupby(keys):
        data = data.copy()
        title = f"{measurement} ({unit})"
        low = min(0.0, float(lsl), float(data["avg_value"].min()))
        high = max(0.0, float(usl), float(data["avg_value"].max()))
        span = max(high - low, 1.0)
        domain = [low - (span * 0.05 if low < 0 else 0), high + span * 0.18]
        x = alt.X("equipment_id:N", title="설비 (Equipment)", axis=alt.Axis(labelAngle=0))
        y = alt.Y("avg_value:Q", title=title, scale=alt.Scale(domain=domain))
        base = alt.Chart(data).encode(x=x, y=y)
        bars = base.mark_bar(size=85).encode(
            color=alt.condition("datum.abnormal_count > 0", alt.value("#dc2626"), alt.value("#2563eb")),
            tooltip=["equipment_id:N", alt.Tooltip("avg_value:Q", format=".2f"), "lot_count:Q", "abnormal_count:Q"]
        )
        labels = base.mark_text(dy=-10, fontSize=13).encode(
            text=alt.Text("avg_value:Q", format=".2f")
        )
        specs = pd.DataFrame({"limit": [float(lsl), float(usl)], "name": ["LSL", "USL"]})
        rules = alt.Chart(specs).mark_rule(color="#dc2626", strokeDash=[6, 4]).encode(
            y=alt.Y("limit:Q", title=title, scale=alt.Scale(domain=domain)),
            tooltip=["name:N", "limit:Q"]
        )
        st.caption(f"LSL {lsl:g} | USL {usl:g} {unit}")
        st.altair_chart((bars + rules + labels).properties(height=290), use_container_width=True)
        st.caption("\ud30c\ub780\uc0c9: \uaddc\uaca9 \uc774\ud0c8 Lot \uc5c6\uc74c / \ube68\uac04\uc0c9: \uaddc\uaca9 \uc774\ud0c8 Lot \uc874\uc7ac / \uc810\uc120: \uc0c1\u00b7\ud558\ud55c \uaddc\uaca9")


def render_defect_bars(df):
    data = df.copy()
    data["rate_label"] = data["defect_rate_pct"].map(lambda v: f"{v:.2f}%")
    top = max(1.0, float(data["defect_rate_pct"].max()) * 1.18)
    base = alt.Chart(data).encode(
        x=alt.X("equipment_id:N", title="설비 (Equipment)", axis=alt.Axis(labelAngle=0)),
        y=alt.Y("defect_rate_pct:Q", title="Defect rate (%)", scale=alt.Scale(domain=[0, top]))
    )
    bars = base.mark_bar(size=85, color="#2563eb").encode(
        tooltip=["equipment_id:N", "total_wafers:Q", "defective_wafers:Q", alt.Tooltip("defect_rate_pct:Q", format=".2f")]
    )
    labels = base.mark_text(dy=-10, fontSize=13).encode(text="rate_label:N")
    st.altair_chart((bars + labels).properties(height=290), use_container_width=True)


def render_extra(trace):

    name = trace["tool"]

    if name not in ("quality_trend", "abnormal_lots"):

        return False



    st.subheader(TOOL_LABELS[name])

    period = trace["result"]["analysis_period"]

    end_day = (pd.Timestamp(period["end"]) - pd.Timedelta(days=1)).date()

    st.caption(f"{period['process']} | {period['start']} ~ {end_day}")

    rows = trace["result"]["data"]

    if not rows:

        st.info("\uc870\ud68c\ub41c \ub370\uc774\ud130\uac00 \uc5c6\uc2b5\ub2c8\ub2e4.")

        return True



    df = pd.DataFrame(rows)

    if name == "abnormal_lots":

        st.metric("\uaddc\uaca9 \uc774\ud0c8 \uacc4\uce21 \uac74\uc218", int(df["total_matches"].iloc[0]))

        st.caption(f"Displayed: {len(df)} / {int(df['total_matches'].iloc[0])} measurement rows (max 100)")

        display_table(df.drop(columns="total_matches"), hide_index=True, use_container_width=True)

        return True



    df["day"] = pd.to_datetime(df["day"])

    for col in ("avg_value", "min_value", "max_value", "target_value", "lsl", "usl"):

        df[col] = pd.to_numeric(df[col])



    keys = ["measurement_name", "unit", "lsl", "usl", "target_value"]

    for (measurement, unit, lsl, usl, target), group in df.groupby(keys):

        st.markdown(f"**{measurement} ({unit})**")

        group = group.copy()
        group["day_label"] = group["day"].dt.strftime("%m/%d")
        date_labels = group.sort_values("day")["day_label"].drop_duplicates().tolist()
        x = alt.X("day_label:O", title="일자 (Date)", sort=date_labels,
                  axis=alt.Axis(labelAngle=0 if len(date_labels) <= 10 else -35, labelOverlap=True))
        st.caption(f"LSL {lsl:g} | Target {target:g} | USL {usl:g} {unit}")

        y = alt.Y("avg_value:Q", title=f"{measurement} ({unit})", scale=alt.Scale(zero=False))

        lines = alt.Chart(group).mark_line(point=True).encode(

            x=x, y=y, color=alt.Color("equipment_id:N", title="설비 (Equipment)"),

            tooltip=["day:T", "equipment_id:N", "avg_value:Q", "lot_count:Q", "abnormal_count:Q"]

        )

        points = alt.Chart(group[group["abnormal_count"] > 0]).mark_point(

            color="#dc2626", filled=True, size=85

        ).encode(x=x, y=y, tooltip=["day:T", "equipment_id:N", "abnormal_count:Q"])

        def rule(value, color):

            return alt.Chart(pd.DataFrame({"value": [float(value)]})).mark_rule(

                color=color, strokeDash=[6, 4]

            ).encode(y=alt.Y("value:Q", title=f"{measurement} ({unit})", scale=alt.Scale(zero=False)))

        chart = (lines + rule(lsl, "#dc2626") + rule(usl, "#dc2626")

                 + rule(target, "#64748b") + points).properties(height=320)

        st.altair_chart(chart, use_container_width=True)

        st.caption(f"LSL {lsl:g} | Target {target:g} | USL {usl:g} {unit}")

        st.caption("\ube68\uac04 \uc810: \uaddc\uaca9 \uc774\ud0c8 Lot\uc774 \uc788\ub294 \uc77c\uc790 / \ube68\uac04 \uc810\uc120: \uc0c1\u00b7\ud558\ud55c \uaddc\uaca9")

        display_table(group, hide_index=True, use_container_width=True)

    return True





@st.cache_resource
def analysis_lock():
    return threading.Lock()

api_key = os.getenv("OPENAI_API_KEY")
db_password = os.getenv("DB_PASSWORD")

with st.sidebar:
    st.header("Quality AI Agent")
    st.caption("DH AI LAB")
    st.divider()

    st.markdown("### 시스템 구성")
    st.write("LLM:", MODEL)
    st.write("Database: PostgreSQL")
    st.write("Agent: Function Calling")
    st.write("DB 권한: 읽기 전용")

    st.divider()
    st.markdown("### 지원 공정")
    st.write("Furnace - 열처리")
    st.write("Etch - 식각")
    st.write("CMP - 평탄화")

    st.divider()
    st.info(
        "본 시스템은 교육용 가상 데이터를 "
        "기반으로 운영됩니다."
    )

st.title("제조 현장 품질 판단 지원")
st.caption("Manufacturing Quality Decision Support AI Agent")
st.caption(
    "지원 공정: FUR(산화/열처리) · ETCH(식각) · CMP(평탄화) | "
    "분석 기간: 최근 1~30일 | 교육용 가상 데이터"
)

st.info(
    "자연어 질문을 입력하면 AI Agent가 "
    "필요한 분석 도구를 선택하여 품질 데이터를 "
    "조회하고 분석 결과를 제공합니다."
)

if not api_key or not db_password:
    st.error("서버의 API 및 DB 환경설정을 확인하세요.")
    st.stop()

with st.expander("분석 질문 예시"):
    st.write(
        "최근 7일간 Furnace 공정의 "
        "품질 이상 원인과 조치 방안을 분석해 줘."
    )
    st.write(
        "최근 7일간 Etch 공정의 "
        "설비별 불량률을 비교해 줘."
    )
    st.write(
        "CMP 공정의 품질 상태를 분석해 줘."
    )
    st.write(
        "Furnace 공정의 과거 RCA 사례를 알려줘."
    )

with st.form("analysis_form"):

    question = st.text_area(
        "품질 분석 요청",
        value=(
            "최근 7일간 Furnace 공정의 "
            "품질 이상 원인과 조치 방안을 분석해 줘."
        ),
        height=100,
        max_chars=2000
    )

    submitted = st.form_submit_button(
        "AI Agent 분석 실행",
        type="primary",
        use_container_width=True
    )

from quality_agent import AnalysisScopeError, validate_analysis_scope

if submitted:
    st.session_state.pop("last_result", None)

    if not question.strip():
        st.warning("분석 질문을 입력하세요.")

    else:
        lock = analysis_lock()

        if not lock.acquire(blocking=False):
            st.warning("다른 분석이 실행 중입니다.")

        else:
            try:
                validate_analysis_scope(question)

                with st.status("AI Agent \uc2e4\ud589 \uc911", expanded=True) as status:
                    def live_progress(event, details):
                        if event == "model":
                            st.write(f"LLM \ud638\ucd9c #{details['round_no']} | \uc9c8\ubb38 \ubc0f \ub370\uc774\ud130 \ubd84\uc11d")
                        elif event == "plan":
                            labels = [
                                TOOL_LABELS.get(c["tool"], c["tool"])
                                + f" ({c['arguments']['process']}, {c['arguments']['days']}일)"
                                for c in details["calls"]
                            ]
                            st.write(
                                f"**분석 계획 #{details['round_no']}**: "
                                + " → ".join(labels)
                            )

                        elif event == "tool_start":
                            name = details['tool']
                            label = TOOL_LABELS.get(name, name)
                            args = details['arguments']
                            st.write(f"\u25b6 {label} | {args.get('process')} | {args.get('days')} days")
                        elif event == "tool_done":
                            name = details['tool']
                            label = TOOL_LABELS.get(name, name)
                            st.write(f"\u2713 {label} | {details['row_count']}\uac74 | {details['elapsed']:.3f}s")
                        elif event == "review":
                            st.write("**분석 근거 점검**")
                            for r in details["reviews"]:
                                st.write(
                                    f"{r['process']} / {r['days']}일 | "
                                    f"조회 도구 {len(r['tools'])}/6개 | "
                                    f"품질 집계 비교: {r['quality_count_check']}"
                                )
                                if r["empty_tools"]:
                                    st.caption(
                                        "조회 결과 0건: "
                                        + ", ".join(
                                            TOOL_LABELS.get(n, n)
                                            for n in r["empty_tools"]
                                        )
                                    )

                        elif event == "complete":
                            st.write("AI \uc885\ud569 \ubd84\uc11d \ubcf4\uace0\uc11c \uc0dd\uc131 \uc644\ub8cc")
                    try:
                        result = run_agent(question, api_key, db_password, on_progress=live_progress)
                    except Exception:
                        status.update(label="AI Agent \uc2e4\ud589 \uc624\ub958", state="error", expanded=True)
                        raise
                    else:
                        status.update(label="AI Agent \ubd84\uc11d \uc644\ub8cc", state="complete", expanded=False)

                st.session_state["last_result"] = result
                st.session_state["last_question"] = question

            except AnalysisScopeError as exc:
                st.warning(str(exc))

            except Exception as exc:
                st.error(
                    "분석 실행 오류: "
                    + type(exc).__name__
                )

            finally:
                lock.release()

result = st.session_state.get("last_result")

if result:

    if result["trace"]:
        st.success("AI Agent 분석 완료")
    else:
        st.warning("분석 도구 조회 없이 안내 답변이 생성되었습니다.")

    st.caption(
        "분석 요청: "
        + st.session_state["last_question"]
    )

    render_summary(result)

    st.divider()
    st.subheader("AI Agent 실행 정보")

    c1, c2, c3, c4 = st.columns(4)

    c1.metric(
        "분석 소요 시간",
        f"{result['response_time']:.2f}초"
    )
    c2.metric(
        "분석 도구 호출",
        f"{len(result['trace'])}회"
    )
    c3.metric(
        "입력 토큰",
        f"{result['input_tokens']:,}"
    )
    c4.metric(
        "출력 토큰",
        f"{result['output_tokens']:,}"
    )

    st.divider()

    render_reviews(result)

    st.divider()
    st.subheader("AI 종합 분석 보고서")
    display_answer = re.sub(
        r"(?m)^#{1,2}[ \t]+",
        "### ",
        result["answer"]
    )

    st.markdown(display_answer)

    for trace in result["trace"]:

        if render_extra(trace):
            continue

        rows = trace["result"]["data"]

        if not rows:
            continue

        df = pd.DataFrame(rows)

        if trace["tool"] == "quality_summary":

            for measurement, group in df.groupby(
                "measurement_name"
            ):

                group = group.copy()

                group["avg_value"] = pd.to_numeric(
                    group["avg_value"]
                )

                group["lsl"] = pd.to_numeric(
                    group["lsl"]
                )

                group["usl"] = pd.to_numeric(
                    group["usl"]
                )

                st.subheader(
                    f"설비별 {measurement} 분석"
                )

                a, b, c = st.columns(3)

                a.metric(
                    "분석 대상 Lot",
                    int(group["lot_count"].sum())
                )

                b.metric(
                    "규격 이탈 Lot",
                    int(group["abnormal_count"].sum())
                )

                c.metric(
                    "이상 설비",
                    int(
                        group.loc[
                            group["abnormal_count"] > 0,
                            "equipment_id"
                        ].nunique()
                    )
                )

                render_quality_bars(group, measurement)

        elif trace["tool"] == "defect_summary":

            df["defect_rate_pct"] = pd.to_numeric(
                df["defect_rate_pct"]
            )

            st.subheader("설비별 불량률 (%)")

            render_defect_bars(df)

    st.divider()

    st.subheader("AI Agent 실행 이력")

    for idx, trace in enumerate(
        result["trace"], start=1
    ):

        name = trace["tool"]
        label = TOOL_LABELS.get(name, name)

        with st.expander(
            f"{idx}. {label} | "
            f"{trace['row_count']}건 조회 | "
            f"{trace['elapsed_seconds']}초"
        ):
            st.write("실행 함수:", name)
            st.json(trace["arguments"])
            st.json(trace["result"]["analysis_period"])

            rows = trace["result"]["data"]

            if rows:
                df = pd.DataFrame(
                    json.loads(
                        json.dumps(rows, default=str)
                    )
                )
                display_table(
                    df,
                    hide_index=True,
                    use_container_width=True
                )
            else:
                st.info("조회된 데이터가 없습니다.")

    st.divider()

    report = (
        "# 제조 현장 품질 판단 지원 AI Agent\n\n"
        + "## 분석 요청\n"
        + st.session_state["last_question"]
        + "\n\n## 실제 조회 기간\n"
        + "\n".join(period_lines(result))
        + "\n\n"
        + result["answer"]
        + "\n\n## 실행 정보\n"
        + f"- Model: {result['model']}\n"
        + f"- Response Time: {result['response_time']} sec\n"
        + f"- Total Tokens: {result['total_tokens']}\n"
        + "\n## 분석 근거 점검\n"
        + "\n".join("- " + line for line in review_lines(result))
        + "\n\n## 분석 근거 데이터\n"
        + json.dumps(
            result["trace"],
            ensure_ascii=False,
            indent=2,
            default=str
        )
    )

    st.download_button(
        "분석 보고서 다운로드",
        data=report.encode("utf-8"),
        file_name="quality_analysis_report.md",
        mime="text/markdown"
    )

st.divider()
st.caption(
    "DH AI LAB | Manufacturing Quality AI Agent | "
    "AI 분석은 판단 지원 목적이며 "
    "최종 판단은 현장 전문가가 수행합니다."
)

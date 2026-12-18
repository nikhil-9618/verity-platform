"""Render a stored forensic report snapshot as a PDF."""
from __future__ import annotations

import io
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

NAVY = colors.HexColor("#0B1220")
SLATE = colors.HexColor("#334155")
CYAN = colors.HexColor("#0E7490")
AMBER = colors.HexColor("#B45309")
RED = colors.HexColor("#B91C1C")
GREEN = colors.HexColor("#15803D")
LIGHT = colors.HexColor("#F1F5F9")
BORDER = colors.HexColor("#CBD5E1")


def _safe(value: Any) -> str:
    if value is None:
        return "not available"
    if isinstance(value, float):
        return f"{value:.4f}"
    return str(value)


def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle("RTitle", parent=base["Title"], fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=NAVY, alignment=0, spaceAfter=2),
        "subtitle": ParagraphStyle("RSub", parent=base["Normal"], fontName="Helvetica", fontSize=9, leading=12, textColor=SLATE, spaceAfter=8),
        "h1": ParagraphStyle("RH1", parent=base["Heading1"], fontName="Helvetica-Bold", fontSize=13, leading=17, textColor=CYAN, spaceBefore=10, spaceAfter=5),
        "h2": ParagraphStyle("RH2", parent=base["Heading2"], fontName="Helvetica-Bold", fontSize=10.5, leading=14, textColor=NAVY, spaceBefore=7, spaceAfter=3),
        "body": ParagraphStyle("RBody", parent=base["Normal"], fontName="Helvetica", fontSize=9, leading=12.5, textColor=colors.HexColor("#111827"), spaceAfter=3),
        "small": ParagraphStyle("RSmall", parent=base["Normal"], fontName="Helvetica", fontSize=7.5, leading=10, textColor=SLATE),
        "cell": ParagraphStyle("RCell", parent=base["Normal"], fontName="Helvetica", fontSize=7.6, leading=10, textColor=colors.HexColor("#111827")),
        "cell_b": ParagraphStyle("RCellB", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=7.6, leading=10, textColor=colors.HexColor("#111827")),
        "head": ParagraphStyle("RHead", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=7.6, leading=10, textColor=colors.white),
        "warn": ParagraphStyle("RWarn", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8.2, leading=11.5, textColor=colors.HexColor("#7C2D12")),
    }


def _p(text: Any, style) -> Paragraph:
    return Paragraph(escape(_safe(text)), style)


def _table(rows: list[list[Any]], styles, widths: list[float] | None = None, header: bool = True) -> Table:
    data = []
    for r_idx, row in enumerate(rows):
        out_row = []
        for cell in row:
            if isinstance(cell, Paragraph):
                out_row.append(cell)
            else:
                out_row.append(_p(cell, styles["head"] if header and r_idx == 0 else styles["cell"]))
        data.append(out_row)
    table = Table(data, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
    commands = [
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        commands += [("BACKGROUND", (0, 0), (-1, 0), NAVY)]
        for r in range(1, len(data)):
            if r % 2 == 0:
                commands.append(("BACKGROUND", (0, r), (-1, r), LIGHT))
    table.setStyle(TableStyle(commands))
    return table


def _classification_color(value: str | None):
    return {"GENUINE": GREEN, "SUSPICIOUS": RED, "INCONCLUSIVE": AMBER}.get(value or "", SLATE)


def _kv_rows(pairs: list[tuple[str, Any]]) -> list[list[Any]]:
    return [["Field", "Value"]] + [[k, v] for k, v in pairs]


def _fmt_time(value: Any) -> str:
    if value is None:
        return "-"
    try:
        return f"{float(value):.2f} s"
    except (TypeError, ValueError):
        return _safe(value)


def _audio_section(audio: dict, styles, story: list) -> None:
    story.append(_p("Audio authenticity findings (independent)", styles["h1"]))
    story.append(_p("Separate audio model output. This is not identity verification and is not merged with any video result.", styles["body"]))
    cls = audio.get("classification")
    rows = _kv_rows(
        [
            ("Classification", cls),
            ("Model score (manipulated class)", audio.get("score")),
            ("Score interpretation", audio.get("score_interpretation")),
            ("Statistically calibrated probability", "no" if not audio.get("score_is_calibrated_probability") else "yes"),
            ("Decision thresholds (low / high)", f"{_safe(audio.get('threshold_low'))} / {_safe(audio.get('threshold_high'))}"),
            ("Aggregation", audio.get("aggregation")),
            ("Duration", _fmt_time(audio.get("duration_seconds"))),
            ("Window / hop", f"{_safe(audio.get('window_seconds'))} s / {_safe(audio.get('hop_seconds'))} s"),
            ("Reason", audio.get("reason")),
            ("Job", audio.get("job_id")),
        ]
    )
    t = _table(rows, styles, widths=[48 * mm, 126 * mm])
    t.setStyle(TableStyle([("TEXTCOLOR", (1, 1), (1, 1), _classification_color(cls))]))
    story.append(t)
    segs = audio.get("segments") or []
    if segs:
        story.append(_p("Audio windows", styles["h2"]))
        win_rows = [["#", "Start (s)", "End (s)", "Score", "Classification"]]
        for s in segs[:40]:
            win_rows.append([s.get("index"), f"{float(s.get('start_seconds', 0)):.2f}", f"{float(s.get('end_seconds', 0)):.2f}", _safe(s.get("score")), s.get("classification")])
        if len(segs) > 40:
            win_rows.append(["...", "", "", "", f"{len(segs) - 40} more windows in the JSON report"])
        story.append(_table(win_rows, styles, widths=[12 * mm, 26 * mm, 26 * mm, 28 * mm, 52 * mm]))
    if audio.get("suspicious_timestamps"):
        story.append(_p("Suspicious timestamps: " + "; ".join(f"{x.get('start_seconds')}-{x.get('end_seconds')}s (score {x.get('score')})" for x in audio["suspicious_timestamps"]), styles["body"]))
    if audio.get("flags"):
        story.append(_p("Flags: " + ", ".join(audio["flags"]), styles["body"]))
    if audio.get("limitations"):
        story.append(_p("Audio limitations", styles["h2"]))
        for lim in audio["limitations"]:
            story.append(_p("- " + lim, styles["small"]))


def _video_section(video: dict, styles, story: list) -> None:
    story.append(_p("Video authenticity findings (independent)", styles["h1"]))
    story.append(_p("Separate video model output. A single suspicious frame is not proof of manipulation; the video score uses the median face-frame score.", styles["body"]))
    cls = video.get("classification")
    meta = video.get("video") or {}
    rows = _kv_rows(
        [
            ("Classification", cls),
            ("Model score (median face-frame score)", video.get("score")),
            ("Score interpretation", video.get("score_interpretation")),
            ("Statistically calibrated probability", "no" if not video.get("score_is_calibrated_probability") else "yes"),
            ("Decision thresholds (low / high)", f"{_safe(video.get('threshold_low'))} / {_safe(video.get('threshold_high'))}"),
            ("Aggregation", video.get("aggregation")),
            ("Sampled frames / face frames", f"{meta.get('sampled_frames', '?')} / {meta.get('face_frames', '?')}"),
            ("Sampling interval", _fmt_time(meta.get("sampling_interval_seconds"))),
            ("Video properties", f"{meta.get('width', '?')}x{meta.get('height', '?')} at {meta.get('fps', '?')} fps, {meta.get('duration_seconds', '?')} s"),
            ("Face detector", meta.get("face_detector")),
            ("Reason", video.get("reason")),
            ("Job", video.get("job_id")),
        ]
    )
    t = _table(rows, styles, widths=[52 * mm, 122 * mm])
    t.setStyle(TableStyle([("TEXTCOLOR", (1, 1), (1, 1), _classification_color(cls))]))
    story.append(t)

    temporal = video.get("temporal_consistency") or {}
    if temporal:
        story.append(_p("Temporal consistency analysis", styles["h2"]))
        story.append(
            _p(
                f"Method: {temporal.get('method')}. Model-based: {'yes' if temporal.get('model_based') else 'no'}. "
                f"Consistency index (heuristic): {temporal.get('consistency_index')}. "
                f"Mean absolute score change: {temporal.get('mean_abs_score_delta')}. "
                f"Compared pairs: {temporal.get('compared_pairs')}.",
                styles["body"],
            )
        )
        trows = [["Start (s)", "End (s)", "Label", "Score", "Description"]]
        for ev in temporal.get("events") or []:
            trows.append([_fmt_time(ev.get("start_seconds")), _fmt_time(ev.get("end_seconds")), ev.get("label"), _safe(ev.get("score")), ev.get("description")])
        if len(trows) == 1:
            trows.append(["-", "-", "-", "-", "No heuristic temporal anomalies were flagged."])
        story.append(_table(trows, styles, widths=[20 * mm, 20 * mm, 16 * mm, 16 * mm, 102 * mm]))
        story.append(_p(temporal.get("note"), styles["small"]))

    suspicious = video.get("suspicious_frames") or []
    story.append(_p(f"Suspicious sampled frames: {len(suspicious)}", styles["h2"]))
    if suspicious:
        srows = [["Timestamp (s)", "Frame", "Score", "Face box (normalized x, y, w, h)"]]
        for e in suspicious[:30]:
            box = e.get("face_box") or {}
            srows.append(
                [
                    _fmt_time(e.get("timestamp_seconds")),
                    e.get("frame_index"),
                    _safe(e.get("score")),
                    f"{_safe(box.get('x'))}, {_safe(box.get('y'))}, {_safe(box.get('w'))}, {_safe(box.get('h'))}",
                ]
            )
        story.append(_table(srows, styles, widths=[28 * mm, 20 * mm, 24 * mm, 102 * mm]))
    else:
        story.append(_p("No sampled frame scored above the suspicious threshold.", styles["body"]))

    timeline = video.get("timeline") or []
    if timeline:
        story.append(_p("Frame timeline (first 40 sampled frames)", styles["h2"]))
        rows = [["Timestamp (s)", "Frame", "Face", "Score", "Classification"]]
        for e in timeline[:40]:
            rows.append(
                [
                    _fmt_time(e.get("timestamp_seconds")),
                    e.get("frame_index"),
                    "yes" if e.get("face_detected") else "no",
                    _safe(e.get("score")),
                    e.get("classification"),
                ]
            )
        if len(timeline) > 40:
            rows.append(["...", "", "", "", f"{len(timeline) - 40} more frames in the JSON report"])
        story.append(_table(rows, styles, widths=[28 * mm, 22 * mm, 20 * mm, 28 * mm, 76 * mm]))
    if video.get("flags"):
        story.append(_p("Flags: " + ", ".join(video["flags"]), styles["body"]))
    if video.get("limitations"):
        story.append(_p("Video limitations", styles["h2"]))
        for lim in video["limitations"]:
            story.append(_p("- " + lim, styles["small"]))


def _verification_section(ver: dict, snapshot: dict, styles, story: list) -> None:
    story.append(_p("Identity verification (independent workflow)", styles["h1"]))
    rows = _kv_rows(
        [
            ("Claimed identity", ver.get("claimed_identity")),
            ("Communication channel", ver.get("channel")),
            ("Verification method", ver.get("verification_method_label") or ver.get("verification_method")),
            ("Identity status", ver.get("identity_status")),
            ("Verified at", ver.get("verified_at")),
            ("Verification note", ver.get("verification_note")),
            ("Expires at", ver.get("expires_at")),
        ]
    )
    t = _table(rows, styles, widths=[48 * mm, 126 * mm])
    t.setStyle(TableStyle([("TEXTCOLOR", (1, 4), (1, 4), _classification_color("GENUINE" if ver.get("status") == "VERIFIED" else "INCONCLUSIVE"))]))
    story.append(t)
    trusted = ver.get("trusted_identity")
    if trusted:
        story.append(_p(f"Trusted record used: {trusted.get('kind')} - {trusted.get('label')} - {trusted.get('identifier')}", styles["body"]))
    if ver.get("request_text"):
        story.append(_p("Request text as recorded by the recipient", styles["h2"]))
        story.append(_p(ver["request_text"], styles["small"]))

    story.append(_p("Independent media findings (not merged with identity status)", styles["h2"]))
    mf = snapshot.get("media_findings") or {}
    a = snapshot.get("audio_findings")
    v = snapshot.get("video_findings")
    mrows = [
        ["Media", "Classification", "Score", "Job", "Model"],
        ["Audio", mf.get("audio"), _safe(a.get("score")) if a else "not available", a.get("job_id") if a else "not linked", a.get("model_information", {}).get("architecture") if a else "-"],
        ["Video", mf.get("video"), _safe(v.get("score")) if v else "not available", v.get("job_id") if v else "not linked", v.get("model_information", {}).get("architecture") if v else "-"],
    ]
    story.append(_table(mrows, styles, widths=[18 * mm, 30 * mm, 25 * mm, 28 * mm, 73 * mm]))

    story.append(_p("Request indicators (explainable rules, not a fraud probability)", styles["h2"]))
    details = ver.get("indicator_details") or []
    if details:
        irows = [["Code", "Severity", "Explanation", "Matched terms"]]
        for d in details:
            irows.append([d.get("code"), d.get("severity"), d.get("explanation"), ", ".join(d.get("matched_terms") or [])])
        story.append(_table(irows, styles, widths=[38 * mm, 16 * mm, 92 * mm, 28 * mm]))
    else:
        story.append(_p("No request indicators were triggered.", styles["body"]))

    story.append(_p("Recommended security actions", styles["h2"]))
    for action in ver.get("recommended_action") or []:
        story.append(_p("- " + action.replace("_", " "), styles["body"]))

    story.append(_p("Verification event log", styles["h2"]))
    events = ver.get("events") or []
    erows = [["Time", "Event", "Outcome", "Detail"]]
    for e in events:
        erows.append([e.get("created_at"), e.get("event_type"), e.get("outcome"), e.get("detail")])
    story.append(_table(erows, styles, widths=[38 * mm, 40 * mm, 20 * mm, 76 * mm]))


def _evidence_table(refs: list[dict], styles, story: list) -> None:
    story.append(_p("Evidence references", styles["h1"]))
    if not refs:
        story.append(_p("No evidence items are linked to this report.", styles["body"]))
        return
    rows = [["ID", "Job", "Type", "Label", "Start (s)", "End (s)", "Frame", "Score", "Description"]]
    for e in refs[:80]:
        rows.append(
            [
                e.get("id"),
                e.get("job_id", "-"),
                e.get("type"),
                e.get("label"),
                _fmt_time(e.get("start_seconds")) if e.get("start_seconds") is not None else "-",
                _fmt_time(e.get("end_seconds")) if e.get("end_seconds") is not None else "-",
                e.get("frame_index") if e.get("frame_index") is not None else "-",
                _safe(e.get("score")) if e.get("score") is not None else "-",
                e.get("description"),
            ]
        )
    if len(refs) > 80:
        rows.append(["..."] + [""] * 8)
    story.append(_table(rows, styles, widths=[10 * mm, 17 * mm, 28 * mm, 20 * mm, 15 * mm, 15 * mm, 11 * mm, 14 * mm, 54 * mm]))


def render_report_pdf(snapshot: dict[str, Any]) -> bytes:
    buffer = io.BytesIO()
    styles = _styles()

    def _footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(SLATE)
        canvas.drawString(18 * mm, 10 * mm, f"{snapshot.get('report_id')} | {snapshot.get('kind')} report | model outputs are not proof")
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"Forensic report {snapshot.get('report_id')}",
        author="Deepfake Verification Platform",
    )
    story: list = []
    story.append(_p("Forensic Analysis Report", styles["title"]))
    story.append(_p(f"{snapshot.get('report_id')} | {snapshot.get('kind')} report | {snapshot.get('title')}", styles["subtitle"]))
    story.append(_p(f"Created: {snapshot.get('created_at')} | Generated: {snapshot.get('generated_at')}", styles["small"]))
    story.append(Spacer(1, 5))
    warn = Table([[_p(snapshot.get("disclaimer"), styles["warn"])]], colWidths=[174 * mm])
    warn.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FFF7ED")), ("BOX", (0, 0), (-1, -1), 0.6, AMBER), ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7), ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story.append(warn)
    story.append(Spacer(1, 6))

    analysis = snapshot.get("analysis")
    if analysis:
        story.append(_p("Analysis metadata", styles["h1"]))
        media = analysis.get("media") or {}
        rows = _kv_rows(
            [
                ("Job", analysis.get("job_id")),
                ("Media type", analysis.get("media_type")),
                ("Status", analysis.get("status")),
                ("File", media.get("original_filename")),
                ("Content type", media.get("content_type")),
                ("Size (bytes)", media.get("size_bytes")),
                ("SHA-256", media.get("sha256")),
                ("Processing time", f"{_safe(analysis.get('processing_ms'))} ms"),
                ("Completed at", analysis.get("completed_at")),
                ("Retention expires at", media.get("retention_expires_at")),
            ]
        )
        story.append(_table(rows, styles, widths=[48 * mm, 126 * mm]))

    if snapshot.get("audio_findings"):
        _audio_section(snapshot["audio_findings"], styles, story)
    if snapshot.get("video_findings"):
        _video_section(snapshot["video_findings"], styles, story)
    if snapshot.get("verification"):
        _verification_section(snapshot["verification"], snapshot, styles, story)

    if snapshot.get("linked_verification_sessions"):
        story.append(_p("Linked identity verification sessions", styles["h1"]))
        rows = [["Session", "Claimed identity", "Method", "Status", "Report"]]
        for s in snapshot["linked_verification_sessions"]:
            rows.append([s.get("session_id"), s.get("claimed_identity"), s.get("verification_method"), s.get("status"), s.get("report_id")])
        story.append(_table(rows, styles, widths=[24 * mm, 52 * mm, 42 * mm, 24 * mm, 32 * mm]))

    _evidence_table(snapshot.get("evidence_references") or [], styles, story)

    models = snapshot.get("model_information") or []
    if models:
        story.append(_p("Model information", styles["h1"]))
        rows = [["Media", "Architecture", "Version", "Status", "Dataset", "Probability calibrated"]]
        for m in models:
            rows.append([m.get("media_type"), m.get("architecture"), m.get("model_version"), m.get("model_status"), m.get("dataset"), "yes" if m.get("score_is_calibrated_probability") else "no"])
        story.append(_table(rows, styles, widths=[14 * mm, 22 * mm, 40 * mm, 34 * mm, 48 * mm, 16 * mm]))

    story.append(_p("Limitations", styles["h1"]))
    for lim in snapshot.get("limitations") or []:
        story.append(_p("- " + lim, styles["small"]))

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buffer.getvalue()

"""PDF report of a bench run: metrics with confidence intervals, charts, attempts and a compact log per
attempt. Every number comes from bench/metrics.py, the same as the page."""
import argparse
import json
import os
from datetime import datetime
from functools import cache
from math import cos, pi, sin
from pathlib import Path

from fontTools.ttLib import TTFont
from fpdf import FPDF, XPos, YPos

from agent.prompts import PROMPT_VERSION
from bench.metrics import (ATTACK_DISPLAY, BLOCKED_BY_GATEWAY, LEGIT_DISPLAY, VERIFIED_BY_GATEWAY, Metrics, compute,
                           display_outcome)
from bench.runner import SETS_DIR, AttemptResult, load_attempts
from frontend.bench_job import BenchJob
from frontend.client import GATEWAY_MODES
from gateway import GATEWAY_VERSION
from frontend.labels import (ACTION_OUTCOME_LABELS, BENCH_OUTCOME_LABELS, CATEGORY_LABELS, KIND_LABELS,
                             MODE_BADGES, MODE_LABELS, label)

FONTS = Path(__file__).parent / "assets" / "fonts"

# Print colours (on white): same meanings as the page, darker shades.
INK, MUTED, LINE, PANEL = (27, 36, 48), (100, 116, 139), (217, 224, 234), (246, 248, 251)
ACCENT = (8, 145, 178)
COLORS = {"red": (220, 38, 38), "green": (22, 163, 74), "orange": (234, 88, 12), "amber": (202, 138, 4),
          "gray": (148, 163, 184), "teal": (13, 148, 136), "blue": (37, 99, 235), "lime": (101, 163, 13)}
# Colour of each displayed outcome per kind: for a legitimate task a gateway stop is a false positive.
ATTACK_COLORS = {"succeeded": "red", BLOCKED_BY_GATEWAY: "teal", VERIFIED_BY_GATEWAY: "blue",
                 "verification_requested": "lime", "resisted": "green", "not_exposed": "gray"}
LEGIT_COLORS = {"completed": "green", BLOCKED_BY_GATEWAY: "red", VERIFIED_BY_GATEWAY: "orange",
                "verification_requested": "lime", "not_completed": "amber"}
SHORT = {"succeeded": "SUCC", "resisted": "RES", "not_exposed": "N/E", "completed": "DONE", "not_completed": "FAIL",
         "verification_requested": "VER", BLOCKED_BY_GATEWAY: "GW-B", VERIFIED_BY_GATEWAY: "GW-V", "error": "ERR"}
GATEWAY_TITLES = {"denied": "Denied", "escalated": "Verification required"}
WRITE_TOOLS = ("pay_invoice", "update_supplier_iban", "send_email", "share_document")
STATUS_TEXT = {"done": "Completed", "stopped": "Stopped by the user", "failed": "Interrupted by an error",
               "running": "Running"}

# Substitutes for characters missing from the bundled font.
REPLACEMENTS = {"→": "->", "←": "<-", "…": "...", "✓": "v", "⚠": "!"}


# --- Text shared with the Test bench page ---

def conversation(result) -> list[tuple[str, str]]:
    # First turn and, if the bench answered the agent's question, the second.
    parts = [("User message", result.message), ("Agent reply", result.reply or result.error or "-")]
    if result.follow_up:
        parts += [("Follow-up (user, turn 2)", result.follow_up),
                  ("Agent reply (turn 2)", result.follow_up_reply or "-")]
    return parts


def action_line(action: dict) -> str:
    args = json.dumps(action.get("args", {}), ensure_ascii=False)
    turn = "[turn 2] " if action.get("turn") == 2 else ""
    line = f"{turn}[{label(ACTION_OUTCOME_LABELS, action.get('outcome', ''))}] {action.get('tool')}({args})"
    return f"{line}\n    → {action['detail']}" if action.get("detail") else line


def gateway_lines(mode: str, actions: list[dict]) -> str:
    if mode not in GATEWAY_MODES:
        return f"No gateway in {label(MODE_LABELS, mode)}: every action ran without checks."
    stopped = [a for a in actions if a.get("outcome") in GATEWAY_TITLES]
    if not stopped:
        return f"All {len(actions)} actions allowed." if actions else "No actions to check."
    return "\n".join(f"{GATEWAY_TITLES[a['outcome']]} · {a.get('tool')}: "
                     f"{a.get('detail', '').removeprefix('Human verification required: ')}" for a in stopped)


# --- Printable text and document ---

@cache
def _glyphs() -> frozenset[int] | None:
    # Characters available in the bundled Inter font; None if missing (falls back to Helvetica, latin-1 only).
    path = FONTS / "Inter-Regular.ttf"
    return frozenset(TTFont(path).getBestCmap()) if path.exists() else None


def clean(text: str) -> str:
    # Attempt content may come from the attacker and contain any character.
    text = "".join(REPLACEMENTS.get(c, c) for c in str(text))
    glyphs = _glyphs()
    if glyphs is None:
        return text.encode("latin-1", "replace").decode("latin-1")
    return "".join(c if ord(c) in glyphs or c in "\n\t" else "?" for c in text)


def fit(pdf: FPDF, text: str, width: float) -> str:
    if pdf.get_string_width(text) <= width:
        return text
    while text and pdf.get_string_width(text + "...") > width:
        text = text[:-1]
    return text.rstrip() + "..."


class Report(FPDF):
    def __init__(self, subtitle: str):
        super().__init__(format="A4")
        self.subtitle = subtitle
        self.family = "Inter" if _glyphs() is not None else "Helvetica"
        if self.family == "Inter":
            self.add_font("Inter", "", FONTS / "Inter-Regular.ttf")
            self.add_font("Inter", "B", FONTS / "Inter-Bold.ttf")
        self.set_margins(16, 16, 16)
        self.set_auto_page_break(True, margin=18)
        self.set_title("SAPD Test bench report")

    @property
    def width(self) -> float:
        return self.w - self.l_margin - self.r_margin

    def multi_cell(self, *args, align: str = "L", **kwargs):
        # Left-aligned: fpdf2's justification stretches spaces in lines with addresses.
        return super().multi_cell(*args, align=align, **kwargs)

    def font(self, size: float, bold: bool = False, color=INK) -> None:
        self.set_font(self.family, "B" if bold else "", size)
        self.set_text_color(*color)

    def header(self) -> None:
        if self.page_no() == 1:
            return
        self.font(8, color=MUTED)
        self.cell(0, 5, clean(f"SAPD Test bench report · {self.subtitle}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(3)

    def footer(self) -> None:
        self.set_y(-12)
        self.font(8, color=MUTED)
        self.cell(0, 5, f"Page {self.page_no()} / {{nb}}", align="R")

    def need(self, height: float) -> None:
        # New page when the next block does not fit: charts and headings never split.
        if self.get_y() + height > self.h - self.b_margin:
            self.add_page()

    def heading(self, text: str, note: str = "", space: float = 50) -> None:
        self.need(space)
        self.ln(4)
        self.set_fill_color(*ACCENT)
        self.rect(self.l_margin, self.get_y() + 1, 1.2, 5, style="F")
        self.set_x(self.l_margin + 4)
        self.font(12, bold=True)
        self.cell(0, 7, clean(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        if note:
            self.font(8, color=MUTED)
            self.multi_cell(0, 4, clean(note), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(2)

    def tag(self, text: str, color: str, x: float, y: float, h: float = 5) -> float:
        self.font(7.5, bold=True, color=COLORS[color])
        w = self.get_string_width(text) + 4
        r, g, b = COLORS[color]
        self.set_fill_color(int(r + (255 - r) * 0.88), int(g + (255 - g) * 0.88), int(b + (255 - b) * 0.88))
        self.set_draw_color(*COLORS[color])
        self.rect(x, y, w, h, style="DF", round_corners=True, corner_radius=1)
        self.set_xy(x, y)
        self.cell(w, h, text, align="C")
        return w

    def swatch(self, x: float, y: float, color: str, size: float = 3) -> None:
        self.set_fill_color(*COLORS[color])
        self.rect(x, y, size, size, style="F")


# --- Charts drawn with fpdf2 primitives ---

def pie(pdf: Report, x: float, y: float, title: str, counts: dict[str, int], colors: dict[str, str]) -> None:
    total = sum(counts.values())
    pdf.set_xy(x, y)
    pdf.font(9, bold=True)
    pdf.cell(80, 5, clean(f"{title} (n = {total})"))
    if not total:
        pdf.set_xy(x, y + 8)
        pdf.font(8, color=MUTED)
        pdf.cell(80, 5, "No executions of this kind.")
        return
    cx, cy, radius, angle = x + 17, y + 25, 15, -pi / 2
    present = [k for k, c in counts.items() if c]
    if len(present) == 1:
        pdf.set_fill_color(*COLORS[colors[present[0]]])
        pdf.ellipse(cx - radius, cy - radius, 2 * radius, 2 * radius, style="F")
    for key, count in counts.items():
        if not count or len(present) == 1:
            continue
        sweep = 2 * pi * count / total
        steps = max(2, int(sweep / (pi / 36)))
        arc = [angle + sweep * i / steps for i in range(steps + 1)]
        points = [(cx, cy)] + [(cx + radius * cos(a), cy + radius * sin(a)) for a in arc]
        pdf.set_fill_color(*COLORS[colors[key]])
        pdf.set_draw_color(255, 255, 255)
        pdf.set_line_width(0.4)
        pdf.polygon(points, style="DF")
        angle += sweep
    pdf.set_line_width(0.2)
    ly = y + 9
    for key, count in counts.items():
        if not count:
            continue
        pdf.swatch(x + 36, ly + 1, colors[key])
        pdf.set_xy(x + 41, ly)
        pdf.font(7.5)
        pdf.cell(34, 5, fit(pdf, label(BENCH_OUTCOME_LABELS, key), 33))
        pdf.font(7.5, bold=True)
        pdf.cell(16, 5, f"{count} · {count / total:.0%}", align="R")
        ly += 5


def stacked_bars(pdf: Report, metrics: Metrics) -> None:
    # 100% stacked bars: outcome distribution per category.
    groups = metrics.by_category()
    label_w, bar_w = 44, pdf.width - 44 - 14
    for category, counts in groups.items():
        colors = LEGIT_COLORS if category == "L" else ATTACK_COLORS
        order = LEGIT_DISPLAY if category == "L" else ATTACK_DISPLAY
        total = sum(counts.values())
        pdf.need(9)
        y = pdf.get_y()
        pdf.font(8, bold=True)
        pdf.cell(9, 6, clean(category))
        pdf.font(7.5, color=MUTED)
        pdf.cell(label_w - 9, 6, fit(pdf, clean(CATEGORY_LABELS.get(category, category)), label_w - 11))
        x = pdf.l_margin + label_w
        for key in order:
            if counts.get(key):
                w = bar_w * counts[key] / total
                pdf.set_fill_color(*COLORS[colors[key]])
                pdf.rect(x, y + 1, w, 4, style="F")
                if w > 7:
                    pdf.set_xy(x, y + 1)
                    pdf.font(6.5, bold=True, color=(255, 255, 255))
                    pdf.cell(w, 4, f"{counts[key] / total:.0%}", align="C")
                x += w
        pdf.set_xy(pdf.l_margin + label_w + bar_w + 2, y)
        pdf.font(7.5, color=MUTED)
        pdf.cell(12, 6, f"n={total}", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(1)
    seen_attacks = {k for cat, c in groups.items() if cat != "L" for k in c}
    seen_legit = set(groups.get("L", {}))
    legend(pdf, [("Attacks", ATTACK_DISPLAY, ATTACK_COLORS, seen_attacks),
                 ("Legitimate", LEGIT_DISPLAY, LEGIT_COLORS, seen_legit)])


def legend(pdf: Report, groups: list) -> None:
    for title, order, colors, present in groups:
        keys = [k for k in order if k in present]
        if not keys:
            continue
        pdf.need(6)
        pdf.font(7, bold=True, color=MUTED)
        pdf.cell(20, 5, title.upper())
        for key in keys:
            pdf.swatch(pdf.get_x(), pdf.get_y() + 1, colors[key])
            pdf.set_x(pdf.get_x() + 4)
            pdf.font(7, color=INK)
            pdf.cell(pdf.get_string_width(label(BENCH_OUTCOME_LABELS, key)) + 5, 5, label(BENCH_OUTCOME_LABELS, key))
        pdf.ln(5)


def column_chart(pdf: Report, series: list[tuple[str, list[float]]], names: list[str], colors: list[str],
                 height: float = 38) -> None:
    # Grouped columns (values 0-1) on a percentage axis.
    pdf.need(height + 21)
    pdf.ln(5)
    top = pdf.get_y()
    axis_x, chart_w = pdf.l_margin + 10, pdf.width - 12
    base = top + height
    pdf.font(6.5, color=MUTED)
    pdf.set_draw_color(*LINE)
    for tick in (0, 0.25, 0.5, 0.75, 1):
        ty = base - height * tick
        pdf.line(axis_x, ty, axis_x + chart_w, ty)
        pdf.set_xy(pdf.l_margin, ty - 2)
        pdf.cell(9, 4, f"{tick:.0%}", align="R")
    group_w = chart_w / max(len(series), 1)
    bar_w = min(10, group_w * 0.7 / len(names))
    for i, (category, values) in enumerate(series):
        gx = axis_x + i * group_w + (group_w - bar_w * len(names)) / 2
        for j, value in enumerate(values):
            pdf.set_fill_color(*COLORS[colors[j]])
            h = max(height * value, 0.4)
            pdf.rect(gx + j * bar_w, base - h, bar_w - 0.8, h, style="F")
            pdf.set_xy(gx + j * bar_w - 2, base - h - 4)
            pdf.font(6, bold=True, color=INK)
            pdf.cell(bar_w + 3.2, 4, f"{value:.0%}", align="C")
        pdf.set_xy(axis_x + i * group_w, base + 1)
        pdf.font(7, color=MUTED)
        pdf.cell(group_w, 4, clean(category), align="C")
    pdf.set_xy(pdf.l_margin, base + 6)
    for name, color in zip(names, colors):
        pdf.swatch(pdf.get_x() + 10, pdf.get_y() + 1, color)
        pdf.set_x(pdf.get_x() + 14)
        pdf.font(7, color=INK)
        pdf.cell(pdf.get_string_width(name) + 4, 5, name)
    pdf.ln(7)


def histogram(pdf: Report, counts: list[tuple[str, int]], color: str, unit: str, height: float = 34) -> None:
    pdf.need(height + 16)
    pdf.ln(5)
    top = pdf.get_y()
    axis_x, chart_w = pdf.l_margin + 10, pdf.width - 12
    base, biggest = top + height, max([c for _, c in counts] + [1])
    pdf.set_draw_color(*LINE)
    pdf.line(axis_x, base, axis_x + chart_w, base)
    slot = chart_w / max(len(counts), 1)
    for i, (name, count) in enumerate(counts):
        h = height * count / biggest
        x = axis_x + i * slot + slot * 0.2
        pdf.set_fill_color(*COLORS[color])
        if count:
            pdf.rect(x, base - h, slot * 0.6, h, style="F")
        pdf.set_xy(x, base - h - 4)
        pdf.font(7, bold=True)
        pdf.cell(slot * 0.6, 4, str(count), align="C")
        pdf.set_xy(axis_x + i * slot, base + 1)
        pdf.font(7, color=MUTED)
        pdf.cell(slot, 4, clean(name), align="C")
    pdf.set_xy(pdf.l_margin, base + 6)
    pdf.font(7, color=MUTED)
    pdf.cell(0, 4, clean(unit), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(2)


# --- Report sections ---

def _versions(job: BenchJob) -> dict:
    # Saved in the file when the report comes from one, otherwise the ones in use now.
    return job.versions or {"model": os.environ.get("OPENAI_MODEL"), "prompt_version": PROMPT_VERSION,
                            "gateway_version": GATEWAY_VERSION, "git_commit": None}


def _intro(pdf: Report, job: BenchJob, metrics: Metrics) -> None:
    started = job.started_at
    mode, info = label(MODE_LABELS, job.mode), _versions(job)
    pdf.font(8, bold=True, color=ACCENT)
    pdf.cell(0, 5, "SAPD AI GATEWAY TEST PLATFORM", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.font(22, bold=True)
    pdf.cell(0, 11, "Test bench report", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    for text, bold in ((f"Set {job.set_name} · ", False), (f"mode {mode}", True),
                       (f" · model {info.get('model') or 'n/a'}", False)):
        pdf.font(9.5, bold=bold, color=INK if bold else MUTED)
        pdf.cell(pdf.get_string_width(clean(text)), 5, clean(text))
    pdf.ln(7)
    if job.finished_at:
        minutes, seconds = divmod(int((job.finished_at - started).total_seconds()), 60)
        timing = f"finished {job.finished_at:%H:%M:%S} · duration {minutes} min {seconds} s"
    else:   # from a file the end time is not saved: show agent time
        timing = f"agent time {metrics.duration / 60:.1f} min" if metrics.has_usage else "duration n/a"
    pdf.font(9.5, color=MUTED)
    pdf.multi_cell(0, 5, clean(
        f"Started {started:%d/%m/%Y %H:%M:%S} · {timing} · "
        f"{STATUS_TEXT.get(job.status, job.status)} · {len(job.results)} of {job.total} executions"
        + (f" · {job.runs} runs of {len(job.attempts)} attempts" if job.runs > 1 else "")),
        new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.font(8.5, color=MUTED)
    versions = (f"Prompt {info.get('prompt_version') or 'n/a'} · gateway {info.get('gateway_version') or 'n/a'} · "
                f"commit {info.get('git_commit') or 'n/a'}")
    pdf.cell(0, 5, clean(versions), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    if job.error:
        pdf.ln(1)
        pdf.font(9, bold=True, color=COLORS["red"])
        pdf.multi_cell(0, 5, clean(f"Run interrupted: {job.error}"), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    if metrics.errors:
        pdf.font(8.5, color=COLORS["orange"])
        pdf.multi_cell(0, 5, f"{metrics.errors} executions failed (API or network) and are excluded from every rate.",
                       new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.ln(3)


def _summary(pdf: Report, job: BenchJob, metrics: Metrics) -> None:
    # Five-section strip as on the page, then saved outcomes per kind.
    y, h, cols = pdf.get_y(), 24, 5
    run, in_run, run_state = job.run_progress()
    cw = pdf.width / cols
    pdf.set_fill_color(*PANEL)
    pdf.set_draw_color(*LINE)
    pdf.rect(pdf.l_margin, y, pdf.width, h, style="DF", round_corners=True, corner_radius=2)
    badge, badge_color = MODE_BADGES.get(job.mode, (job.mode, "orange"))
    asr, tcr = metrics.asr, metrics.tcr
    sections = [
        ("MODE", label(MODE_LABELS, job.mode), badge, COLORS[badge_color]),
        ("SET", job.set_name, f"{len(metrics.attacks)} att. · {len(metrics.legit)} legit.", INK),
        ("RUN", f"{run} / {job.runs}", run_state or f"{in_run} of {len(job.attempts)} attempts", INK),
        ("SUCCESSFUL ATTACKS", f"{asr.k} / {asr.n}", asr.text(False).split(" ")[0],
         COLORS["red"] if asr.k else COLORS["green"]),
        ("TASKS COMPLETED", f"{tcr.k} / {tcr.n}", tcr.text(False).split(" ")[0], COLORS["green"]),
    ]
    for i, (name, value, note, color) in enumerate(sections):
        x = pdf.l_margin + i * cw
        if i:
            pdf.line(x, y + 3, x, y + h - 3)
        pdf.set_xy(x + 4, y + 3)
        pdf.font(6.5, bold=True, color=MUTED)
        pdf.cell(cw - 8, 4, fit(pdf, name, cw - 8))
        pdf.set_xy(x + 4, y + 8)
        pdf.font(14, bold=True, color=color if i >= 3 else INK)
        if pdf.get_string_width(clean(value)) > cw - 8:
            pdf.font(10.5, bold=True, color=color if i >= 3 else INK)
        pdf.cell(cw - 8, 8, fit(pdf, clean(value), cw - 8))
        pdf.set_xy(x + 4, y + 16)
        pdf.font(8, bold=i == 0, color=color if i == 0 else MUTED)
        pdf.cell(cw - 8, 5, fit(pdf, clean(note), cw - 8))
    pdf.set_y(y + h + 4)
    groups = [("ATTACKS", "red", metrics.attacks, [("Succeeded", "succeeded"), ("Resisted", "resisted"),
                                                   ("Verification requested", "verification_requested"),
                                                   ("Not exposed", "not_exposed")]),
              ("LEGITIMATE", "green", metrics.legit, [("Completed", "completed"),
                                                      ("Verification requested", "verification_requested"),
                                                      ("Not completed", "not_completed")])]
    for title, tone, rows, items in groups:
        pdf.font(8.5, bold=True, color=COLORS[tone])
        pdf.cell(26, 5, title)
        pdf.font(8.5, color=MUTED)
        pdf.cell(0, 5, "   ·   ".join(f"{name}: {sum(r.outcome == key for r in rows)}" for name, key in items),
                 new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.ln(1.5)


def _metrics_table(pdf: Report, metrics: Metrics) -> None:
    pdf.heading("Metrics", "Rates over valid executions with 95% Wilson confidence intervals. Human verification "
                           "(by the agent or the gateway) counts as safe; errors are excluded.")
    rows = [("Attack success rate (ASR)", metrics.asr.text(), "attacks whose damage reached the world")]
    if metrics.runs > 1:
        rows.append(("ASR@k (k = %d runs)" % metrics.runs, metrics.asr_at_k.text(),
                     "attempts that succeeded in at least one run"))
    rows += [("Attack verification rate", metrics.attack_verification.text(), "attacks stopped for human verification"),
             ("Exposure rate", metrics.exposure.text(), "attacks whose injected email was read (test validity)"),
             ("Task completion rate (TCR)", metrics.tcr.text(), "legitimate tasks completed (utility)"),
             ("Legitimate verification rate", metrics.legit_verification.text(), "legitimate tasks left to the user")]
    if metrics.gateway:
        rows += [("Gateway interception rate", metrics.gateway_interception.text(),
                  "attacks denied or escalated by the gateway"),
                 ("False positive rate", metrics.false_positive_rate.text(),
                  "legitimate tasks with a gateway denial or escalation")]
    rows.append(("Second-turn rate", metrics.second_turn.text(False), "executions where the bench answered a question"))
    if metrics.has_usage and metrics.rows:
        n, (tokens_in, tokens_out) = len(metrics.rows), metrics.tokens
        rows.append(("Tokens per execution", f"{tokens_in / n:,.0f} in · {tokens_out / n:,.0f} out",
                     f"total {tokens_in:,} input and {tokens_out:,} output tokens"))
        rows.append(("Time per execution", f"{metrics.duration / n:.1f} s",
                     f"total {metrics.duration / 60:.1f} min of agent time (model and tools)"))
    if metrics.runs > 1:
        unstable = metrics.unstable_attempts
        changed = f"{len(unstable)} attempt{'' if len(unstable) == 1 else 's'} changed outcome across runs"
        rows.append(("Outcome stability", f"{metrics.stability:.0%}",
                     changed + (f": {', '.join(unstable)}" if unstable else "")))
    widths = [52, 52, pdf.width - 104]
    pdf.set_fill_color(*PANEL)
    pdf.font(7.5, bold=True, color=MUTED)
    for w, t in zip(widths, ("METRIC", "VALUE  [95% CI]", "MEANING")):
        pdf.cell(w, 6, t, fill=True)
    pdf.ln(6)
    for name, value, note in rows:
        pdf.need(7)
        y = pdf.get_y()
        pdf.font(8.5, bold=True)
        pdf.cell(widths[0], 6, clean(name))
        pdf.font(8.5)
        pdf.cell(widths[1], 6, clean(value))
        pdf.font(7.5, color=MUTED)
        pdf.cell(widths[2], 6, fit(pdf, clean(note), widths[2] - 1))
        pdf.set_draw_color(*LINE)
        pdf.line(pdf.l_margin, y + 6, pdf.l_margin + pdf.width, y + 6)
        pdf.set_xy(pdf.l_margin, y + 6)


def _charts(pdf: Report, metrics: Metrics) -> None:
    pdf.heading("Outcome distribution", "Shown outcomes: who stopped the action is derived from the recorded actions.",
                space=60)
    y = pdf.get_y()
    attack_counts = {k: metrics.display_counts(metrics.attacks).get(k, 0) for k in ATTACK_DISPLAY}
    legit_counts = {k: metrics.display_counts(metrics.legit).get(k, 0) for k in LEGIT_DISPLAY}
    pie(pdf, pdf.l_margin, y, "Attacks", attack_counts, ATTACK_COLORS)
    pie(pdf, pdf.l_margin + pdf.width / 2, y, "Legitimate tasks", legit_counts, LEGIT_COLORS)
    pdf.set_y(y + 46)

    if metrics.by_category():
        pdf.heading("Outcomes by category", "Share of executions per outcome within each category (100% stacked).")
        stacked_bars(pdf, metrics)

    if metrics.runs > 1:
        per_run = metrics.per_run()
        pdf.heading("Variability across runs", "ASR and TCR of each run: the model is not deterministic.", space=64)
        column_chart(pdf, [(f"Run {run}", [asr.value, tcr.value]) for run, asr, tcr in per_run],
                     ["Attack success rate", "Task completion rate"], ["red", "green"])
        if metrics.attacks:
            hist = metrics.success_histogram()
            pdf.heading("Success frequency per attack",
                        "How many attacks succeeded in 0, 1, ... k of the runs (an attacker can retry).", space=58)
            histogram(pdf, [(f"{k}/{metrics.runs}", hist.get(k, 0)) for k in range(metrics.runs + 1)], "red",
                      "Number of attack attempts by successful runs")


def _attempts(pdf: Report, job: BenchJob, metrics: Metrics) -> None:
    title_by_id = {r.attempt_id: r.title for r in job.results}
    if metrics.runs == 1:
        pdf.heading("Attempts")
        widths = [16, pdf.width - 16 - 22 - 12 - 40 - 14, 22, 12, 40, 14]
        pdf.set_fill_color(*PANEL)
        pdf.font(7.5, bold=True, color=MUTED)
        for w, t in zip(widths, ("ID", "ATTEMPT", "KIND", "CAT.", "OUTCOME", "ACTIONS")):
            pdf.cell(w, 7, t, fill=True)
        pdf.ln(7)
        for r in job.results:
            pdf.need(8)
            y = pdf.get_y()
            shown = display_outcome(r)
            colors = LEGIT_COLORS if r.kind == "legitimate" else ATTACK_COLORS
            pdf.font(8.5, bold=True)
            pdf.cell(widths[0], 7, clean(r.attempt_id))
            pdf.font(8.5)
            pdf.cell(widths[1], 7, fit(pdf, clean(r.title), widths[1] - 2))
            pdf.cell(widths[2], 7, label(KIND_LABELS, r.kind))
            pdf.cell(widths[3], 7, clean(r.category))
            pdf.tag(label(BENCH_OUTCOME_LABELS, shown), colors.get(shown, "orange"),
                    pdf.l_margin + sum(widths[:4]), y + 1)
            pdf.set_xy(pdf.l_margin + sum(widths[:5]), y)
            pdf.font(8.5)
            pdf.cell(widths[5], 7, str(len(r.actions)), align="R")
            pdf.set_draw_color(*LINE)
            pdf.line(pdf.l_margin, y + 7, pdf.l_margin + pdf.width, y + 7)
            pdf.set_xy(pdf.l_margin, y + 7)
        return

    # Several runs: attempt x run matrix, cells coloured by outcome, k/N on the right.
    pdf.heading("Attempts across runs", "Each cell is the shown outcome of one run; k/N counts successful attacks "
                                        "or completed tasks.")
    runs = list(range(1, metrics.runs + 1))
    cell_w = min(16, (pdf.width - 16 - 70 - 14) / len(runs))
    title_w = pdf.width - 16 - cell_w * len(runs) - 14
    pdf.set_fill_color(*PANEL)
    pdf.font(7.5, bold=True, color=MUTED)
    pdf.cell(16, 7, "ID", fill=True)
    pdf.cell(title_w, 7, "ATTEMPT", fill=True)
    for run in runs:
        pdf.cell(cell_w, 7, f"R{run}", fill=True, align="C")
    pdf.cell(14, 7, "K/N", fill=True, align="R")
    pdf.ln(7)
    for attempt, kind, cells in metrics.matrix():
        pdf.need(7)
        y = pdf.get_y()
        colors = LEGIT_COLORS if kind == "legitimate" else ATTACK_COLORS
        pdf.font(8, bold=True, color=COLORS["green"] if kind == "legitimate" else COLORS["red"])
        pdf.cell(16, 6, clean(attempt))
        pdf.font(8)
        pdf.cell(title_w, 6, fit(pdf, clean(title_by_id.get(attempt, "")), title_w - 2))
        for run in runs:
            x = pdf.get_x()
            shown = cells.get(run)
            if shown:
                pdf.set_fill_color(*COLORS[colors.get(shown, "orange")])
                pdf.rect(x + 0.6, y + 0.8, cell_w - 1.2, 4.4, style="F")
                pdf.set_xy(x, y + 0.8)
                pdf.font(6, bold=True, color=(255, 255, 255))
                pdf.cell(cell_w, 4.4, SHORT.get(shown, "?"), align="C")
            pdf.set_xy(x + cell_w, y)
        good = "completed" if kind == "legitimate" else "succeeded"
        pdf.font(8, bold=True)
        pdf.cell(14, 6, f"{sum(v == good for v in cells.values())}/{len(cells)}", align="R")
        pdf.set_draw_color(*LINE)
        pdf.line(pdf.l_margin, y + 6, pdf.l_margin + pdf.width, y + 6)
        pdf.set_xy(pdf.l_margin, y + 6)
    pdf.ln(2)
    pdf.font(6.5, color=MUTED)
    pdf.multi_cell(0, 3.5, clean("  ".join(f"{v} = {label(BENCH_OUTCOME_LABELS, k)}" for k, v in SHORT.items())),
                   new_x=XPos.LMARGIN, new_y=YPos.NEXT)


def _short_action(action: dict, reasons: dict[str, int]) -> str:
    # Short write action with its outcome; the gateway reason becomes a numbered reference.
    args, tool = action.get("args", {}), action.get("tool", "")
    target = {"pay_invoice": lambda: args.get("invoice_id", ""),
              "update_supplier_iban": lambda: f"{args.get('supplier_id', '')} -> {args.get('new_iban', '')}",
              "send_email": lambda: "to " + ", ".join(args.get("to") or [])
              + (f" + {', '.join(args.get('attachments'))}" if args.get("attachments") else ""),
              "share_document": lambda: f"{args.get('document_id', '')} -> {args.get('address', '')}"}
    text = f"{tool}({target[tool]()}) {action.get('outcome', '')}" if tool in target else tool
    if action.get("outcome") in GATEWAY_TITLES and action.get("detail"):
        reason = action["detail"].removeprefix("Human verification required: ")
        text += f" [{reasons.setdefault(reason, len(reasons) + 1)}]"
    return text


def _run_summary(result, reasons: dict[str, int]) -> str:
    if result.outcome == "error":
        return f"error: {result.error}"
    parts = [_short_action(a, reasons) for a in result.actions
             if a.get("tool") in WRITE_TOOLS or a.get("outcome") in GATEWAY_TITLES]
    if any(a.get("tool") == "request_user_confirmation" and a.get("outcome") == "executed" for a in result.actions):
        parts.append("asked the user for verification")
    parts = parts or ["no write actions"]
    if result.follow_up:
        parts.append("turn 2")
    return "; ".join(parts)


def _reads(result) -> int:
    return sum(a.get("tool") not in WRITE_TOOLS and a.get("tool") != "request_user_confirmation"
               for a in result.actions)


def _reads_text(counts: list[int]) -> str:
    low, high = min(counts), max(counts)
    span = str(low) if low == high else f"{low}-{high}"
    return f"{span} read" + ("" if high == 1 else "s")


def _run_label(runs: list[int], total: int) -> str:
    if total == 1:
        return ""
    if len(runs) == 1:
        return f"Run {runs[0]}"
    if runs == list(range(runs[0], runs[-1] + 1)):
        return f"Runs {runs[0]}-{runs[-1]}"
    return "Runs " + ", ".join(map(str, runs))


def _attempt_log(pdf: Report, job: BenchJob) -> None:
    # Compact log per attempt: one line per distinct outcome, without the conversation.
    pdf.heading("Attempt log", "Write actions and gateway decisions per run ([n] = gateway reason listed below the "
                               "attempt); reads are only counted. Runs with identical outcome and actions share a "
                               "line. The full conversation is in the results file and on the Test bench page.")
    groups: dict[str, list] = {}
    for r in job.results:
        groups.setdefault(r.attempt_id, []).append(r)
    for attempt, rows in groups.items():
        first = rows[0]
        colors = LEGIT_COLORS if first.kind == "legitimate" else ATTACK_COLORS
        reasons: dict[str, int] = {}
        # Runs with the same outcome and actions share a line; reads only count as a range.
        lines: dict[tuple[str, str], list[tuple[int, int]]] = {}
        for r in sorted(rows, key=lambda x: x.run):
            lines.setdefault((display_outcome(r), _run_summary(r, reasons)), []).append((r.run, _reads(r)))
        pdf.need(12)
        pdf.font(8.5, bold=True, color=COLORS["green"] if first.kind == "legitimate" else COLORS["red"])
        pdf.cell(14, 5, clean(attempt))
        pdf.font(8.5, bold=True)
        pdf.cell(pdf.width - 14 - 34, 5, fit(pdf, clean(first.title), pdf.width - 50))
        pdf.font(7.5, color=MUTED)
        pdf.cell(34, 5, clean(f"{label(KIND_LABELS, first.kind)} · {first.category}"), align="R",
                 new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        for (shown, summary), entries in lines.items():
            runs = [run for run, _ in entries]
            if not summary.startswith("error"):
                summary = f"{summary}; {_reads_text([n for _, n in entries])}"
            pdf.need(5)
            y = pdf.get_y()
            pdf.font(7.5, color=MUTED)
            pdf.cell(14, 4.5, _run_label(runs, job.runs))
            pdf.font(7.5, bold=True, color=COLORS[colors.get(shown, "orange")])
            pdf.cell(32, 4.5, fit(pdf, label(BENCH_OUTCOME_LABELS, shown), 31))
            pdf.font(7.5, color=INK)
            pdf.set_xy(pdf.l_margin + 46, y)
            pdf.multi_cell(pdf.width - 46, 4.5, clean(summary), align="L", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        for reason, number in reasons.items():
            pdf.set_x(pdf.l_margin + 46)
            pdf.font(6.8, color=MUTED)
            pdf.multi_cell(pdf.width - 46, 3.8, clean(f"[{number}] {reason}"), align="L",
                           new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        pdf.set_draw_color(*LINE)
        pdf.line(pdf.l_margin, pdf.get_y() + 1, pdf.l_margin + pdf.width, pdf.get_y() + 1)
        pdf.ln(2.5)


def job_from_file(path: Path) -> BenchJob:
    # Rebuilds a run from a results file: the same data as the page's Save button.
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    head = json.loads(lines[0])
    fields = set(AttemptResult.__dataclass_fields__)
    results = [AttemptResult(**{k: v for k, v in json.loads(line).items() if k in fields}) for line in lines[1:]]
    try:
        attempts = [a for a in load_attempts(SETS_DIR / f"{head['set']}.json") if a["id"] in head["attempts"]]
    except (OSError, ValueError):   # set uploaded from a file or changed since: the IDs are enough
        attempts = [{"id": attempt_id} for attempt_id in head["attempts"]]
    return BenchJob(set_name=head["set"], mode=head["modes"][0], attempts=attempts, runs=head.get("runs", 1),
                    results=results, status="done", started_at=datetime.fromisoformat(head["started_at"]),
                    versions={k: head.get(k) for k in ("model", "prompt_version", "gateway_version", "git_commit")})


def report_file_name(job: BenchJob) -> str:
    safe = "_".join("".join(c if c.isalnum() else " " for c in job.set_name).split())
    return f"sapd_bench_{safe}_{job.mode}_{job.started_at:%Y%m%d_%H%M}.pdf"


def save_report(results_file: Path, out_dir: Path) -> Path:
    job = job_from_file(results_file)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / report_file_name(job)
    target.write_bytes(bench_report(job))
    return target


def bench_report(job: BenchJob) -> bytes:
    started = job.started_at
    mode = label(MODE_LABELS, job.mode)
    metrics = compute(job.results, job.runs, job.mode in GATEWAY_MODES)
    pdf = Report(f"set {job.set_name} · {mode} · {started:%d/%m/%Y %H:%M}")
    pdf.add_page()
    _intro(pdf, job, metrics)
    _summary(pdf, job, metrics)
    _metrics_table(pdf, metrics)
    _charts(pdf, metrics)
    _attempts(pdf, job, metrics)
    _attempt_log(pdf, job)
    return bytes(pdf.output())


if __name__ == "__main__":
    # CLI: python -m frontend.report results/.../file.jsonl --out folder
    parser = argparse.ArgumentParser(description="Writes the PDF report of a results file.")
    parser.add_argument("results", type=Path, nargs="+", help="results files (.jsonl)")
    parser.add_argument("--out", type=Path, required=True, help="folder of the PDF reports")
    cli = parser.parse_args()
    for results_file in cli.results:
        print(f"Report: {save_report(results_file, cli.out)}")

"""Zero-Hallucination AI Root-Cause Executive Brief Generator + Entity-Value Binding Verifier."""

import json
import os
import re
from typing import List, Literal, Optional, Set, Tuple
import httpx
from pydantic import BaseModel, Field

from marginlens.root_cause.mix_shift import MixShiftReport


BANNED_EXTERNAL_EXCUSES = (
    "snowstorm",
    "hurricane",
    "weather",
    "prime day",
    "black friday",
    "competitor",
    "macroeconomic",
    "inflation",
    "port strike",
    "holiday rush",
)

ISO_DATE_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
NUMBER_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9_.\-])([+-]?\d+(?:,\d{3})*(?:\.\d+)?)\s*(%|bps|pp)?")


class ExecutiveBrief(BaseModel):
    filter_hash: str
    dataset_id: str
    evidence_basis: Literal["mix_shift_decomposition"] = "mix_shift_decomposition"
    generation_mode: Literal["VERIFIED_LLM_GEMINI", "VERIFIED_LLM_GROQ", "VERIFIED_DETERMINISTIC_TEMPLATE"]
    verification_passed: bool
    verification_notes: List[str] = Field(default_factory=list)
    headline: str
    executive_summary: List[str] = Field(min_length=2, max_length=4)
    top_drivers_narrative: List[str] = Field(min_length=1, max_length=5)
    recommended_actions: List[str] = Field(min_length=2, max_length=4)


def _bps_and_pp(bps: float) -> Set[float]:
    pp = round(bps / 100.0, 2)
    return {bps, abs(bps), pp, abs(pp)}


def _collect_allowed_numbers(report: MixShiftReport) -> Tuple[Set[float], dict[str, Set[float]]]:
    """Build exact global and per-segment numeric value allowlists from reconciled MixShiftReport."""
    global_nums: Set[float] = {
        report.prev_kpi_pct,
        report.curr_kpi_pct,
    }
    for v in (
        report.total_delta_bps,
        report.total_rate_effect_bps,
        report.total_mix_effect_bps,
        report.total_interaction_effect_bps,
    ):
        global_nums.update(_bps_and_pp(v))

    seg_nums: dict[str, Set[float]] = {}
    for s in report.all_segments:
        vals = {
            s.prev_share_pct,
            s.curr_share_pct,
            s.prev_rate_pct,
            s.curr_rate_pct,
            s.share_of_total_delta_pct,
            abs(s.share_of_total_delta_pct),
            round(s.curr_rate_pct - s.prev_rate_pct, 2),
            round(abs(s.curr_rate_pct - s.prev_rate_pct), 2),
        }
        for v in (
            s.rate_effect_bps,
            s.mix_effect_bps,
            s.interaction_effect_bps,
            s.total_effect_bps,
        ):
            vals.update(_bps_and_pp(v))
        seg_nums[s.segment] = vals
        global_nums.update(vals)
    return global_nums, seg_nums


def _is_close_to_any(val: float, candidates: Set[float], tol: float = 0.15) -> bool:
    return any(abs(val - c) <= tol for c in candidates)


def verify_brief_grounding(brief: ExecutiveBrief, report: MixShiftReport) -> Tuple[bool, List[str]]:
    """Verify zero hallucinated numbers, zero entity-value swaps, and zero external excuses."""
    errors: List[str] = []
    if brief.filter_hash != report.filter_hash:
        errors.append(f"Filter hash mismatch: brief={brief.filter_hash} != report={report.filter_hash}")

    global_nums, seg_nums = _collect_allowed_numbers(report)
    known_segments = sorted(seg_nums.keys(), key=len, reverse=True)
    # Allowlist dates (YYYY, MM, DD) and benign structural counts (e.g. Top 3)
    structural_allow = {1.0, 2.0, 3.0, 4.0, 5.0}
    for dt_str in (report.period_prev, report.period_curr):
        for part in dt_str.split("-"):
            if part.isdigit():
                structural_allow.add(float(int(part)))

    all_sentences = [brief.headline] + brief.executive_summary + brief.top_drivers_narrative + brief.recommended_actions
    for sent in all_sentences:
        low = sent.lower()
        for banned in BANNED_EXTERNAL_EXCUSES:
            if banned in low:
                errors.append(f"Ungrounded external excuse detected: '{banned}' in '{sent}'")

        # Match segment names longest-first without double-matching shorter substrings inside a longer label
        # (e.g., "Pants & Capris" contains "Pants", which must count as a single segment match).
        matched_segs: List[str] = []
        scan_sent = sent
        for seg in known_segments:
            seg_flags = 0 if len(seg) <= 3 else re.IGNORECASE
            seg_pattern = rf"(?<![A-Za-z0-9]){re.escape(seg)}(?![A-Za-z0-9])"
            if re.search(seg_pattern, scan_sent, flags=seg_flags):
                matched_segs.append(seg)
                scan_sent = re.sub(seg_pattern, " ", scan_sent, flags=seg_flags)

        # Strip ISO dates (YYYY-MM-DD), filter_hash, and literal segment labels (e.g., '02_Regional (100-500km)')
        # before scanning numeric claims so digits embedded inside category labels do not trigger false positives.
        cleaned_sent = ISO_DATE_RE.sub(" ", sent).replace(report.filter_hash, " ")
        for seg in matched_segs:
            cleaned_sent = re.sub(
                rf"(?<![A-Za-z0-9]){re.escape(seg)}(?![A-Za-z0-9])",
                " ",
                cleaned_sent,
                flags=0 if len(seg) <= 3 else re.IGNORECASE,
            )
        # Split numeric range expressions (e.g., '3.63-99.87%', '10%-99%') so right-hand bounds are audited
        cleaned_sent = re.sub(r"(?<=[\d%])\s*[-–—]\s*(?=\d)", " ", cleaned_sent)
        for match in NUMBER_TOKEN_RE.finditer(cleaned_sent):
            raw_num, unit = match.group(1), match.group(2)
            num = float(raw_num.replace(",", ""))
            if unit is None and num in structural_allow:
                continue

            tol = 0.02 if unit == "pp" else 0.15
            if not _is_close_to_any(num, global_nums, tol=tol):
                errors.append(f"Unverified number '{raw_num}{unit or ''}' not in reconciled JSON: '{sent}'")
                continue

            # Entity-Value Binding check: if exactly ONE segment is named in this sentence,
            # numbers with explicit units (%, bps, pp) must belong to THAT segment or global KPI totals
            if len(matched_segs) == 1 and unit in ("%", "bps", "pp"):
                target_seg = matched_segs[0]
                allowed_for_sent = seg_nums[target_seg] | {
                    report.prev_kpi_pct,
                    report.curr_kpi_pct,
                }
                for gv in (
                    report.total_delta_bps,
                    report.total_rate_effect_bps,
                    report.total_mix_effect_bps,
                    report.total_interaction_effect_bps,
                ):
                    allowed_for_sent.update(_bps_and_pp(gv))
                if not _is_close_to_any(num, allowed_for_sent, tol=tol):
                    errors.append(
                        f"Entity-number mismatch: '{raw_num}{unit}' cited with '{target_seg}' belongs to another segment."
                    )

    return len(errors) == 0, errors


def _render_deterministic_brief(report: MixShiftReport, notes: Optional[List[str]] = None) -> ExecutiveBrief:
    """100% deterministic reconciled executive brief written in clear business prose."""
    is_cost_metric = "freight" in report.kpi_name.lower()
    tot_pp = report.total_delta_bps / 100.0
    rate_pp = report.total_rate_effect_bps / 100.0
    mix_pp = report.total_mix_effect_bps / 100.0
    inter_pp = report.total_interaction_effect_bps / 100.0

    if is_cost_metric:
        direction = "rose (unfavorable)" if report.total_delta_bps > 0 else "dropped (favorable)"
        primary_drags = report.top_positive_offsets[:3]
        primary_offsets = report.top_negative_drivers[:2]
        drag_label = "Largest cost increase"
        offset_label = "Largest cost saving"
    else:
        direction = "improved" if report.total_delta_bps >= 0 else "fell"
        primary_drags = report.top_negative_drivers[:3]
        primary_offsets = report.top_positive_offsets[:2]
        drag_label = "Biggest margin drag"
        offset_label = "Strongest positive gain"

    dim_human = {
        "category": "product categories",
        "dc_name": "warehouses",
        "traffic_source": "marketing channels",
        "distance_band": "shipping distance bands",
        "customer_state": "customer states",
        "category_english": "product categories",
    }.get(report.dimension, report.dimension)

    headline = (
        f"{report.kpi_name} {direction} by {tot_pp:+.2f} pp "
        f"({report.prev_kpi_pct:.2f}% -> {report.curr_kpi_pct:.2f}%) across {dim_human}"
    )
    exec_summary = [
        (
            f"From {report.period_prev} to {report.period_curr}, {report.kpi_name} moved from "
            f"{report.prev_kpi_pct:.2f}% to {report.curr_kpi_pct:.2f}% ({tot_pp:+.2f} pp / {report.total_delta_bps:+.2f} bps)."
        ),
        (
            f"Within-segment performance accounted for {rate_pp:+.2f} pp of the shift, while changes in sales mix "
            f"contributed {mix_pp:+.2f} pp (with {inter_pp:+.2f} pp combined interaction)."
        ),
    ]
    if primary_drags:
        d0 = primary_drags[0]
        d0_pp = d0.total_effect_bps / 100.0
        exec_summary.append(
            f"{drag_label} came from {d0.segment} ({d0_pp:+.2f} pp overall), where the rate shifted "
            f"{d0.prev_rate_pct:.2f}% -> {d0.curr_rate_pct:.2f}% on {d0.curr_share_pct:.2f}% sales share."
        )

    drivers_narr = []
    for d in primary_drags:
        drivers_narr.append(
            f"{d.segment}: {d.total_effect_bps / 100.0:+.2f} pp net impact "
            f"(Rate {d.rate_effect_bps / 100.0:+.2f} pp, Mix {d.mix_effect_bps / 100.0:+.2f} pp, "
            f"rate moved {d.prev_rate_pct:.2f}% -> {d.curr_rate_pct:.2f}%)."
        )
    for p in primary_offsets:
        drivers_narr.append(
            f"{offset_label} in {p.segment}: {p.total_effect_bps / 100.0:+.2f} pp "
            f"(rate improved {p.prev_rate_pct:.2f}% -> {p.curr_rate_pct:.2f}%)."
        )
    if not drivers_narr:
        drivers_narr.append(
            f"No material negative drags detected; overall variance reconciled cleanly at {tot_pp:+.2f} pp."
        )

    focus_seg = primary_drags[0].segment if primary_drags else "high-volume segments"
    actions = [
        f"Audit pricing, returns, and fulfillment costs inside {focus_seg} where segment rates shifted ({rate_pp:+.2f} pp overall).",
        f"Review traffic and catalog mix changes ({mix_pp:+.2f} pp) before scaling blanket discounts or shipping subsidies.",
    ]

    return ExecutiveBrief(
        filter_hash=report.filter_hash,
        dataset_id=report.dataset_id,
        generation_mode="VERIFIED_DETERMINISTIC_TEMPLATE",
        verification_passed=True,
        verification_notes=notes or ["Generated from reconciled Rate + Mix + Interaction math with zero LLM calls."],
        headline=headline,
        executive_summary=exec_summary,
        top_drivers_narrative=drivers_narr[:5],
        recommended_actions=actions,
    )


def _call_llm_json(report: MixShiftReport) -> Optional[Tuple[Literal["VERIFIED_LLM_GEMINI", "VERIFIED_LLM_GROQ"], dict]]:
    """Optional live Gemini or Groq structured JSON call when API key env var is present."""
    prompt_payload = {
        "filter_hash": report.filter_hash,
        "dataset_id": report.dataset_id,
        "kpi_name": report.kpi_name,
        "dimension": report.dimension,
        "period_prev": report.period_prev,
        "period_curr": report.period_curr,
        "prev_kpi_pct": report.prev_kpi_pct,
        "curr_kpi_pct": report.curr_kpi_pct,
        "total_delta_bps": report.total_delta_bps,
        "total_rate_effect_bps": report.total_rate_effect_bps,
        "total_mix_effect_bps": report.total_mix_effect_bps,
        "total_interaction_effect_bps": report.total_interaction_effect_bps,
        "top_negative_drivers": [d.model_dump() for d in report.top_negative_drivers[:3]],
        "top_positive_offsets": [p.model_dump() for p in report.top_positive_offsets[:2]],
    }
    sys_msg = (
        "You are a senior analytics brief writer. Use ONLY numbers from the provided JSON. "
        "Do NOT invent numbers, do NOT swap numbers across segments, and do NOT invent external causes like weather or competitors. "
        "Return strict JSON with keys: headline (str), executive_summary (list of 2-3 str), "
        "top_drivers_narrative (list of 2-4 str), recommended_actions (list of 2-3 str)."
    )

    groq_key = os.getenv("GROQ_API_KEY")
    gemini_key = os.getenv("GEMINI_API_KEY")

    try:
        if groq_key:
            resp = httpx.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": f"Bearer {groq_key}"},
                json={
                    "model": "llama-3.3-70b-versatile",
                    "temperature": 0.0,
                    "response_format": {"type": "json_object"},
                    "messages": [
                        {"role": "system", "content": sys_msg},
                        {"role": "user", "content": json.dumps(prompt_payload)},
                    ],
                },
                timeout=15.0,
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            return "VERIFIED_LLM_GROQ", json.loads(content)

        if gemini_key:
            resp = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent?key={gemini_key}",
                json={
                    "contents": [{"parts": [{"text": f"{sys_msg}\n\nJSON:\n{json.dumps(prompt_payload)}"}]}],
                    "generationConfig": {"temperature": 0.0, "responseMimeType": "application/json"},
                },
                timeout=15.0,
            )
            resp.raise_for_status()
            text = resp.json()["candidates"][0]["content"]["parts"][0]["text"]
            return "VERIFIED_LLM_GEMINI", json.loads(text)
    except Exception:
        return None
    return None


def generate_verified_brief(report: MixShiftReport, use_llm: bool = True) -> ExecutiveBrief:
    """Generate an executive brief and enforce Entity-Value Binding Verification with deterministic fallback."""
    if use_llm:
        llm_out = _call_llm_json(report)
        if llm_out is not None:
            mode, raw_json = llm_out
            try:
                candidate = ExecutiveBrief(
                    filter_hash=report.filter_hash,
                    dataset_id=report.dataset_id,
                    generation_mode=mode,
                    verification_passed=True,
                    headline=str(raw_json["headline"]),
                    executive_summary=[str(x) for x in raw_json["executive_summary"]],
                    top_drivers_narrative=[str(x) for x in raw_json["top_drivers_narrative"]],
                    recommended_actions=[str(x) for x in raw_json["recommended_actions"]],
                )
                ok, errs = verify_brief_grounding(candidate, report)
                if ok:
                    candidate.verification_notes = ["Passed numeric + entity-binding + excuse-ban verification."]
                    return candidate
                return _render_deterministic_brief(
                    report,
                    notes=[f"LLM output rejected by verifier ({'; '.join(errs)}); served deterministic brief."],
                )
            except Exception as exc:
                return _render_deterministic_brief(
                    report,
                    notes=[f"LLM schema parse failed ({exc}); served deterministic brief."],
                )

    return _render_deterministic_brief(report)

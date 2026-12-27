"""MarginLens FastAPI Backend Server (DuckDB + Phase 4/5 Analytics)."""

from collections import defaultdict, deque
import os
import threading
import time
from typing import Any, Deque, Dict, List, Literal, Optional
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from apps.api.services import (
    compute_root_cause_brief,
    get_experiments_payload,
    get_funnel_cohorts_payload,
    get_olist_logistics_payload,
    get_overview_payload,
    get_uplift_payload,
    simulate_experiment,
)


app = FastAPI(
    title="MarginLens Decision API",
    version="1.0.0",
    description="Domain-isolated E-Commerce Profit Leakage, Experimentation, Uplift, and Verified Root-Cause API.",
)

default_origins = [
    "http://localhost:3000",
    "http://127.0.0.1:3000",
]
extra_origins = [o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()]
origin_regex = os.getenv("ALLOWED_ORIGIN_REGEX", r"^https://margin[-a-z0-9]*\.vercel\.app$").strip() or None

app.add_middleware(
    CORSMiddleware,
    allow_origins=default_origins + extra_origins,
    allow_origin_regex=origin_regex,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)


_POST_RATE_LOCK = threading.Lock()
_POST_RATE_BUCKETS: Dict[str, Deque[float]] = defaultdict(deque)
_POST_LIMIT_PER_MIN = int(os.getenv("POST_RATE_LIMIT_PER_MIN", "45"))


def _enforce_post_rate_limit(request: Request) -> None:
    """Protect CPU/LLM POST endpoints against burst abuse on small containers."""
    client_host = request.client.host if request.client else "unknown"
    if client_host in ("testclient",):
        return
    now = time.monotonic()
    with _POST_RATE_LOCK:
        bucket = _POST_RATE_BUCKETS[client_host]
        while bucket and now - bucket[0] > 60.0:
            bucket.popleft()
        if len(bucket) >= _POST_LIMIT_PER_MIN:
            raise HTTPException(
                status_code=429,
                detail="Too many simulation or brief requests; please wait a moment before retrying.",
            )
        bucket.append(now)


class ExperimentSimulateRequest(BaseModel):
    scenario: Literal["hillstrom_mens", "hillstrom_womens", "uci_yr1_yr2"] = "hillstrom_mens"
    mde_relative: float = Field(default=0.25, ge=0.02, le=0.80)
    winsorize_policy: Literal["auto", "standard_control_p99", "conditional_positive_p99", "none"] = "conditional_positive_p99"
    srm_drop_treatment_pct: float = Field(default=0.0, ge=0.0, le=50.0)


class RootCauseRequest(BaseModel):
    dataset_id: Literal["thelook", "olist"] = "thelook"
    dimension: str = "category"
    kpi_mode: Literal["cm2_settled", "cm2_proxy", "olist_freight_pct"] = "cm2_settled"
    period_prev: Optional[str] = None
    period_curr: Optional[str] = None
    dc_name: Optional[str] = None
    category: Optional[str] = None
    use_llm: bool = True


@app.get("/")
def root() -> Dict[str, Any]:
    return {
        "service": "MarginLens Decision API",
        "status": "ok",
        "docs": "/docs",
        "health": "/api/health",
        "frontend_dev_url": "http://localhost:3000",
        "endpoints": [
            "/api/overview",
            "/api/funnel-cohorts",
            "/api/olist-logistics",
            "/api/experiments",
            "/api/experiments/simulate",
            "/api/uplift",
            "/api/root-cause/brief",
        ],
    }


@app.get("/favicon.ico", include_in_schema=False)
def favicon() -> Response:
    return Response(status_code=204)


@app.get("/api/health")
def health() -> Dict[str, str]:
    return {"status": "ok", "service": "marginlens-api", "mode": "LIVE_API"}


@app.get("/api/overview")
def api_overview(
    mode: Literal["settled", "proxy", "stress"] = Query(default="settled"),
    dc_name: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    discount_pct: float = Query(default=0.0, ge=0.0, le=25.0),
    shipping_relief_per_item_usd: float = Query(default=0.0, ge=0.0, le=20.0),
) -> Dict[str, Any]:
    return get_overview_payload(
        mode=mode,
        dc_name=dc_name,
        category=category,
        discount_pct=discount_pct,
        shipping_relief_per_item_usd=shipping_relief_per_item_usd,
    )


@app.get("/api/funnel-cohorts")
def api_funnel_cohorts() -> Dict[str, Any]:
    return get_funnel_cohorts_payload()


@app.get("/api/olist-logistics")
def api_olist_logistics() -> Dict[str, Any]:
    return get_olist_logistics_payload()


@app.get("/api/experiments")
def api_experiments() -> List[Dict[str, Any]]:
    return get_experiments_payload()


@app.post("/api/experiments/simulate")
def api_experiments_simulate(req: ExperimentSimulateRequest, request: Request) -> Dict[str, Any]:
    _enforce_post_rate_limit(request)
    try:
        return simulate_experiment(
            scenario=req.scenario,
            mde_relative=req.mde_relative,
            winsorize_policy=req.winsorize_policy,
            srm_drop_treatment_pct=req.srm_drop_treatment_pct,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/uplift")
def api_uplift() -> List[Dict[str, Any]]:
    return get_uplift_payload()


@app.post("/api/root-cause/brief")
def api_root_cause_brief(req: RootCauseRequest, request: Request) -> Dict[str, Any]:
    _enforce_post_rate_limit(request)
    try:
        return compute_root_cause_brief(
            dataset_id=req.dataset_id,
            dimension=req.dimension,
            kpi_mode=req.kpi_mode,
            period_prev=req.period_prev,
            period_curr=req.period_curr,
            dc_name=req.dc_name,
            category=req.category,
            use_llm=req.use_llm,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

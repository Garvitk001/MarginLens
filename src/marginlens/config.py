"""Domain configuration loader and validation contract."""

from pathlib import Path
from typing import Dict, List, Optional
import yaml
from pydantic import BaseModel, Field


PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config" / "domains.yaml"


class GuardrailConfig(BaseModel):
    relative_max_drop_pct: float = 0.03


class DomainConfig(BaseModel):
    dataset_id: str
    schema_name: str = Field(alias="schema")
    display_name: str
    provenance: str
    currency: str
    time_span: Optional[str] = None
    return_definition: Optional[str] = None
    settled_statuses: List[str] = Field(default_factory=list)
    delivered_proxy_statuses: List[str] = Field(default_factory=list)
    in_flight_statuses: List[str] = Field(default_factory=list)
    has_native_cogs: Optional[bool] = None
    has_native_freight: Optional[bool] = None
    funnel_steps: List[str] = Field(default_factory=list)
    supports_express_checkout: bool = False
    session_gap_minutes: int = 30
    bot_max_events_per_session: int = 100
    experiment_arms: Dict[str, float] = Field(default_factory=dict)
    pre_covariate_col: Optional[str] = None
    primary_outcome_col: Optional[str] = None
    treatment_col: Optional[str] = None
    outcome_cols: List[str] = Field(default_factory=list)
    winsorize_policy: Optional[str] = None
    excluded_non_merchandise_codes: List[str] = Field(default_factory=list)
    logistics_modes: List[str] = Field(default_factory=list)
    raw_dir: str
    parquet_dir: str
    guardrails: GuardrailConfig = Field(default_factory=GuardrailConfig)

    def raw_path(self, root: Path = PROJECT_ROOT) -> Path:
        return root / self.raw_dir

    def parquet_path(self, root: Path = PROJECT_ROOT) -> Path:
        return root / self.parquet_dir


class MarginLensConfig(BaseModel):
    duckdb_path: str
    parquet_root: str
    marts_root: str
    domains: Dict[str, DomainConfig]

    def get_domain(self, dataset_id: str) -> DomainConfig:
        """Return validated config for a registered dataset_id or raise ValueError."""
        if dataset_id not in self.domains:
            valid = ", ".join(sorted(self.domains.keys()))
            raise ValueError(f"Unknown dataset_id '{dataset_id}'. Registered domains: {valid}")
        return self.domains[dataset_id]

    def duckdb_file(self, root: Path = PROJECT_ROOT) -> Path:
        return root / self.duckdb_path


def load_config(config_path: Path = DEFAULT_CONFIG_PATH) -> MarginLensConfig:
    """Load and validate domain isolation configuration from YAML."""
    with open(config_path, "r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)
    return MarginLensConfig.model_validate(raw)

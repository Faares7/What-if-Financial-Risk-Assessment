"""Data shapes for the calculator: the company, its contract terms, and a shock."""
import json
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

from app import config


# ---------- Company (data/company.json) ----------

class Market(BaseModel):
    usd_egp: float
    egp_policy_rate_pct: float
    usd_base_rate_pct: float
    inflation_pct: float = 13.0


class Income(BaseModel):
    revenue: float
    usd_materials_usd_m: float
    local_materials: float
    factory_overheads: float
    wages: float
    other_opex: float
    depreciation: float
    capex: float
    tax_rate_pct: float


class Balance(BaseModel):
    cash: float
    dso_days: float


class UsdLoan(BaseModel):
    principal_usd_m: float
    margin_pct: float
    annual_repayment_usd_m: float


class EgpRevolver(BaseModel):
    limit: float
    drawn: float
    margin_pct: float
    annual_repayment: float


class Debt(BaseModel):
    usd_term_loan: UsdLoan
    egp_revolver: EgpRevolver


# ---------- Detail files (workforce, customers, suppliers, products, monthly plan, history) ----------

class Department(BaseModel):
    id: str
    name: str
    headcount: int
    cost_egp_m: float
    avg_tenure_years: float
    overtime_pct: float = 0
    turnover_pct: float = 0
    spare_capacity_pct: float = 0
    note: str = ""


class Workforce(BaseModel):
    departments: list[Department]
    policies: dict


class Customer(BaseModel):
    name: str
    share_pct: float
    pay_days: float
    contract_end: str = ""
    risk: str = ""
    overdue_pct: float = 0
    note: str = ""
    is_group: bool = False


class Backup(BaseModel):
    name: str
    price_premium_pct: float
    ramp_up_weeks: float


class Supplier(BaseModel):
    name: str
    group: Literal["imported", "local"]
    material: str
    share_pct: float
    has_fx_clause: bool = False
    single_source: bool = False
    backup: Backup
    note: str = ""
    is_group: bool = False


class SupplierBook(BaseModel):
    stock_cover_weeks: dict[str, float]
    suppliers: list[Supplier]


class Product(BaseModel):
    name: str
    share_pct: float
    gross_margin_pct: float
    imported_content_pct: float
    capacity_used_pct: float
    note: str = ""


class MonthlyPlan(BaseModel):
    year: int
    months: list[str]
    sales_seasonality: list[float]
    seasonality_note: str = ""
    collection_lag_months: int
    supplier_payment_lag_months: int
    usd_interest_months: list[int]
    usd_repayment_months: list[int]
    tax_payment_months: list[int]
    capex_share_by_month: list[float]
    one_off_month: int = 2
    sources: dict[str, str] = {}


class Company(BaseModel):
    name: str
    market: Market
    income: Income
    balance: Balance
    debt: Debt
    # Detail files, loaded by load_company(); optional so the calculator still works without them.
    workforce: Optional[Workforce] = None
    customers: list[Customer] = []
    suppliers: Optional[SupplierBook] = None
    products: list[Product] = []
    plan: Optional[MonthlyPlan] = None
    history: dict = {}


# ---------- Contract terms (data/contract_terms.json) ----------

class Source(BaseModel):
    doc: str
    clause: str
    quote: str


class FxSharing(BaseModel):
    threshold_pct: float
    supplier_share: float
    source: Source


class StepUp(BaseModel):
    leverage_above: float
    add_rate_pct: float
    source: Source


class PriceCap(BaseModel):
    max_increase_pct: float
    notice_days: int
    source: Source


class BoardApproval(BaseModel):
    above_pct: float
    source: Source


class Covenant(BaseModel):
    id: str
    name: str
    metric: str
    op: Literal[">=", "<="]
    threshold: float
    source: Source


class MinVolume(BaseModel):
    min_pct_of_forecast: float
    fee_pct: float
    supplier: str
    source: Source


class ContractTerms(BaseModel):
    supplier_fx_sharing: Optional[FxSharing] = None
    egp_margin_step_up: Optional[StepUp] = None
    customer_price_cap: Optional[PriceCap] = None
    board_price_approval: Optional[BoardApproval] = None
    supplier_min_volume: Optional[MinVolume] = None
    covenants: list[Covenant] = []


# ---------- Shock: the knobs a scenario can turn ----------

class Shock(BaseModel):
    """Every field is optional. None means 'unchanged from baseline'."""
    usd_egp_rate: Optional[float] = Field(None, gt=0, description="New USD/EGP rate, e.g. 70")
    egp_rate_change_bps: Optional[float] = Field(None, description="Change in Egypt's central bank rate, in basis points (100 = 1%)")
    usd_rate_change_bps: Optional[float] = Field(None, description="Change in the USD base rate (SOFR), in basis points")
    volume_change_pct: Optional[float] = Field(None, gt=-100, description="Change in units sold, e.g. -20")
    price_change_pct: Optional[float] = Field(None, gt=-100, description="Change in our selling prices, e.g. 10")
    input_cost_change_pct: Optional[float] = Field(None, gt=-100, description="Change in raw material prices (in their own currency)")
    wage_change_pct: Optional[float] = Field(None, gt=-100, description="Change in salaries")
    dso_change_days: Optional[float] = Field(None, description="Customers pay this many days later (+) or earlier (-)")
    lost_customers: list[str] = Field(default_factory=list, description="Customer names from the customer book")
    failed_suppliers: list[str] = Field(default_factory=list, description="Supplier names from the supplier book")
    staff_changes: list["StaffChange"] = Field(default_factory=list, description="Headcount change by department")
    chain_effects: bool = Field(False, description="Apply knock-on effects (dollar -> inflation -> union raise)")
    changes: list["ItemChange"] = Field(default_factory=list, description="Any other number in the books (see engine/items.py)")


class ItemChange(BaseModel):
    item: str
    mode: Literal["pct", "add", "set"]
    value: float


class StaffChange(BaseModel):
    department: str          # a department id, or "all"
    pct: float = Field(gt=-100, le=100)


Shock.model_rebuild()


# ---------- Loaders ----------

DETAIL_FILES = {"workforce": "workforce.json", "customers": "customers.json", "suppliers": "suppliers.json",
                "products": "products.json", "plan": "monthly_plan.json", "history": "history.json"}


def _read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_company(path: Path = config.DATA_DIR / "company.json", details: bool = True) -> Company:
    data = _read(path)
    if details:
        for key, name in DETAIL_FILES.items():
            f = path.parent / name
            if f.exists():
                raw = _read(f)
                data[key] = raw.get(key, raw) if key in ("customers", "products") else raw
    company = Company.model_validate(data)
    if details:
        from app.engine.checks import check_data
        problems = check_data(company)
        if problems:
            raise ValueError("Company data files do not agree: " + "; ".join(problems))
    return company


def load_terms(path: Path = config.DATA_DIR / "contract_terms.json") -> ContractTerms:
    return ContractTerms.model_validate(json.loads(path.read_text(encoding="utf-8")))

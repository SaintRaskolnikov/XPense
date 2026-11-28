from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re


ZERO = Decimal("0.00")
CENTS = Decimal("0.01")
HUNDRED = Decimal("100.00")

def invoice_issued_by_company(issuer_nif, company_nipc):
    def normalize(value):
        value = re.sub(r"\s+", "", str(value or "")).upper()
        if value.startswith("PT"):
            value = value[2:]
        return value if re.fullmatch(r"[0-9]{9}", value) else ""

    issuer = normalize(issuer_nif)
    return bool(issuer and issuer == normalize(company_nipc))


@dataclass(frozen=True)
class PortugueseFiscalQrData:
    raw_payload: str
    fields: dict
    issuer_nif: str
    buyer_nif: str
    document_type: str
    document_status: str
    issue_date: object
    invoice_number: str
    atcud: str
    amount_without_vat: Decimal
    vat_amount: Decimal
    total_amount: Decimal
    withholding_amount: Decimal
    vat_rate: Decimal
    payment_method_code: str
    payment_iban: str
    payment_amount: Decimal


def as_money(value):
    return Decimal(value).quantize(CENTS, rounding=ROUND_HALF_UP)


def parse_decimal(value):
    if value in (None, ""):
        return None
    normalized = str(value).strip().replace(",", ".")
    try:
        return Decimal(normalized)
    except (InvalidOperation, ValueError):
        return None


def parse_qr_date(value):
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y%m%d").date()
    except ValueError:
        return None


def parse_qr_fields(raw_payload):
    fields = {}
    for chunk in str(raw_payload or "").strip().split("*"):
        separator = chunk.find(":")
        if separator <= 0:
            continue
        code = chunk[:separator].strip()
        value = chunk[separator + 1:].strip()
        if code and value:
            fields[code] = value
    return fields


def sum_money_fields(fields, keys):
    total = ZERO
    found = False
    for key in keys:
        value = parse_decimal(fields.get(key))
        if value is not None:
            found = True
            total += value
    return as_money(total) if found else None


def infer_vat_rate(amount_without_vat, vat_amount):
    if not amount_without_vat or amount_without_vat <= ZERO or not vat_amount:
        return ZERO
    return (vat_amount * HUNDRED / amount_without_vat).quantize(CENTS, rounding=ROUND_HALF_UP)


def infer_vat_treatment(vat_rate, service_kind="other"):
    if service_kind == "medical_act":
        return "exempt_medical"
    if not vat_rate or vat_rate <= ZERO:
        return "exempt"
    if vat_rate >= Decimal("20.00"):
        return "standard"
    return "reduced"


def parse_portuguese_fiscal_qr(raw_payload):
    fields = parse_qr_fields(raw_payload)
    if not fields:
        raise ValueError("empty_qr_payload")
    if any(chunk.partition(":")[0].strip() == "P" and not chunk.partition(":")[2].strip()
           for chunk in str(raw_payload or "").split("*")):
        raise ValueError("invalid_qr_withholding")

    total_amount = parse_decimal(fields.get("O") or fields.get("T"))
    vat_amount = sum_money_fields(fields, ["I4", "I6", "I8"]) or parse_decimal(fields.get("N")) or ZERO
    amount_without_vat = sum_money_fields(fields, ["I2", "I3", "I5", "I7"])

    if total_amount is None and amount_without_vat is None:
        raise ValueError("missing_qr_amount")

    if total_amount is None:
        total_amount = amount_without_vat + vat_amount
    if amount_without_vat is None:
        amount_without_vat = total_amount - vat_amount

    withholding_amount = parse_decimal(fields.get("P")) if "P" in fields else ZERO
    if (withholding_amount is None or not withholding_amount.is_finite()
            or withholding_amount < ZERO or not total_amount.is_finite()
            or withholding_amount > total_amount):
        raise ValueError("invalid_qr_withholding")
    try:
        if withholding_amount != withholding_amount.quantize(CENTS):
            raise ValueError("invalid_qr_withholding")
    except InvalidOperation as error:
        raise ValueError("invalid_qr_withholding") from error

    payment_method_code = ""
    payment_iban = ""
    payment_amount = ZERO
    payment_data = fields.get("S") or ""
    if payment_data:
        payment_parts = [part.strip() for part in payment_data.split(";")]
        payment_method_code = payment_parts[0] if len(payment_parts) >= 1 else ""
        payment_iban = payment_parts[1] if len(payment_parts) >= 2 else ""
        payment_amount = parse_decimal(payment_parts[2]) if len(payment_parts) >= 3 else ZERO
        payment_amount = payment_amount or ZERO

    amount_without_vat = as_money(amount_without_vat)
    vat_amount = as_money(vat_amount)
    total_amount = as_money(total_amount)

    return PortugueseFiscalQrData(
        raw_payload=str(raw_payload or "").strip(),
        fields=fields,
        issuer_nif=fields.get("A", "").strip(),
        buyer_nif=fields.get("B", "").strip(),
        document_type=fields.get("D", "").strip(),
        document_status=fields.get("E", "").strip(),
        issue_date=parse_qr_date(fields.get("F")),
        invoice_number=fields.get("G", "").strip(),
        atcud=fields.get("H", "").strip(),
        amount_without_vat=amount_without_vat,
        vat_amount=vat_amount,
        total_amount=total_amount,
        withholding_amount=as_money(withholding_amount),
        vat_rate=infer_vat_rate(amount_without_vat, vat_amount),
        payment_method_code=payment_method_code,
        payment_iban=payment_iban,
        payment_amount=as_money(payment_amount),
    )

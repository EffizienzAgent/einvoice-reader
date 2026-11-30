from decimal import Decimal as D

import pytest
from conftest import fixture, pdf_with

from einvoice_reader.errors import ReadError
from einvoice_reader.service import LEGACY_WARNING, read_invoice


class NoRunner:
    def run(self, *args, **kwargs):
        raise AssertionError("ZUGFeRD 1.0 must not be validated")


def read(data: bytes, **kwargs):
    options = {"validate": True, "include_xml": True, "runner": NoRunner(), **kwargs}
    return read_invoice(data, **options)


def test_basic_from_mustang():
    result = read(fixture("mustang/zugferd1_basic.xml"))
    fmt = result.format
    assert (fmt.syntax, fmt.standard, fmt.profile, fmt.version) == (
        "CII",
        "ZUGFeRD",
        "BASIC",
        "1.0",
    )
    invoice = result.invoice
    assert invoice.number == "RE-20170509/505"
    assert invoice.issue_date == "2017-05-09"
    assert invoice.due_date == "2017-05-30"
    assert invoice.delivery_date == "2017-05-07"
    assert invoice.currency == "EUR"
    assert invoice.seller.name == "Bei Spiel GmbH"
    assert invoice.seller.vat_id == "DE136695976"
    assert invoice.seller.tax_number == "22/815/0815/4"
    assert invoice.buyer.name == "Theodor Est"
    assert [a.iban for a in invoice.payment.accounts] == ["DE88200800000970375700"]
    totals = invoice.totals
    assert (totals.net_total, totals.vat_total, totals.gross_total, totals.amount_due) == (
        496,
        D("75.04"),
        D("571.04"),
        D("571.04"),
    )
    assert [(v.rate, v.taxable_amount, v.tax_amount) for v in invoice.vat_breakdown] == [
        (7, 160, D("11.2")),
        (19, 336, D("63.84")),
    ]
    assert [(line.id, line.quantity, line.net_amount) for line in invoice.lines] == [
        ("1", 1, 160),
        ("2", 400, 316),
        ("3", 200, 20),
    ]


def test_extended_credit_note():
    result = read(fixture("own/zugferd1_extended.xml"))
    assert result.format.profile == "EXTENDED"
    invoice = result.invoice
    assert invoice.type == "credit_note"
    assert invoice.is_credit_note is True
    assert invoice.buyer_reference == "Einkauf Süd"
    assert invoice.order_reference == "PO-4711"
    assert [(p.number, p.issue_date) for p in invoice.preceding_invoices] == [
        ("RE-2016-0815", "2016-03-15")
    ]
    assert [(a.is_charge, a.amount, a.reason, a.vat_rate) for a in invoice.allowances_charges] == [
        (False, 10, "Kulanz", 19)
    ]
    assert [a.iban for a in invoice.payment.accounts] == ["DE02120300000000202051"]
    assert [(line.id, line.name) for line in invoice.lines] == [("1", "Käsereibe")]
    assert "1 ZUGFeRD 1.0 text-only line item(s) without a product are not listed" in (
        result.warnings
    )
    assert "Käsereibe" in result.xml
    assert result.xml.startswith('<?xml version="1.0" encoding="ISO-8859-1"?>')


@pytest.mark.parametrize("validate", [True, False])
def test_never_validated_and_not_an_e_invoice(validate):
    result = read(fixture("mustang/zugferd1_basic.xml"), validate=validate)
    assert result.validation.performed is False
    assert result.validation.valid is None
    assert result.validation.is_e_invoice is False
    assert LEGACY_WARNING in result.warnings


def test_inside_pdf():
    pdf = pdf_with({"ZUGFeRD-invoice.xml": fixture("mustang/zugferd1_basic.xml")})
    result = read(pdf)
    assert result.format.container == "PDF"
    assert result.format.embedded_file_name == "ZUGFeRD-invoice.xml"
    assert (result.format.standard, result.format.version) == ("ZUGFeRD", "1.0")


def test_pdf_prefers_current_invoice_over_zugferd1(xrechnung_cii):
    pdf = pdf_with(
        {
            "ZUGFeRD-invoice.xml": fixture("mustang/zugferd1_basic.xml"),
            "xrechnung.xml": xrechnung_cii,
        }
    )
    result = read_invoice(pdf, validate=False, include_xml=False, runner=None)
    assert result.format.standard == "XRechnung"
    assert any("ZUGFeRD-invoice.xml" in w for w in result.warnings)


def test_without_currency_is_read_failed_with_format():
    with pytest.raises(ReadError) as excinfo:
        read(fixture("own/zugferd1.xml"))
    assert excinfo.value.code == "READ_FAILED"
    assert excinfo.value.format["standard"] == "ZUGFeRD"
    assert excinfo.value.format["version"] == "1.0"

"""ZUGFeRD 1.0 (CrossIndustryDocument) read as UN/CEFACT CII D16B.

ZUGFeRD 1.0 uses an older UN/CEFACT draft of the same data model: the content elements are
the same, only the root, the namespaces and a few container elements are named differently.
Renaming them in place lets the regular CII mapping read the document. The result is meant
for reading only; it is not a valid D16B document and is never validated.
"""

import re

from lxml import etree

RSM_1 = "urn:ferd:CrossIndustryDocument:invoice:1p0"
ROOT = f"{{{RSM_1}}}CrossIndustryDocument"
GUIDELINE_PREFIX = "urn:ferd:crossindustrydocument:invoice:1p0"
PROFILES = {"basic": "BASIC", "comfort": "COMFORT", "extended": "EXTENDED"}

RSM = "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
RAM = "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
UDT = "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100"
QDT = "urn:un:unece:uncefact:data:standard:QualifiedDataType:100"
_NAMESPACES = {
    RSM_1: RSM,
    "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:12": RAM,
    "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:15": UDT,
    "urn:un:unece:uncefact:data:standard:QualifiedDataType:12": QDT,
}
_RENAMES = {
    "CrossIndustryDocument": "CrossIndustryInvoice",
    "SpecifiedExchangedDocumentContext": "ExchangedDocumentContext",
    "HeaderExchangedDocument": "ExchangedDocument",
    "SpecifiedSupplyChainTradeTransaction": "SupplyChainTradeTransaction",
    "ApplicableSupplyChainTradeAgreement": "ApplicableHeaderTradeAgreement",
    "ApplicableSupplyChainTradeDelivery": "ApplicableHeaderTradeDelivery",
    "ApplicableSupplyChainTradeSettlement": "ApplicableHeaderTradeSettlement",
    "SpecifiedSupplyChainTradeAgreement": "SpecifiedLineTradeAgreement",
    "SpecifiedSupplyChainTradeDelivery": "SpecifiedLineTradeDelivery",
    "SpecifiedSupplyChainTradeSettlement": "SpecifiedLineTradeSettlement",
    "ApplicablePercent": "RateApplicablePercent",
}
_ISO_DATE = re.compile(r"\s*(\d{4})-(\d{2})-(\d{2})")


def profile(guideline_id: str | None) -> str | None:
    value = (guideline_id or "").strip().lower()
    if not value.startswith(GUIDELINE_PREFIX):
        return None
    return PROFILES.get(value.rsplit(":", 1)[-1])


def to_cii(root: etree._Element) -> list[str]:
    """Rename a ZUGFeRD 1.0 tree in place to CII D16B names; returns warnings."""
    for element in root.iter():
        if not isinstance(element.tag, str):
            continue
        qname = etree.QName(element)
        parent = element.getparent()
        local = _RENAMES.get(qname.localname, qname.localname)
        if local == "SpecifiedTradeSettlementMonetarySummation":
            header = etree.QName(parent).localname == "ApplicableHeaderTradeSettlement"
            kind = "Header" if header else "Line"
            local = f"SpecifiedTradeSettlement{kind}MonetarySummation"
        elif parent is not None and etree.QName(parent).localname.endswith("ReferencedDocument"):
            if local == "ID":
                local = "IssuerAssignedID"
            elif local == "IssueDateTime":
                _formatted_date(element)
                local = "FormattedIssueDateTime"
        element.tag = etree.QName(_NAMESPACES.get(qname.namespace, qname.namespace), local).text
    warnings = _drop_text_only_lines(root)
    etree.cleanup_namespaces(root, top_nsmap={"rsm": RSM, "ram": RAM, "udt": UDT, "qdt": QDT})
    return warnings


def _formatted_date(element: etree._Element) -> None:
    """1.0 writes referenced document dates as plain ISO text; D16B wants format 102."""
    match = _ISO_DATE.match(element.text or "")
    if len(element) or not match:
        return
    element.text = None
    value = etree.SubElement(element, etree.QName(QDT, "DateTimeString"), format="102")
    value.text = "".join(match.groups())


def _drop_text_only_lines(root: etree._Element) -> list[str]:
    """ZUGFeRD 1.0 EXTENDED allows line items that only carry a note and no product."""
    dropped = 0
    for item in root.xpath(
        "/*/*[local-name()='SupplyChainTradeTransaction']"
        "/*[local-name()='IncludedSupplyChainTradeLineItem']"
        "[not(*[local-name()='SpecifiedTradeProduct'])]"
    ):
        item.getparent().remove(item)
        dropped += 1
    if not dropped:
        return []
    return [f"{dropped} ZUGFeRD 1.0 text-only line item(s) without a product are not listed"]

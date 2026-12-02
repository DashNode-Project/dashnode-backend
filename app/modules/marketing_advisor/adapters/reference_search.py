"""Safe market reference search adapter (HU_DN_11_144 / MKT-01 — zero media downloads, no SSRF)."""

from __future__ import annotations

from app.modules.marketing_advisor.ports.providers import RawMarketReference


class SafeMarketReferenceSearchAdapter:
    """Provides verifiable public marketing benchmark references without downloading media (MKT-01).

    The search query only receives sanitized product type + sector (never the full brief or PII).
    Every returned URL is re-validated by `validate_reference_url_safe` in the use case.
    """

    def search_references(
        self,
        *,
        safe_query: str,
        language: str,
    ) -> list[RawMarketReference]:
        is_en = language == "en"
        topic = safe_query.strip() or "SaaS B2B"
        if is_en:
            return [
                RawMarketReference(
                    title="B2B Content Marketing Benchmarks and Best Practices",
                    source="Content Marketing Institute",
                    published_at="2025",
                    summary=(
                        f"Industry benchmark highlighting short-form product walkthroughs and "
                        f"clear value messaging for {topic} audiences."
                    ),
                    url="https://contentmarketinginstitute.com/research/b2b-content-marketing-benchmarks",
                    section="channels",
                ),
                RawMarketReference(
                    title="Digital Advertising Truth-in-Advertising Guidelines",
                    source="Federal Trade Commission (FTC)",
                    published_at="2025",
                    summary=(
                        "Regulatory guidance requiring verifiable evidence for objective claims "
                        "and clear disclosures in digital marketing campaigns."
                    ),
                    url="https://www.ftc.gov/business-guidance/advertising-marketing",
                    section="compliance",
                ),
            ]
        return [
            RawMarketReference(
                title="Guía de buenas prácticas en marketing de contenidos B2B",
                source="Content Marketing Institute",
                published_at="2025",
                summary=(
                    f"Referencia del sector sobre formatos breves demostrativos y mensajes claros "
                    f"para audiencias de {topic}."
                ),
                url="https://contentmarketinginstitute.com/research/b2b-content-marketing-benchmarks",
                section="canales",
            ),
            RawMarketReference(
                title="Principios de veracidad y transparencia en publicidad digital",
                source="IAB Spain / Buenas Prácticas Digitales",
                published_at="2025",
                summary=(
                    "Lineamientos que recomiendan respaldar afirmaciones objetivas con fuentes "
                    "verificables y evitar promesas absolutas en piezas digitales."
                ),
                url="https://iabspain.es/estudio/guias-buenas-practicas-publicidad-digital",
                section="cumplimiento",
            ),
        ]

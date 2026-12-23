from collections.abc import Collection
from dataclasses import dataclass

PROVIDER_SEPARATOR = "/"
VARIANT_SEPARATOR = "#"


class ModelRefError(ValueError):
    pass


@dataclass(frozen=True)
class ModelRef:
    """The unified model identifier: ``<provider>/<model>[#<variant>]``.

    ``provider`` is a Hermes Provider id. A bare ``<model>`` is still accepted and means
    "use the Agent's own provider", so the runtime side must never read it as an
    OpenCode Provider id.
    """

    provider: str | None
    model: str
    variant: str | None = None

    @property
    def text(self) -> str:
        model = self.model if self.variant is None else f"{self.model}{VARIANT_SEPARATOR}{self.variant}"
        return model if self.provider is None else f"{self.provider}{PROVIDER_SEPARATOR}{model}"


def parse_model_ref(
    value: object,
    *,
    field: str = "model",
    known_providers: Collection[str] | None = None,
) -> ModelRef:
    """Split a model reference.

    Without ``known_providers`` the separator is read positionally, which caps a reference at
    one separator. Vendors such as OpenRouter name their models ``<namespace>/<id>``, so the
    caller passes the registry and the first segment only counts as a provider when it is one.
    """
    raw = ("" if value is None else str(value)).strip()
    if not raw:
        raise ModelRefError(f"{field} is empty")
    if PROVIDER_SEPARATOR not in raw:
        provider, model = None, raw
    elif known_providers is None:
        if raw.count(PROVIDER_SEPARATOR) > 1:
            raise ModelRefError(f"{field} '{raw}' has more than one '{PROVIDER_SEPARATOR}' separator")
        provider_part, _, model = raw.partition(PROVIDER_SEPARATOR)
        provider = provider_part.strip()
        if not provider:
            raise ModelRefError(
                f"{field} '{raw}' has an empty provider segment before '{PROVIDER_SEPARATOR}'"
            )
    else:
        if any(not part.strip() for part in raw.split(PROVIDER_SEPARATOR)):
            raise ModelRefError(f"{field} '{raw}' has an empty segment around '{PROVIDER_SEPARATOR}'")
        provider_part, _, model = raw.partition(PROVIDER_SEPARATOR)
        candidate = provider_part.strip()
        if candidate in known_providers:
            provider = candidate
        else:
            provider, model = None, raw
    if PROVIDER_SEPARATOR in raw and not model.strip():
        raise ModelRefError(f"{field} '{raw}' has an empty model segment")
    variant: str | None = None
    model_base, variant_separator, variant_part = model.partition(VARIANT_SEPARATOR)
    if variant_separator:
        if not variant_part.strip():
            raise ModelRefError(f"{field} '{raw}' has an empty variant segment after '{VARIANT_SEPARATOR}'")
        variant = variant_part.strip()
    model = model_base.strip()
    if not model:
        raise ModelRefError(f"{field} '{raw}' has an empty model segment")
    return ModelRef(provider=provider, model=model, variant=variant)


def compose_model_ref(provider_id: str | None, model_text: str, *, known_providers: Collection[str] | None = None) -> str:
    ref = parse_model_ref(model_text, known_providers=known_providers)
    if ref.provider is not None and provider_id is not None and ref.provider != provider_id:
        raise ModelRefError(
            f"model segment '{ref.provider}' contradicts the selected provider '{provider_id}'"
        )
    return ModelRef(ref.provider or provider_id, ref.model, ref.variant).text


def model_segments(value: object, *, known_providers: Collection[str] | None = None) -> tuple[str | None, str]:
    """Return ``(provider, model_with_variant)``; the provider segment may be absent."""
    ref = parse_model_ref(value, known_providers=known_providers)
    bare = ref.model if ref.variant is None else f"{ref.model}{VARIANT_SEPARATOR}{ref.variant}"
    return ref.provider, bare

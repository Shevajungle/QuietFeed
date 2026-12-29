import re
from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import uuid4

from core import rules
from core.engines import Analyzer
from core.extensions import Extensions
from core.preferences import DeveloperOptions, Preferences
from core.protection import inspect_item, unsafe_response
from core.storage import Storage
from schemas import Analysis, CalmCard, Digest, EngineRequest, RawItem, Receipt, UserProfile


def guard(request: EngineRequest, analysis: Analysis) -> str | None:
    """Обязательные ограничения действуют и для подключаемого движка."""
    item = request.item
    original = f"{item.title} {item.text}"
    if unsafe_response(analysis):
        return "unsafe_output"
    labels = rules.signals(original) + analysis.manipulations
    analysis.manipulations = list(dict.fromkeys(labels))
    if labels and analysis.impact_score < request.profile.anxiety_threshold:
        return "below_threshold"
    if item.kind == "document":
        # Для документов разрешаем только полное предложение исходника.
        sentences = {
            s for part in (item.title, item.text) for s in re.split(r"(?<=[.!?])\s+", part)
        }
        if analysis.fact not in sentences:
            return "document_not_grounded"
        analysis.outside_control, analysis.actions = rules.agency(item, analysis.fact)
    if not all(
        rules.neutral(text) for text in (analysis.fact, analysis.outside_control, *analysis.actions)
    ):
        return "unsafe_output"
    if set(re.findall(r"\d+", analysis.fact)) - set(re.findall(r"\d+", original)):
        return "unsupported_number"
    return None


class Pipeline:
    def __init__(
        self,
        store: Storage,
        profile: UserProfile,
        analyzer: Analyzer,
        clock: Callable[[], datetime],
    ):
        self.store = store
        self.initial_profile = profile
        self.analyzer = analyzer
        self.clock = clock
        self.extensions = Extensions(analyzer.settings.extensions_file, analyzer.client)

    @property
    def profile(self) -> UserProfile:
        return self.preferences().effective()

    def preferences(self) -> Preferences:
        raw = self.store.option("preferences")
        return (
            Preferences.model_validate(raw)
            if raw
            else Preferences(
                profile=self.initial_profile, protection=self.analyzer.settings.protection
            )
        )

    def developer(self) -> DeveloperOptions:
        return DeveloperOptions.model_validate(self.store.option("developer") or {})

    def analyze(
        self, request: EngineRequest, prefs: Preferences, dev: DeveloperOptions
    ) -> tuple[Analysis | None, str | None]:
        if inspect_item(request.item):
            return None, "unsafe_instructions"
        text = rules.normalize(f"{request.item.title} {request.item.text}")
        if any(rules.matches(word, text) for word in dev.blocked) or any(
            rule.effect == "drop" and rule.matches(request.item) for rule in dev.rules
        ):
            return None, "custom_filter"
        active = prefs.protection != "local"
        if active:
            before = self.extensions.filter(request.item)
            if not before.allow:
                return None, "extension_filter"
        result = self.analyzer.analyze(request, prefs.protection, dev.prompt)
        if result is None:
            return None, "no_fact"
        if active:
            after = self.extensions.filter(request.item, result)
            if not after.allow:
                return None, "extension_filter"
            result.is_breaking |= before.quarantine or after.quarantine
            result.manipulations = list(
                dict.fromkeys(result.manipulations + before.manipulations + after.manipulations)
            )
        if reason := guard(request, result):
            return None, reason
        effects = {r.effect for r in dev.rules if r.matches(request.item, result)}
        if "drop" in effects:
            return None, "custom_filter"
        result.is_breaking |= "quarantine" in effects
        return result, None

    def evaluate_case(self, request: EngineRequest) -> Analysis | None:
        if rules.prefilter(request.item):
            return None
        return self.analyze(request, self.preferences(), self.developer())[0]

    @staticmethod
    def evaluate_baseline(request: EngineRequest) -> Analysis | None:
        if rules.prefilter(request.item) or inspect_item(request.item):
            return None
        result = rules.extract(request.item, request.profile)
        return result if result and not guard(request, result) else None

    def evaluate_engine(self, request: EngineRequest) -> Analysis | None:
        return self.analyzer.analyze(
            request, self.preferences().protection, self.developer().prompt
        )

    def ingest(self, item: RawItem, *, feed: str | None = None) -> Receipt:
        # 1. Не отправляем мусор и уже известные материалы сетевому движку.
        if reason := rules.prefilter(item):
            return Receipt(status="rejected", reason=reason)
        now = self.clock()
        if item.published_at and item.published_at > now + timedelta(minutes=5):
            return Receipt(status="rejected", reason="future_date")
        keys = rules.fingerprints(item)
        if existing := self.store.duplicate(keys, now):
            return Receipt(status="duplicate", item_id=existing)

        # 2. Сетевой вызов выполняется вне транзакции SQLite.
        prefs, dev = self.preferences(), self.developer()
        if prefs.pause(now) == "quiet":
            return Receipt(status="rejected", reason="quiet")
        result, reason = self.analyze(
            EngineRequest(item=item, profile=prefs.effective()), prefs, dev
        )
        if result is None:
            return Receipt(status="rejected", reason=reason)

        # 3. Движок не может назначить источник, статус документа или снять карантин.
        hot = item.is_breaking or result.is_breaking or "urgency" in result.manipulations
        card = CalmCard(
            item_id=uuid4().hex,
            source_url=item.source_url,
            kind=item.kind,
            document_status=item.document_status,
            published_at=item.published_at,
            **result.model_dump(exclude={"is_breaking"}),
        )
        weight = 2 if any(rules.matches(t, rules.normalize(card.fact)) for t in dev.boost) else 0
        if any(r.effect == "boost" and r.matches(item, result) for r in dev.rules):
            weight = 2
        if prefs.protection != "local":
            weight += self.extensions.rank(item, result)
        return self.store.enqueue(
            card, keys, hot, self.clock(), feed=feed, weight=weight, weekly=prefs.mode == "weekly"
        )

    def digest(self) -> Digest:
        return self.store.issue(self.preferences(), self.clock())

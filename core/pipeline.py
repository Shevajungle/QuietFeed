import re
from collections.abc import Callable
from datetime import datetime, timedelta

from core import balance, lab, rules
from core.decisions import Explanation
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
        self,
        request: EngineRequest,
        prefs: Preferences,
        dev: DeveloperOptions,
        trace: Explanation | None = None,
    ) -> tuple[Analysis | None, str | None]:
        if inspect_item(request.item):
            return None, "unsafe_instructions"
        text = rules.normalize(f"{request.item.title} {request.item.text}")
        for index, word in enumerate(dev.blocked, 1):
            if rules.matches(word, text):
                if trace:
                    trace.add("blocked", f"Совпало выражение №{index} из списка исключений.", index)
                return None, "custom_filter"

        def matched(rule, index):
            if trace:
                field = {
                    "title": "заголовок",
                    "text": "текст",
                    "host": "домен",
                    "kind": "тип материала",
                    "status": "статус документа",
                    "score": "влияние",
                    "flag": "признаки давления",
                }[rule.field]
                op = {
                    "contains": "содержит",
                    "equals": "совпадает",
                    "at_least": "не ниже",
                    "below": "ниже",
                }[rule.op]
                effect = {
                    "drop": "исключить",
                    "quarantine": "отправить на проверку",
                    "boost": "поднять приоритет",
                }[rule.effect]
                trace.add(
                    "rule_" + rule.effect,
                    f"Правило №{index} ({field}, {op}) — {effect}.",
                    index,
                )

        for index, rule in enumerate(dev.rules, 1):
            if rule.effect == "drop" and rule.matches(request.item):
                matched(rule, index)
                return None, "custom_filter"
        assessment = lab.assess(request.item, prefs.lab)
        if assessment:
            if trace:
                trace.lab = assessment
                trace.add("lab_" + assessment.route, assessment.explain())
            if assessment.filtered:
                return None, "lab_engagement"
        active = prefs.protection != "local"
        if active:
            before = self.extensions.filter(request.item)
            if not before.allow:
                if trace:
                    trace.add("before_analyze", "Решение принято расширением до анализа.")
                return None, "extension_filter"
        result = self.analyzer.analyze(request, prefs.protection, dev.prompt)
        if result is None:
            return None, "no_fact"
        if trace:
            trace.impact_score = result.impact_score
            if result.is_breaking and not request.item.is_breaking:
                trace.add("breaking_engine")
        if active:
            after = self.extensions.filter(request.item, result)
            if not after.allow:
                if trace:
                    trace.add("after_analyze", "Решение принято расширением после анализа.")
                return None, "extension_filter"
            if trace and (before.quarantine or after.quarantine):
                trace.add("hook_quarantine", "Расширение запросило ручную проверку.")

            result.is_breaking |= before.quarantine or after.quarantine
            result.manipulations = list(
                dict.fromkeys(result.manipulations + before.manipulations + after.manipulations)
            )
        if reason := guard(request, result):
            if trace and reason == "below_threshold":
                trace.add(
                    "threshold",
                    f"Влияние {result.impact_score}/10, порог {request.profile.anxiety_threshold}/10.",
                )
            return None, reason
        effects = set()
        for index, rule in enumerate(dev.rules, 1):
            if rule.matches(request.item, result):
                matched(rule, index)
                effects.add(rule.effect)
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

    def ingest(
        self, item: RawItem, *, feed: str | None = None, decision_id: str | None = None
    ) -> Receipt:
        now = self.clock()
        trace = Explanation.begin(item.source_url, now, decision_id)

        def reject(reason: str, existing: str | None = None):
            trace.outcome = "duplicate" if existing else "rejected"
            trace.add(reason)
            self.store.attempt(trace, item.source_url, self.clock())
            if existing:
                return Receipt(status="duplicate", item_id=existing)
            return Receipt(status="rejected", reason=reason)

        # 1. Не отправляем мусор и уже известные материалы сетевому движку.
        if reason := rules.prefilter(item):
            return reject(reason)
        if item.published_at and item.published_at > now + timedelta(minutes=5):
            return reject("future_date")
        keys = rules.fingerprints(item)
        if existing := self.store.duplicate(keys, now):
            return reject("duplicate", existing)

        # 2. Сетевой вызов выполняется вне транзакции SQLite.
        prefs, dev = self.preferences(), self.developer()
        if prefs.pause(now) == "quiet":
            return reject("quiet")
        result, reason = self.analyze(
            EngineRequest(item=item, profile=prefs.effective()), prefs, dev, trace
        )
        if result is None:
            return reject(reason or "no_fact")

        # 3. Движок не может назначить источник, статус документа или снять карантин.
        hot = item.is_breaking or result.is_breaking or "urgency" in result.manipulations
        trace.add("passed")
        if item.is_breaking:
            trace.add("breaking_source")
        if "urgency" in result.manipulations:
            trace.add("urgency")
        if hot:
            trace.outcome = "quarantined"
        card = CalmCard(
            item_id=trace.decision_id,
            source_url=item.source_url,
            kind=item.kind,
            document_status=item.document_status,
            published_at=item.published_at,
            **result.model_dump(exclude={"is_breaking"}),
        )
        weight = 0
        for index, word in enumerate(dev.boost, 1):
            if rules.matches(word, rules.normalize(card.fact)):
                trace.add("boost", f"Совпало выражение №{index} из списка приоритетов.", index)
                weight = 2
                break
        if any(r.effect == "boost" and r.matches(item, result) for r in dev.rules):
            weight = 2
        if weight:
            trace.add("weight", "Личные правила добавили 2 балла.")
        if prefs.protection != "local":
            extra = self.extensions.rank(item, result)
            if extra:
                trace.add("rank", f"Поправка расширений {extra:+}.")
            weight += extra
        return self.store.enqueue(
            card,
            keys,
            hot,
            self.clock(),
            trace=trace,
            hint=balance.hint(item, card),
            feed=feed,
            weight=weight,
            weekly=prefs.mode == "weekly",
        )

    def digest(self) -> Digest:
        return self.store.issue(self.preferences(), self.clock())

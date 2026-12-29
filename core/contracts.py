"""Экспорт публичного контракта расширений. python -m core.contracts"""

import json
from pathlib import Path

from core.alerts import AlertProposal, Verification
from core.decisions import DecisionWindow, Explanation, Lookup
from core.engines import Choice
from core.extensions import Decision, HookRequest, Manifest, Rank, SourceBatch
from core.lab import LabResult, LabSettings
from core.language import Program
from core.library import (
    ApplyProgram,
    Library,
    NamedProgram,
    Preview,
    ProgramSaved,
    ProgramText,
    Template,
)
from core.preferences import DeveloperOptions, Preferences, Source


def extension_protocol():
    models = (
        Manifest,
        HookRequest,
        Source,
        SourceBatch,
        Decision,
        Rank,
        Preferences,
        DeveloperOptions,
        Program,
        LabSettings,
        LabResult,
        ProgramText,
        NamedProgram,
        ApplyProgram,
        Preview,
        ProgramSaved,
        Template,
        Library,
        AlertProposal,
        Verification,
        Choice,
        Explanation,
        DecisionWindow,
        Lookup,
    )
    return {model.__name__: model.model_json_schema() for model in models}


if __name__ == "__main__":
    Path("extensions.schema.json").write_text(
        json.dumps(extension_protocol(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

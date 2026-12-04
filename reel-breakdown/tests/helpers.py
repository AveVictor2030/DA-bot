from pathlib import Path

from reelscan.models import Transcript
from reelscan.pipeline.analyze import AnalysisOutput, normalize
from reelscan.pipeline.features import measure, propose_risk_zones
from reelscan.pipeline.run import _make_report
from tests.test_analyze import POST, output_dict


def fake_analysis_payload(rubric: dict) -> dict:
    return output_dict(rubric)


def build_report(rubric: dict, extracted):
    measured = measure(
        POST, extracted.info.duration_s, extracted.analyzed_s, extracted.cuts_s, Transcript(), 2.5
    )
    proposals = propose_risk_zones(measured, rubric)
    data = output_dict(rubric)
    report = _make_report(
        POST.model_copy(update={"source_url": str(Path("fixture.mp4"))}),
        extracted,
        measured,
        normalize(
            AnalysisOutput.model_validate(data), extracted.frames, measured, proposals, rubric
        ),
        rubric,
        Transcript(),
    )
    return report

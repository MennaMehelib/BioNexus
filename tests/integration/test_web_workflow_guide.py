import shutil
import subprocess
from pathlib import Path

import pytest

from bionexus.web_ui import HTML_APP
from bionexus.web_workflow import STAGES


def test_each_guide_stage_has_an_accessible_panel_and_source_trace():
    source = Path(__file__).resolve().parents[2] / "src" / "bionexus"
    tests = Path(__file__).resolve().parents[1]
    known_tests = "\n".join(path.read_text(encoding="utf-8") for path in tests.rglob("test_*.py"))
    assert len({stage[0] for stage in STAGES}) == len(STAGES) == 9
    assert HTML_APP.count("<summary>Technical implementation</summary>") == 9
    for stage, *_, references in STAGES:
        assert f'data-learn-stage="{stage}"' in HTML_APP
        assert f'aria-controls="guide-{stage}"' in HTML_APP
        assert f'id="guide-{stage}"' in HTML_APP
        for reference in references.split(" · "):
            file, separator, functions = reference.partition(": ")
            if separator:
                code = (source / file).read_text(encoding="utf-8")
                for function in functions.split(", "):
                    assert f"def {function.split('.')[-1]}(" in code
            elif reference.startswith("test_"):
                for name in reference.split(", "):
                    assert f"def {name}(" in known_tests


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is required to execute the browser's status function")
def test_workflow_status_respects_actual_branches():
    start = HTML_APP.index("function scientificWorkflowState")
    end = HTML_APP.index("function renderScientificWorkflow", start)
    checks = """
const assert = require('node:assert/strict');
const state = (app = {}, target = 'SP-T') => scientificWorkflowState(app, target);
const run = (mode = 'assess', plan = true) => ({
 lastRun: {summary:{mode, space:'SP-T', planned_groups:plan?[{}]:[], studies_excluded:['X']},
  compatibility:[{state:'compatible_with_warnings'}], questions:[{question:'Review tissue evidence.'}]},
 lastResults:{outcome:{matrix:mode==='assess'?'Matrix not built':'Matrix built',
  validation:mode==='assess'?'NOT APPLICABLE':'PASS', verification:'VERIFIED'}},
});
assert.equal(state().inputs[0], 'Pending');
assert.equal(state({assessmentError:'request failed'}).pairs[0], 'Run failed');
assert.equal(state({running:'assess'}).build[0], 'Pending');
assert.equal(state({running:'integrate'}).validate[0], 'In progress');
assert.equal(state(run()).prepare[0], 'Exclusions recorded');
assert.equal(state(run()).pairs[0], 'Warnings recorded');
assert.equal(state(run()).plan[0], 'Eligible group found');
assert.equal(state(run()).build[0], 'Skipped');
assert.equal(state(run()).validate[0], 'Skipped');
assert.equal(state(run()).verify[0], 'Verified');
assert.equal(state(run()).export[0], 'Ready to generate');
assert.deepEqual(state(run('assess', false)).build, ['Blocked','Review tissue evidence.']);
assert.equal(state(run('integrate')).validate[0], 'Passed');
assert.equal(state({...run('integrate'), lastXlsx:{xlsx_verification:{passed:true}}}).export[0], 'Verified');
assert.equal(state({...run(),exportAttempts:{xlsx:{label:'Verification failed'}}}).export[0], 'Export failed');
assert.equal(state({attemptOutcome:{execution:'FAILED',validation:'FAIL'}}).validate[0], 'Failed');
assert.equal(state({lastResults:{outcome:{verification:'FAILED'}}}).verify[0], 'Failed');
assert.equal(state({needsAssessment:'Inputs changed.'}).plan[1], 'Inputs changed.');
assert.equal(state(run(), 'SP-C').plan[0], 'Pending');
const incomplete = run('integrate');
incomplete.lastResults.outcome.validation = 'NOT RUN';
assert.equal(state(incomplete).validate[0], 'Not run');
assert.equal(state(incomplete).export[0], 'Unavailable');
"""
    subprocess.run(["node", "-e", HTML_APP[start:end] + checks], check=True)

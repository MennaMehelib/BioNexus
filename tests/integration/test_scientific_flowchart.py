import shutil
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from bionexus.web_flowchart import DETAIL, EDGES, NODES, OVERVIEW, OVERVIEW_EDGES, _diagram
from bionexus.web_flowchart_content import NODE_OVERRIDES, STAGE_LEARNING
from bionexus.web_ui import HTML_APP
from bionexus.web_workflow import STAGES


@pytest.mark.parametrize(("mode", "layout", "edges"), [
    ("overview", OVERVIEW, OVERVIEW_EDGES),
    ("detail", DETAIL, EDGES),
])
def test_every_node_and_edge_is_keyboard_selectable_with_explanation(mode, layout, edges):
    svg = ET.fromstring(_diagram(mode, layout, edges))
    nodes = [el for el in svg.iter("g") if el.get("data-node")]
    arrows = [el for el in svg.iter("g") if el.get("data-edge")]
    groups = [el for el in svg.iter("g") if el.get("class") == "flow-group"]
    expected = {key for row in layout for key in row if key}
    assert len(groups) == 5
    assert {el.get("data-node") for el in nodes} == expected
    assert {el.get("data-edge") for el in arrows} == {f"{a}:{b}" for a, b, *_ in edges}
    assert all(a in expected and b in expected for a, b, *_ in edges)
    assert all(el.get("tabindex") == "0" and el.get("aria-label") for el in nodes + arrows)
    assert {"io", "process", "decision"} == {NODES[key][0] for key in expected}
    assert all(f'data-flow-explanation="{key}"' in HTML_APP for key in expected)
    assert all(NODES[key][1] in {stage[0] for stage in STAGES} for key in expected)


def test_every_flowchart_node_has_full_bilingual_walkthrough_and_verified_traceability():
    src_root = Path(__file__).resolve().parents[2] / "src" / "bionexus"
    tests_root = Path(__file__).resolve().parents[1]
    all_tests = "\n".join(p.read_text(encoding="utf-8") for p in tests_root.rglob("test_*.py"))

    assert set(STAGE_LEARNING) == {stage[0] for stage in STAGES}
    assert set(NODE_OVERRIDES) == set(NODES)
    for key in NODES:
        marker = f'data-flow-explanation="{key}"'
        start = HTML_APP.index(marker)
        end = HTML_APP.index("</article>", start)
        panel = HTML_APP[start:end]
        for heading in (
            "A. ماذا يحدث في هذه الخطوة؟",
            "B. Why does it happen?",
            "C. What enters this stage?",
            "D. How BioNexus performs it internally",
            "E. What comes out? (Planned vs Actual)",
            "F. Scientific concepts &amp; G. Possible outcomes",
            "H. Practical two-study example (illustrative)",
            "I. Graduation defense (Viva) questions &amp; answers",
            "Technical implementation &amp; traceability",
        ):
            assert heading in panel, f"{key} missing {heading}"

    for stage_key, info in STAGE_LEARNING.items():
        trace = info["trace"]
        assert trace["rules"] and trace["artifacts"], f"{stage_key} missing rules/artifacts"
        for rel_path, fn_names in trace["modules"]:
            code = (src_root / rel_path).read_text(encoding="utf-8")
            for fn in fn_names:
                assert f"def {fn}(" in code, f"{stage_key}: def {fn} not found in {rel_path}"
        for test_name in trace["tests"]:
            assert f"def {test_name}(" in all_tests, f"{stage_key}: def {test_name} not found in tests/"


@pytest.mark.skipif(shutil.which("node") is None, reason="Node is needed to exercise browser route logic")
def test_flowchart_uses_current_recorded_decisions_and_receipts():
    start = HTML_APP.index("function flowchartRuntime")
    end = HTML_APP.index("function renderScientificFlowchart", start)
    checks = """
const assert=require('node:assert/strict');
const make=(space,mode,plans=true)=>({
  lastRun:{summary:{space,mode,planned_groups:plans?[{}]:[],studies_excluded:['X']},
  compatibility:[{state:'compatible_with_warnings'}, {state:'requires_manual_review'}]},
  lastResults:{outcome:{verification:'VERIFIED',matrix:mode==='assess'?'Matrix not built':'Matrix built',
    validation:mode==='assess'?'NOT APPLICABLE':'PASS'}}
});
const snapshot=(app={},space='SP-T')=>flowchartRuntime(app,space);
assert.deepEqual(snapshot(),{nodes:{},edges:{}});
for(const [space,node] of [['SP-T','spt'],['SP-P','spp'],['SP-C','spc']]){
  const route=snapshot(make(space,'assess'),space);
  assert.equal(route.edges['target:'+node],'active');
  assert.equal(route.nodes.build,'skipped');
  assert.equal(route.nodes.v01,'skipped');
  assert.equal(route.nodes.verify,'active');
  assert.equal(route.nodes.exclude,'warning');
  assert.equal(route.nodes.gate,'warning');
  assert.equal(route.edges['gate:evidence'],'active');
  assert.equal(route.nodes.download,undefined);
}
assert.equal(snapshot(make('SP-T','assess',false)).nodes.eligible,'blocked');
assert.equal(snapshot(make('SP-T','integrate'),'SP-C').nodes.build,undefined);
const built=make('SP-T','integrate');
assert.equal(snapshot(built).nodes.v01,'active');
built.lastResults.outcome.validation='NOT RUN';
assert.equal(snapshot(built).nodes.v01,undefined);
built.lastResults.outcome.validation='PASS';
built.lastXlsx={xlsx_verification:{passed:true}};
assert.equal(snapshot(built).nodes.download,'active');
built.needsAssessment='Inputs changed';
assert.equal(snapshot(built).nodes.download,undefined);
const fail=snapshot({attemptOutcome:{execution:'FAILED',validation:'FAIL'}});
assert.equal(fail.nodes.v01,'blocked');
assert.equal(fail.edges['v01:failed'],'blocked');
assert.equal(snapshot({lastResults:{outcome:{verification:'FAILED'}}}).nodes.blocked,'blocked');
const exportFail=make('SP-T','integrate');
exportFail.exportAttempts={zip:{label:'Verification failed'}};
assert.equal(snapshot(exportFail).edges['check:exportfail'],'blocked');
assert.equal(snapshot(exportFail).nodes.download,undefined);
const uncertain=snapshot({sessionState:{studies:[{matrix_path:'m',discovery_provenance:{},representation_review:{status:'uncertain'}}]}});
assert.equal(uncertain.nodes.conflict,'warning');
assert.equal(uncertain.edges['conflict:review'],undefined);
"""
    subprocess.run(["node", "-e", HTML_APP[start:end] + checks], check=True)

"""QGIS drops a memory layer's edits on quit and on Project > New or Open, before any
exit blocker or project-clear signal. The mission says so first, and a commit then still
writes the file."""

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from qgis.core import QgsApplication

from src.domain.missionplan import GroupKind, MissionPlan
from src.mission.MissionContext import MissionContext
from src.mission.MissionDocument import MissionDocument


@pytest.fixture
def context(qgis_app: QgsApplication) -> Iterator[MissionContext]:
    context = MissionContext()
    yield context
    context.cleanup()


def _openEdited(context: MissionContext, tmp_path: Path) -> tuple[MissionDocument, Path]:
    path = tmp_path / "survey.json"
    path.write_text(json.dumps(MissionPlan(name=GroupKind.SEQ.value, description="survey").toJson()))
    loaded: list[MissionDocument] = []
    context.missionLoaded.connect(loaded.append)
    assert context.loadMissionFromFile(path)
    context.missionLoaded.disconnect(loaded.append)
    doc = loaded[0]
    context.changeActiveMission(doc.plan.uuid)
    doc.startEditing()
    doc.addGroup(GroupKind.CONC)
    return doc, path


def _groupsInFile(path: Path) -> int:
    return len(MissionPlan.fromJson(json.loads(path.read_text())).tasks)


def test_qgis_dropping_the_edits_says_so_first(context, tmp_path: Path):
    doc, _ = _openEdited(context, tmp_path)
    told: list[bool] = []
    doc.editsAboutToBeDropped.connect(lambda: told.append(doc.isModified()))

    # What QGIS's save-project step does to every modified memory layer.
    doc.layerBridge.waypointLayer.rollBack()

    assert told == [True]


def test_our_own_discard_does_not_say_so(context, tmp_path: Path):
    doc, _ = _openEdited(context, tmp_path)
    told: list[None] = []
    doc.editsAboutToBeDropped.connect(lambda: told.append(None))

    doc.stopEditing(commit=False)

    assert told == []


def test_nothing_to_drop_says_nothing(context, tmp_path: Path):
    doc, _ = _openEdited(context, tmp_path)
    doc.stopEditing(commit=True)
    doc.startEditing()
    told: list[None] = []
    doc.editsAboutToBeDropped.connect(lambda: told.append(None))

    doc.layerBridge.waypointLayer.rollBack()

    assert told == []


def test_committing_when_told_writes_the_file_before_qgis_drops_the_edits(context, tmp_path: Path):
    doc, path = _openEdited(context, tmp_path)
    layer = doc.layerBridge.waypointLayer
    doc.editsAboutToBeDropped.connect(doc.commitKeepEditing)

    layer.rollBack()

    assert _groupsInFile(path) == 1
    assert len(doc.plan.tasks) == 1
    assert not layer.isEditable()

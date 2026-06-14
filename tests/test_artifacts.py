import json
import os
import time

from screen_agent.artifacts import clean_artifacts, export_artifacts, list_artifacts, read_artifact


def test_list_artifacts_returns_summaries(tmp_path):
    artifact = tmp_path / "dom-click.json"
    artifact.write_text(
        json.dumps(
            {
                "artifact_type": "dom-click-result",
                "schema_version": 1,
                "timestamp": "2026-06-05T00:00:00Z",
                "backend": "dom",
                "command_id": "abc123",
                "result_status": "clicked",
                "clicked": True,
                "selector": "#save",
                "target_url": "https://example.test",
                "target_title": "Fixture",
            }
        ),
        encoding="utf-8",
    )

    summaries = list_artifacts(tmp_path)

    assert summaries == [
        {
            "path": str(artifact),
            "artifact_type": "dom-click-result",
            "schema_version": 1,
            "timestamp": "2026-06-05T00:00:00Z",
            "backend": "dom",
            "command_id": "abc123",
            "result_status": "clicked",
            "clicked": True,
            "selector": "#save",
            "target_url": "https://example.test",
            "target_title": "Fixture",
        }
    ]


def test_read_artifact(tmp_path):
    artifact = tmp_path / "artifact.json"
    artifact.write_text('{"clicked": true}', encoding="utf-8")

    assert read_artifact(artifact) == {"clicked": True}


def test_clean_artifacts_requires_approval(tmp_path):
    artifact = tmp_path / "old.json"
    artifact.write_text("{}", encoding="utf-8")
    old_time = time.time() - (40 * 24 * 60 * 60)
    os.utime(artifact, (old_time, old_time))

    result = clean_artifacts(tmp_path, older_than_days=30, approved=False)

    assert result["deleted"] == []
    assert result["would_delete"] == [str(artifact)]
    assert artifact.exists()


def test_clean_artifacts_deletes_when_approved(tmp_path):
    artifact = tmp_path / "old.json"
    artifact.write_text("{}", encoding="utf-8")
    old_time = time.time() - (40 * 24 * 60 * 60)
    os.utime(artifact, (old_time, old_time))

    result = clean_artifacts(tmp_path, older_than_days=30, approved=True)

    assert result["deleted"] == [str(artifact)]
    assert not artifact.exists()


def test_export_artifacts_requires_approval(tmp_path):
    artifact = tmp_path / "artifacts" / "one.json"
    artifact.parent.mkdir()
    artifact.write_text('{"clicked": true}', encoding="utf-8")
    destination = tmp_path / "export"

    result = export_artifacts(artifact.parent, destination, approved=False)

    assert result["exported"] == []
    assert result["would_export"] == [str(artifact)]
    assert not destination.exists()


def test_export_artifacts_copies_when_approved(tmp_path):
    artifact = tmp_path / "artifacts" / "one.json"
    artifact.parent.mkdir()
    artifact.write_text('{"clicked": true}', encoding="utf-8")
    destination = tmp_path / "export"

    result = export_artifacts(artifact.parent, destination, approved=True)

    exported = destination / "one.json"
    assert result["exported"] == [str(exported)]
    assert exported.read_text(encoding="utf-8") == '{"clicked": true}'

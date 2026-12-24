"""karma_ml.trained: checksums before loading, weights_only, clear reasons, and page preparation as in training."""
import hashlib

import numpy as np
import pytest

from karma_ml.trained import loader as L

torch = pytest.importorskip("torch")
torchvision = pytest.importorskip("torchvision")

META = {"region": {"task": "regions", "classes": ["__background__", "answer_region"], "min_size": 640, "max_size": 960},
        "evidence": {"task": "evidence", "classes": ["__background__", "evidence"], "min_size": 384, "max_size": 1280}}


def _checkpoint(kind):
    from torchvision.models.detection.faster_rcnn import FastRCNNPredictor
    m = torchvision.models.detection.fasterrcnn_mobilenet_v3_large_fpn(weights=None, weights_backbone=None,
                                                                        num_classes=91)
    m.roi_heads.box_predictor = FastRCNNPredictor(m.roi_heads.box_predictor.cls_score.in_features, 2)
    meta = {**META[kind], "arch": "fasterrcnn_mobilenet_v3_large_fpn", "render_dpi": 150, "region_pad": 12,
            "val_students": ["ENG-02", "MAT-04"], "excluded": ["MAT-03"], "examiner_ink_masked": True}
    return {"model": m.state_dict(), "meta": meta, "val": {"mAP50": 0.5}, "epoch": 1}


@pytest.fixture(scope="module")
def blobs(tmp_path_factory):
    d = tmp_path_factory.mktemp("ck")
    out = {}
    for kind, name in L.KINDS.items():
        torch.save(_checkpoint(kind), d / name)
        out[kind] = (d / name).read_bytes()
    return out


def _folder(tmp_path, blobs, manifest=None, skip=()):
    w = tmp_path / "weights"
    w.mkdir()
    lines = ["sha256\tfile"]
    for kind, name in L.KINDS.items():
        if kind in skip:
            continue
        (w / name).write_bytes(blobs[kind])
        lines.append(f"{hashlib.sha256(blobs[kind]).hexdigest()}\t{name}")
    (w / "MANIFEST.tsv").write_text(manifest if manifest is not None else "\n".join(lines) + "\n", encoding="utf-8")
    return tmp_path


def test_no_folder_set_gives_a_reason(monkeypatch):
    monkeypatch.delenv(L.ENV, raising=False)
    m = L.TrainedModels()
    assert "KARMA_TRAINED_DIR" in m.problem("region")
    with pytest.raises(L.ModelUnavailable, match="KARMA_TRAINED_DIR"):
        m.load("region")


def test_folder_comes_from_the_setting(tmp_path, blobs, monkeypatch):
    monkeypatch.setenv(L.ENV, str(_folder(tmp_path, blobs)))
    assert L.TrainedModels().problem("region") == ""


def test_missing_file_and_missing_line_are_named(tmp_path, blobs):
    m = L.TrainedModels(_folder(tmp_path, blobs, skip=("evidence",)))
    assert m.problem("region") == ""
    assert m.problem("evidence") == "evidence_detector.pt is not in the models folder"
    (tmp_path / "weights" / "evidence_detector.pt").write_bytes(blobs["evidence"])
    assert m.problem("evidence") == "evidence_detector.pt has no line in the checksum list"


@pytest.mark.parametrize("manifest, reason", [("", "does not start"), ("sha\tfile\n", "does not start"),
                                              ("sha256\tfile\nxyz\tregion_detector.pt\n", "malformed")])
def test_a_bad_checksum_list_is_refused(tmp_path, blobs, manifest, reason):
    m = L.TrainedModels(_folder(tmp_path, blobs, manifest=manifest))
    assert reason in m.problem("region")


def test_no_checksum_list_is_named(tmp_path, blobs):
    folder = _folder(tmp_path, blobs)
    (folder / "weights" / "MANIFEST.tsv").unlink()
    assert "checksum list" in L.TrainedModels(folder).problem("region")


def test_a_changed_file_is_not_loaded_and_problem_remembers_it(tmp_path, blobs):
    folder = _folder(tmp_path, blobs)
    path = folder / "weights" / "region_detector.pt"
    bad = bytearray(blobs["region"]); bad[len(bad) // 2] ^= 0xFF
    path.write_bytes(bytes(bad))
    m = L.TrainedModels(folder)
    assert m.problem("region") == ""                       # cheap: no hashing before a load
    with pytest.raises(L.ModelUnavailable, match="does not match its checksum"):
        m.load("region")
    assert m.problem("region") == "region_detector.pt does not match its checksum"
    path.write_bytes(blobs["region"])                     # put right: the reason goes away
    assert m.problem("region") == ""
    assert isinstance(m.load("region"), L.Detector)


class Evil:
    """Any class: unpickling it needs code, which weights_only refuses."""


def test_a_file_that_needs_code_to_open_is_refused(tmp_path, blobs):
    folder = _folder(tmp_path, blobs)
    path = folder / "weights" / "region_detector.pt"
    torch.save({"model": {}, "meta": META["region"], "x": Evil()}, path)
    (folder / "weights" / "MANIFEST.tsv").write_text(
        f"sha256\tfile\n{hashlib.sha256(path.read_bytes()).hexdigest()}\tregion_detector.pt\n", encoding="utf-8")
    with pytest.raises(L.ModelUnavailable, match="cannot be opened safely"):
        L.TrainedModels(folder).load("region")


def test_the_wrong_model_in_a_file_is_refused(tmp_path, blobs):
    swapped = {"region": blobs["evidence"], "evidence": blobs["region"]}
    m = L.TrainedModels(_folder(tmp_path, swapped))
    with pytest.raises(L.ModelUnavailable, match="not the region model"):
        m.load("region")
    assert "not the region model" in m.problem("region")


def test_unknown_kind():
    assert "unknown model kind" in L.TrainedModels("x").problem("matcher")


def test_each_load_builds_its_own_detector(tmp_path, blobs):
    m = L.TrainedModels(_folder(tmp_path, blobs), threads=1)
    a, b = m.load("region"), m.load("evidence")
    assert (a.kind, b.kind) == ("region", "evidence") and a.model is not b.model
    assert a.model.roi_heads.detections_per_img == 40 and b.model.roi_heads.detections_per_img == 20
    assert (a.model.transform.min_size, b.model.transform.max_size) == ((640,), 1280)
    assert (a.threshold, b.threshold) == (0.5, 0.3)


def test_find_runs_on_a_page(tmp_path, blobs):
    det = L.TrainedModels(_folder(tmp_path, blobs), threads=1).load("region")
    det.threshold = 0.0
    found = det.find(np.full((400, 300, 3), 255, np.uint8))
    assert all(isinstance(f, L.Found) and f.parent is None for f in found)
    with pytest.raises(ValueError):
        det.find(np.zeros((10, 10), np.uint8))


def test_examiner_ink_is_masked_and_student_ink_kept():
    page = np.full((40, 40, 3), 255, np.uint8)
    page[5:10, 5:10] = (230, 30, 60)        # red tick
    page[25:30, 25:30] = (20, 30, 160)      # blue student ink
    out = L.mask_examiner_ink(page)
    assert (out[5:10, 5:10] == 255).all() and (out[25:30, 25:30] == page[25:30, 25:30]).all()


def test_region_crop_pads_12_px_and_clips():
    assert L.region_crop((100, 100, 200, 300), 1000, 1000) == (88, 88, 212, 312)
    assert L.region_crop((5, 5, 995, 990), 1000, 1000) == (0, 0, 1000, 1000)


class _Stub(L.Detector):
    """Evidence detector whose model returns fixed boxes in crop pixels."""

    def __init__(self, per_crop):
        super().__init__("evidence", None)
        self.per_crop, self.crops = per_crop, []

    def _run(self, crop):
        self.crops.append(crop.shape[:2])
        b, s = self.per_crop[len(self.crops) - 1]
        return np.asarray(b, np.float32).reshape(-1, 4), np.asarray(s, np.float32)


def test_evidence_boxes_are_in_page_pixels_with_their_answer_and_deduplicated():
    page = np.full((500, 400, 3), 255, np.uint8)
    regions = [(100, 100, 200, 200), (110, 110, 210, 210), (1, 1, 3, 3)]   # two overlap; one too small even with padding
    det = _Stub([([[10, 10, 50, 50]], [0.9]), ([[0, 0, 40, 40]], [0.8])])
    found = det.find(page, regions)
    assert det.crops == [(124, 124), (124, 124)]        # padded crops; the 5 px region is skipped
    assert found == [L.Found((98.0, 98.0, 138.0, 138.0), pytest.approx(0.9), 0)]   # the overlapping copy is removed


def test_evidence_without_answers_finds_nothing():
    assert _Stub([]).find(np.full((50, 50, 3), 255, np.uint8), []) == []

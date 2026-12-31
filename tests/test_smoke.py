"""Smoke test on a tiny made-up publication list, offline (no OpenAlex, no ffmpeg).

Run:  pytest tests      (or: python tests/test_smoke.py)
"""
import json
import pathlib
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "src"))

from dart_coauth_viz import Scene, export_web, load_config, load_data, still  # noqa: E402


def _paper(i, year, title, authors):
    return {"type": "article-journal", "title": title, "DOI": f"10.0000/test.{i}",
            "container-title": ["Journal of Tests"], "issued": {"date-parts": [[year, (i % 12) + 1]]},
            "author": [{"family": f, "given": g} for g, f in authors]}


PUBS = [
    _paper(1, 2001, "Ensemble filter for weather radar", [("Jeffrey", "Anderson"), ("Ann", "Smith")]),
    _paper(2, 2003, "Ocean data assimilation", [("J. L.", "Anderson"), ("Bo", "Chen"), ("Ann", "Smith")]),
    _paper(3, 2005, "Land surface snow assimilation", [("Bo", "Chen"), ("Cy", "Diaz")]),
    _paper(4, 2006, "Ionosphere electron density", [("Dee", "Evans"), ("Eli", "Fox"), ("Fay", "Gold")]),
    _paper(5, 2006, "Thermosphere model", [("Dee", "Evans"), ("Eli", "Fox")]),
]


def test_web_and_still():
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        (d / "pubs.json").write_text(json.dumps(PUBS))
        cfg = load_config(pubs=d / "pubs.json", out_dir=d / "out", domain_overrides="",
                          team={("anderson", "jeffrey"): "Jeff Anderson"}, n_labels=3, note_min_authors=2)
        data = load_data(cfg, fetch=False, log=lambda *a: None)
        assert (data.first, data.last) == (2001, 2006)
        assert len(data.A) == 7                     # "J. L. Anderson" merged into Jeffrey Anderson
        web = export_web(data, log=lambda *a: None)
        net = json.loads((web / "data.js").read_text().split("=", 1)[1].rstrip().rstrip(";"))
        assert len(net["authors"]) == 7 and len(net["papers"]) == 5
        assert any(a["n"] == "Jeff Anderson" and a.get("T") for a in net["authors"])
        assert len(net["groups"]) == 1              # the space-weather trio is a separate group
        png = still(Scene(data, "light"), "light", log=lambda *a: None)
        assert png.exists() and png.stat().st_size > 10_000


if __name__ == "__main__":
    test_web_and_still()
    print("ok")

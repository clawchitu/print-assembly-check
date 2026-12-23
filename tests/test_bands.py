"""A cone that goes all the way round, where the kernel draws nothing: from its own rims, and only when it is just that."""
import build123d as bd
import numpy as np
import pytest

from pac import bands, geom
from pac.features import find


def countersunk(at=(0, 0, 0), turn=(0, 0, 0)):
    plate = bd.Box(20, 20, 6) - bd.Cylinder(1.7, 6) - bd.Pos(0, 0, 2) * bd.Cone(1.7, 3.7, 2)
    return (bd.Pos(*at) * bd.Rot(*turn) * plate).solids()[0]


def bolt():
    return (bd.Cylinder(1.5, 10) + bd.Pos(0, 0, 6) * bd.Cone(1.5, 3, 2)).solids()[0]


def split():
    """One rim is two arcs, for half of the plate around it is lower."""
    return (countersunk() + bd.Pos(0, 0, -4) * (bd.Box(20, 20, 2) - bd.Cylinder(1.7, 2) - bd.Pos(5, 0, 0) * bd.Box(10, 20, 2))).solids()[0]


@pytest.fixture
def undrawn(monkeypatch):
    """The kernel gives up on every cone."""
    real = geom._triangles
    monkeypatch.setattr(geom, "_triangles", lambda f: None if f.geom_type == bd.GeomType.CONE else real(f))


def closed(faces):
    """Every edge of a triangle is there once each way, so there is no slit."""
    corners, at = np.unique(np.round(np.concatenate(faces).reshape(-1, 3), 6), axis=0, return_inverse=True)
    t = at.reshape(-1, 3)
    e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    e = e[e[:, 0] != e[:, 1]]
    return sorted(map(tuple, e)) == sorted(map(tuple, e[:, ::-1]))


def test_a_cylinder_too(monkeypatch):
    real, solid = geom._triangles, countersunk()
    monkeypatch.setattr(geom, "_triangles", lambda f: None if f.geom_type == bd.GeomType.CYLINDER else real(f))
    faces = geom.triangles(solid, 0.01)
    assert closed(faces) and geom.fault_of(solid) == ""


@pytest.mark.parametrize("solid", [countersunk(), countersunk((3, -7, 11), (31, 47, 12)), bolt(), split()], ids=["plate", "turned", "bolt", "split"])
@pytest.mark.parametrize("tol", [0.01, 0.1])
def test_a_band_is_as_good_as_the_kernel_draws_it(undrawn, solid, tol):
    faces = geom.triangles(solid, tol)
    volume = sum(np.einsum("ij,ij->i", t[:, 0], np.cross(t[:, 1], t[:, 2])).sum() for t in faces) / 6
    assert closed(faces) and volume == pytest.approx(solid.volume, rel=0.02)         # the right way round, too
    f, t = next((f, t) for f, t in zip(solid.faces(), faces) if f.geom_type == bd.GeomType.CONE)
    for w in ((1, 1, 1), (1, 1, 0), (0, 1, 1), (1, 0, 1), (3, 1, 1)):
        assert max(f.distance_to(bd.Vector(*p)) for p in np.einsum("k,nkj->nj", np.array(w) / sum(w), t)) <= tol


@pytest.mark.parametrize("many, fine", [((8, 8), False), ((90, 8), False), ((90, 61), True), ((61, 90), True)])
def test_rims_that_are_too_coarse_are_asked_for_again(monkeypatch, many, fine):
    """However unlike the two are, a triangle is no further off than it may be, or there is none."""
    face = next(f for f in countersunk().faces() if f.geom_type == bd.GeomType.CONE)
    monkeypatch.setattr(bands, "_drawn", lambda e, f: np.array([[*bd.Edge(e).position_at(k / n + 0.013 * (n == 61))] for n in [many[bd.Edge(e).length > 15]] for k in range(n + 1)]))
    got, more = bands.draw(face, lambda e: [face.wrapped], 0.01)
    assert (got is not None, more) == (fine, not fine)
    if fine:
        spots = np.einsum("mk,nkj->mnj", np.array([(1, 1, 1), (3, 3, 0), (0, 3, 3), (3, 0, 3)]) / [[3], [6], [6], [6]], got).reshape(-1, 3)
        assert max(face.distance_to(bd.Vector(*p)) for p in spots) <= 0.01


def test_the_part_is_used_and_all_is_found_on_it(undrawn, monkeypatch, tmp_path):
    bd.export_step(countersunk(), str(tmp_path / "s.step"))
    got = find(geom.load_step(tmp_path / "s.step"))
    monkeypatch.undo()
    assert got == find(bd.import_step(str(tmp_path / "s.step")))


def test_the_count_still_finds_what_is_wrong(undrawn):
    """A bolt through a plate that is not cut for it, given as one skin."""
    both = geom.triangles(countersunk(), 0.01) + geom.triangles(bd.Pos(2, 0, 0) * bolt(), 0.01)
    assert geom.runs_through_itself(both, 0.01) is True


def test_a_missing_face_is_still_a_slit(undrawn, monkeypatch):
    faces = geom.triangles(countersunk(), 0.01)
    assert geom.runs_through_itself(faces, 0.01) is False
    n = next(n for n, f in enumerate(countersunk().faces()) if f.geom_type == bd.GeomType.CONE)
    assert geom.runs_through_itself(faces[:n] + faces[n + 1:], 0.01) is not False


@pytest.mark.parametrize("solid", [
    (bd.Box(20, 20, 6) - bd.Pos(0, 0, 2) * bd.Cone(1.7, 3.7, 2) - bd.Cylinder(1.7, 6) - bd.Pos(5, 0, 2.5) * bd.Box(10, 1, 1)),           # a notch in the rim
    bd.Cone(3, 0, 5),                                                                                                                 # a tip
    bd.Cone(3, 2, 5) & bd.Pos(5, 0, 0) * bd.Box(10, 10, 10),                                                                          # half of it
    bd.Cone(3, 2, 5) & bd.Rot(0, 10, 0) * bd.Box(20, 20, 3)], ids=["notch", "tip", "half", "slanted"])
def test_anything_else_is_still_refused(undrawn, solid):
    assert geom.fault_of(solid.solids()[0]) == "a face cannot be drawn"


def test_nothing_beside_it_to_start_from(monkeypatch):
    monkeypatch.setattr(geom, "_triangles", lambda f: None)
    monkeypatch.setattr(bands, "_drawn", lambda e, f: None)
    assert geom.triangles(countersunk(), 0.01) is None


def test_a_solid_that_is_inside_out_is_called_so(monkeypatch, tmp_path):
    """Written out and read again it would be put right, so it is handed over as it is."""
    solid = bd.Solid(bd.Box(3, 3, 3).solids()[0].wrapped.Reversed())
    assert solid.volume < 0
    monkeypatch.setattr(bd, "import_step", lambda path: solid)
    with pytest.raises(ValueError, match="inside out"):
        geom.load_step(tmp_path / "s.step")

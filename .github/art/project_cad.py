
"""Hidden-line drawings of juw12's own CAD models, part by part, as 2D polylines (JSON).

Needs the CAD kernel (pip install cadquery-ocp-novtk numpy shapely) and clones of juw12/thrum, juw12/pocket-pet
and juw12/earshot next to this file.

Every part group is projected on its own (its visible edges plus its filled silhouette), so the groups can be
drawn back to front, moved apart along the assembly axis and still hide each other correctly.
Usage: python project_cad.py <view.json> <out.json>
"""
import json
import math
import sys
from pathlib import Path

import numpy as np
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve
from OCP.BRepLib import BRepLib
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.GCPnts import GCPnts_TangentialDeflection
from OCP.HLRAlgo import HLRAlgo_Projector
from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE
from OCP.TopExp import TopExp_Explorer
from OCP.TopLoc import TopLoc_Location
from OCP.TopoDS import TopoDS, TopoDS_Compound
from OCP.gp import gp_Ax2, gp_Dir, gp_Pnt
from shapely.geometry import Polygon
from shapely.ops import unary_union

HERE = Path(__file__).resolve().parent
as_edge = getattr(TopoDS, "Edge_s", None) or TopoDS.Edge
as_face = getattr(TopoDS, "Face_s", None) or TopoDS.Face


def compound_of(shapes):
    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    for shape in shapes:
        builder.Add(compound, shape)
    return compound


def axes_for(view):
    """Image x, image y and towards-viewer directions. Two ways to say where the camera is:
    tilt/turn/axis_angle: the assembly axis Z points `axis_angle` degrees on the sheet (exploded views);
    yaw/pitch: a device that stands upright (Y up) and is seen from the front (the -Z side)."""
    if "yaw" in view:
        yaw, pitch = math.radians(view["yaw"]), math.radians(view["pitch"])
        viewer = np.array([math.sin(yaw) * math.cos(pitch), math.sin(pitch), -math.cos(yaw) * math.cos(pitch)])
        image_y = np.array([0.0, 1.0, 0.0]) - viewer * viewer[1]
        image_y /= np.linalg.norm(image_y)
        return np.cross(image_y, viewer), image_y, viewer
    tilt, turn = math.radians(view["tilt"]), math.radians(view["turn"])
    viewer = np.array([math.sin(tilt) * math.sin(turn), -math.sin(tilt) * math.cos(turn), math.cos(tilt)])
    z_axis = np.array([0.0, 0.0, 1.0])
    along = z_axis - viewer * (z_axis @ viewer)
    along /= np.linalg.norm(along)
    across = np.cross(viewer, along)
    angle = math.radians(view["axis_angle"])
    image_x = math.cos(angle) * along - math.sin(angle) * across
    image_y = np.cross(viewer, image_x)
    return image_x, image_y, viewer


def polyline(edge):
    curve = BRepAdaptor_Curve(edge)
    sampler = GCPnts_TangentialDeflection(curve, 0.12, 0.02)
    return [[round(sampler.Value(i).X(), 3), round(sampler.Value(i).Y(), 3)] for i in range(1, sampler.NbPoints() + 1)]


def visible_lines(shape, axes):
    image_x, image_y, viewer = axes
    projector = HLRAlgo_Projector(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(*viewer), gp_Dir(*image_x)))
    algorithm = HLRBRep_Algo()
    algorithm.Add(shape)
    algorithm.Projector(projector)
    algorithm.Update()
    algorithm.Hide()
    to_shape = HLRBRep_HLRToShape(algorithm)
    found = {}
    for kind, method in (("sharp", "VCompound"), ("outline", "OutLineVCompound"), ("smooth", "Rg1LineVCompound")):
        result = getattr(to_shape, method)()
        lines = []
        if result is not None and not result.IsNull():
            BRepLib.BuildCurves3d_s(result)
            explorer = TopExp_Explorer(result, TopAbs_EDGE)
            while explorer.More():
                points = polyline(as_edge(explorer.Current()))
                if len(points) > 1:
                    lines.append(points)
                explorer.Next()
        found[kind] = lines
    return found


def silhouette(shape, axes):
    image_x, image_y, _ = axes
    BRepMesh_IncrementalMesh(shape, 0.05, False, 0.2, True)
    triangles = []
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        location = TopLoc_Location()
        mesh = BRep_Tool.Triangulation_s(as_face(explorer.Current()), location)
        if mesh is not None:
            transform = location.Transformation()
            nodes = []
            for index in range(1, mesh.NbNodes() + 1):
                point = mesh.Node(index).Transformed(transform)
                vector = np.array([point.X(), point.Y(), point.Z()])
                nodes.append((float(vector @ image_x), float(vector @ image_y)))
            for index in range(1, mesh.NbTriangles() + 1):
                a, b, c = (mesh.Triangle(index).Value(k) - 1 for k in (1, 2, 3))
                triangle = Polygon([nodes[a], nodes[b], nodes[c]])
                if triangle.area > 1e-7:
                    triangles.append(triangle.buffer(0.004, join_style=2))
        explorer.Next()
    merged = unary_union(triangles).simplify(0.008)
    pieces = list(merged.geoms) if hasattr(merged, "geoms") else [merged]
    rings = []
    for piece in pieces:
        rings.append([[round(x, 3), round(y, 3)] for x, y in piece.exterior.coords])
        for hole in piece.interiors:
            if Polygon(hole).area > 0.02:
                rings.append([[round(x, 3), round(y, 3)] for x, y in hole.coords])
    return rings


def thrum():
    sys.path.insert(0, str(HERE / "thrum" / "cad"))
    import build_band
    _, bottom, top, cradle, parts, _ = build_band.build(export=False)
    skin = [name for name in parts if name in ("window_glass", "temp_pin", "charge_pin_p", "charge_pin_n") or name.startswith(("led_", "photodiode"))]
    pipes = [name for name in parts if name.startswith("light_pipe")]
    cell = [name for name in parts if name.startswith("cell")]
    board = [name for name in parts if name not in skin + pipes + cell]
    return [
        ("cradle", {"cradle": cradle}),
        ("window", {name: parts[name] for name in skin}),
        ("lower_shell", {"lower_shell": bottom}),
        ("board", {name: parts[name] for name in board}),
        ("cell", {name: parts[name] for name in cell}),
        ("upper_shell", {"upper_shell": top}),
    ]


def clink():
    sys.path.insert(0, str(HERE / "pocket-pet" / "clink" / "cad"))
    import build_pet
    _, _, tub, lid, parts, _ = build_pet.build(export=False)
    layers = {
        "screen": ["oled_glass", "oled_pcb", "oled_back_parts"],
        "battery": ["battery_502030", "touch_ttp223", "shake_sw18010p", "haptic_motor_1027"],
    }
    rest = [name for name in parts if not any(name in names for names in layers.values())]
    return [
        ("tub", {"tub": tub}),
        ("screen", {name: parts[name] for name in layers["screen"] if name in parts}),
        ("battery", {name: parts[name] for name in layers["battery"] if name in parts}),
        ("boards", {name: parts[name] for name in rest}),
        ("lid", {"lid": lid}),
    ]


def earshot():
    sys.path.insert(0, str(HERE / "earshot" / "cad"))
    import build_shell
    d = build_shell.derived(build_shell.PARAMS if hasattr(build_shell, "PARAMS") else {})
    spots = build_shell.layout(d)
    tub, lid = build_shell.build_tub(d, spots), build_shell.build_lid(d, spots)
    parts = build_shell.build_parts(d, spots)
    return [("tub", {"tub": tub}), ("parts", dict(parts)), ("lid", {"lid": lid})]


MODELS = {"thrum": thrum, "clink": clink, "earshot": earshot}


def main():
    jobs = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    built = {}
    output = []
    for job in jobs:
        if job["model"] not in built:
            built[job["model"]] = MODELS[job["model"]]()
        axes = axes_for(job["view"])
        image_x, image_y, viewer = axes
        z_axis = np.array([0.0, 0.0, 1.0])
        groups = []
        for name, shapes in built[job["model"]]:
            whole = compound_of(shapes.values())
            groups.append({
                "name": name,
                "lines": visible_lines(whole, axes),
                "fill": silhouette(whole, axes),
                "parts": {part: silhouette(shape, axes) for part, shape in shapes.items()} if len(shapes) > 1 else {},
            })
            print(job["model"], name, {kind: len(lines) for kind, lines in groups[-1]["lines"].items()}, flush=True)
        output.append({
            "id": job["id"], "model": job["model"], "view": job["view"],
            "axis": [float(z_axis @ image_x), float(z_axis @ image_y)], "towards": float(z_axis @ viewer),
            "image_x": [float(value) for value in image_x], "image_y": [float(value) for value in image_y],
            "groups": groups,
        })
    Path(sys.argv[2]).write_text(json.dumps(output), encoding="utf-8")
    print("written", sys.argv[2])


if __name__ == "__main__":
    main()

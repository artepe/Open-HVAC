"""Read an Ouflex Tool engineering project (device.dev) without Windows.

The controller keeps the engineering project that Ouflex Tool uploaded with the application in
/root/tool_data.zip (a 7z archive holding device.dev, a .NET BinaryFormatter graph of
COuFlexDevice).  This module decodes it with nrbf.py (standard library only) and turns it into a plain model: applications and blocks with diagram coordinates and
execution order, pins with object IDs and links, physical I/O, the panel menu tree and time
programs.  Secrets (passwords, FTP and user credentials) are never put into the model.
"""
import hashlib
import json
import re

from . import nrbf

SECRET = re.compile(r"pass|pwd|ftp|user|key", re.I)
TOOL_DATA = "/root/tool_data.zip"  # path on the controller


def _cls(o):
    return o.cls.split(",")[0].split(".")[-1] if isinstance(o, nrbf.NObj) else None


def _g(o, k, default=None):
    """Field by name, ignoring the 'Base+' prefix BinaryFormatter puts on inherited members."""
    if not isinstance(o, nrbf.NObj):
        return default
    if k in o:
        return o[k]
    for key, v in o.items():
        if key.endswith("+" + k):
            return v
    return default


def _list(o):
    if isinstance(o, list):
        return [x for x in o if x is not None]
    if isinstance(o, nrbf.NObj) and "_items" in o:
        return [x for x in (o["_items"] or [])[:o.get("_size", 0)] if x is not None]
    return []


def _enum(o):
    return o.get("value__") if isinstance(o, nrbf.NObj) and "value__" in o else o


def _text(ml):
    strings = _g(ml, "m_Strings")
    if isinstance(strings, nrbf.NObj) and "KeyValuePairs" in strings:
        return {str(_g(kv, "key")): _g(kv, "value") for kv in strings["KeyValuePairs"] or [] if _g(kv, "value")}
    return {}


def _v(o, k, default=None):
    return _enum(_g(o, k, default))


def _scalar(v):
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    return None


class _Model:
    def __init__(self, root):
        self.root = root
        self.pin_owner = {}  # id(pin object) -> (node id, pin name)
        self.nodes = []
        self.points = []

    def build(self):
        apps = _g(self.root, "m_Applications")
        tree = self.container(apps, [], 0)
        # physical / top-level points
        for o in _list(_g(apps, "m_ObjectList")):
            self.pin_owner.setdefault(id(o), ("", _g(o, "m_VariableName")))
        for o in _list(_g(apps, "m_ObjectList")):
            self.points.append(self.pin(o, None))
        self.link(tree)
        return tree

    def container(self, data, path, depth):
        kids = []
        for c in _list(_g(data, "m_RuntimeComponents")):
            cd = _g(c, "m_ComponentData")
            name = _g(c, "m_VariableName") or "?"
            nid = "/".join(path + [name])
            node = dict(
                id=nid, name=name, kind="app" if _cls(cd) == "CApplicationData" else "block",
                type=_g(cd, "m_TypeName"), library=_g(cd, "m_LibraryName"),
                x=_g(c, "m_XCordinate", 0), y=_g(c, "m_YCordinate", 0),
                order=_g(c, "m_ExecutionOrder"), interval=_g(cd, "m_ExecutionInterval"),
                label=_text(_g(c, "m_DisplayName")) or _text(_g(cd, "m_DisplayName")),
                hidden=bool(_g(c, "m_HiddenComponent")), pins=[], children=[])
            for o in _list(_g(cd, "m_ObjectList")):
                self.pin_owner[id(o)] = (nid, _g(o, "m_VariableName"))
                node["pins"].append(self.pin(o, o))
            if depth < 8:
                node["children"] = self.container(cd, path + [name], depth + 1)
            self.nodes.append(node)
            kids.append(node)
        return kids

    def pin(self, o, raw):
        p = dict(
            name=_g(o, "m_VariableName"), cls=_cls(o), obj=_g(o, "m_ObjectIdentifier") or None,
            otype=_enum(_g(o, "m_ObjectType")), dtype=_enum(_g(o, "m_ValueType")),
            value=_scalar(_g(o, "m_PresentValue")), unit=_g(o, "m_UnitStr") or None,
            min=_scalar(_g(o, "m_MinValue")), max=_scalar(_g(o, "m_MaxValue")),
            label=_text(_g(o, "m_DisplayName")), channel=_g(o, "m_ChannelName"),
            prop=_v(o, "m_ReferenceProperty"), io=_v(o, "m_IoType"))
        enums = [dict(value=_g(e, "m_Value"), text=_text(_g(e, "m_Text"))) for e in _list(_g(o, "m_Enums")) + _list(_g(o, "m_States"))]
        if enums:
            p["enums"] = enums
        if _cls(o) == "CBacnetScheduleObject":
            p["schedule"] = self.schedule(o)
        p["_ref"] = _g(o, "m_ReferenceObject")
        return p

    def schedule(self, o):
        week = _g(_g(o, "m_WeeklySchedule"), "m_WeeklySchedule")
        days = []
        for d in _list(week):
            days.append([dict(time=_scalar(_g(tv, "m_Time")) or str(_g(tv, "m_Time")), value=_scalar(_g(tv, "m_Value")))
                         for tv in _list(_g(d, "m_TimeValues"))])
        exc = _list(_g(_g(o, "m_ExceptionSchedule"), "m_SpecialEvents"))
        return dict(type=_v(o, "m_TimeProgramType"), default=_scalar(_g(o, "m_DefaultValue")),
                    week=days, exceptions=len(exc), targets=len(_list(_g(o, "m_ReferenceObjects"))))

    def walk_points(self, root):
        seen = set()
        for o in _list(_g(_g(root, "m_PhysicalPoints"), "m_Points")) or []:
            if id(o) not in seen:
                seen.add(id(o))
                yield o

    def link(self, nodes):
        for n in self.nodes:
            for p in n["pins"]:
                r = p.pop("_ref")
                if r is not None:
                    owner = self.pin_owner.get(id(r))
                    p["ref"] = dict(node=owner[0] if owner else None,
                                    pin=owner[1] if owner else _g(r, "m_VariableName"),
                                    obj=_g(r, "m_ObjectIdentifier") or None,
                                    channel=_g(r, "m_ChannelName"))
        for p in self.points:
            p.pop("_ref", None)


def _menu(item, depth, seen):
    """CSVObject (menu) -> {label, rows:[...]}; CDisplayItem rows point at objects or submenus."""
    if not isinstance(item, nrbf.NObj) or id(item) in seen or depth > 12:
        return None
    seen.add(id(item))
    rows = []
    for d in _list(_g(item, "m_SubOrdinateList")):
        ref = _g(d, "m_ObjectPropertyRef")
        target = _g(ref, "m_BacnetObject")
        row = dict(label=_text(_g(d, "m_DisplayName")) or _text(_g(target, "m_DisplayName")),
                   point=_v(d, "m_PointType"), menu_type=_v(d, "m_MenuType"),
                   access=_g(d, "m_AccessRightLevel"), visible=_g(d, "m_VisibleLevel"), hidden=bool(_g(d, "m_Hidden")),
                   unit=_g(d, "m_Unit") or None, min=_g(d, "m_MinValue") or None, max=_g(d, "m_MaxValue") or None,
                   obj=_g(target, "m_ObjectIdentifier") or None, prop=_v(ref, "m_BacnetProperty"),
                   target=_g(target, "m_VariableName"), target_cls=_cls(target))
        if _cls(target) == "CSVObject":
            row["menu"] = _menu(target, depth + 1, seen)
        rows.append(row)
    return dict(label=_text(_g(item, "m_DisplayName")), obj=_g(item, "m_ObjectIdentifier") or None, rows=rows)


def parse(blob):
    """blob: tool_data.zip (7z) or device.dev bytes -> model dict."""
    if blob[:6] == b"7z\xbc\xaf\x27\x1c":
        files = nrbf.read_7z(blob)
        name, dev = next(iter(files.items()))
    else:
        name, dev = "device.dev", blob
    root, objs = nrbf.load(dev)
    if _cls(root) != "COuFlexDevice":
        raise ValueError("The file is not an Ouflex Tool device project")
    m = _Model(root)
    tree = m.build()
    apps = _g(root, "m_Applications")
    ui = _g(apps, "m_UIService")
    menus = dict(main=_menu(_g(ui, "m_MainMenu"), 0, set()), local=_menu(_g(ui, "m_LocalMenu"), 0, set()))
    app_menus = []

    def collect(data, path):
        for c in _list(_g(data, "m_RuntimeComponents")):
            cd = _g(c, "m_ComponentData")
            if _cls(cd) == "CApplicationData":
                mm = _menu(_g(cd, "m_Menu"), 0, set())
                if mm and mm["rows"]:
                    app_menus.append(dict(app="/".join(path + [_g(c, "m_VariableName")]), menu=mm))
                collect(cd, path + [_g(c, "m_VariableName")])
    collect(apps, [])
    blocks = [n for n in m.nodes if n["kind"] == "block"]
    schedules = [dict(node=n["id"], **p) for n in m.nodes for p in n["pins"] if "schedule" in p]
    device = dict(
        name=_g(root, "m_Name"), type=_g(root, "m_TypeName"), file=name,
        loaded=_g(root, "m_DataLoadingDateTime"), version=_list(_g(root, "m_DeviceVersion")),
        languages=[str(x) for x in _list(_g(root, "m_SupportedLangs"))][:12],
        modified=_g(apps, "m_LastModified") or None)
    counts = dict(objects=len(objs), applications=sum(1 for n in m.nodes if n["kind"] == "app"),
                  blocks=len(blocks), block_types=len({b["type"] for b in blocks}),
                  pins=sum(len(n["pins"]) for n in m.nodes),
                  links=sum(1 for n in m.nodes for p in n["pins"] if p.get("ref")),
                  schedules=len(schedules), physical_points=len(m.points))
    return dict(device=device, counts=counts, tree=tree, points=m.points, menus=menus,
                app_menus=app_menus, schedules=schedules,
                sha256=hashlib.sha256(dev).hexdigest(), size=len(dev))


def summary(model):
    """Counts and structure only: no labels, values or identifiers of the site."""
    types = {}
    for n in _iter(model["tree"]):
        if n["kind"] == "block":
            types[n["type"]] = types.get(n["type"], 0) + 1
    return dict(counts=model["counts"], device_version=model["device"]["version"],
                block_types=dict(sorted(types.items())), sha256=model["sha256"], size=model["size"])


def _iter(nodes):
    for n in nodes:
        yield n
        yield from _iter(n["children"])


def main(argv=None):
    import argparse
    import sys
    ap = argparse.ArgumentParser(description="Decode tool_data.zip / device.dev offline (read only).")
    ap.add_argument("file", help="tool_data.zip downloaded from the controller, or device.dev")
    ap.add_argument("--json", metavar="OUT", help="write the full model (labels included) to this file")
    a = ap.parse_args(argv)
    with open(a.file, "rb") as f:
        model = parse(f.read())
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(model, f, ensure_ascii=False, indent=1)
    json.dump(summary(model), sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()

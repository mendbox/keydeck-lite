# SPDX-License-Identifier: GPL-3.0-or-later
"""Folders, ticks and search. Stored on the Key datablock, because Blender's
shape keys cannot hold custom properties themselves. Same in both editions."""
import bpy


class KeyDeckFolder(bpy.types.PropertyGroup):
    pass  # name only


class KeyDeckItem(bpy.types.PropertyGroup):
    # name = shape key name
    folder: bpy.props.StringProperty()
    ticked: bpy.props.BoolProperty()
    index: bpy.props.IntProperty()


class KeyDeckData(bpy.types.PropertyGroup):
    folders: bpy.props.CollectionProperty(type=KeyDeckFolder)
    items: bpy.props.CollectionProperty(type=KeyDeckItem)
    snapshot: bpy.props.StringProperty()  # key names at the last sync
    view: bpy.props.EnumProperty(items=[("ALL", "All", ""), ("UNSORTED", "Unsorted", ""),
                                        ("FOLDER", "Folder", "")])
    view_folder: bpy.props.StringProperty()
    search: bpy.props.StringProperty(
        name="Search", options={"TEXTEDIT_UPDATE"},
        description="Show keys whose name contains all these words")
    last_tick: bpy.props.StringProperty()


def keys_text(n):
    return f"{n} key" if n == 1 else f"{n} keys"


def names_of(key):
    return [kb.name for kb in key.key_blocks]


def resolve(key):
    """{key name: item}. Read only, so panels may call it. A key renamed with
    Blender's own list keeps its item: same position, name not seen before."""
    data = key.keydeck
    names = names_of(key)
    present = set(names)
    found = {item.name: item for item in data.items if item.name in present}
    seen = set(data.snapshot.split("\n"))
    if len(names) == len(data.snapshot.split("\n")):
        for item in data.items:
            if item.name not in present and item.index < len(names):
                name = names[item.index]
                if name not in seen and name not in found:
                    found[name] = item
    return found


def sync(key):
    """Write what resolve() sees and drop items of deleted keys. Returns {name: item}."""
    data = key.keydeck
    for name, item in resolve(key).items():
        if item.name != name:
            item.name = name
    names = names_of(key)
    position = {name: i for i, name in enumerate(names)}
    for i in reversed(range(len(data.items))):
        if data.items[i].name not in position:
            data.items.remove(i)
    for item in data.items:
        item.index = position[item.name]
    data.snapshot = "\n".join(names)
    return {item.name: item for item in data.items}


@bpy.app.handlers.persistent
def watch():
    """Timer: follow each native rename, add, delete or move on its own, before
    the next one makes it impossible to tell which key an item belongs to."""
    for key in bpy.data.shape_keys:
        deck = key.keydeck
        if deck.items and not key.library and "\n".join(names_of(key)) != deck.snapshot:
            sync(key)
    return 0.3


def item_for(key, name):
    item = key.keydeck.items.get(name)
    if item is None:
        item = key.keydeck.items.add()
        item.name = name
        item.index = key.key_blocks.find(name)
    return item


def add_folder(key, name):
    if name and name not in key.keydeck.folders:
        key.keydeck.folders.add().name = name


def visible(key):
    """Names that the current folder view and search show, in list order."""
    data = key.keydeck
    items = resolve(key)
    words = data.search.lower().split()
    basis = key.reference_key.name
    out = []
    for name in names_of(key):
        if data.view != "ALL":
            folder = items[name].folder if name in items else ""
            if name == basis or folder != (data.view_folder if data.view == "FOLDER" else ""):
                continue
        low = name.lower()
        if all(w in low for w in words):
            out.append(name)
    return out


def ticked(key):
    basis = key.reference_key.name
    items = resolve(key)
    return [n for n in names_of(key) if n != basis and n in items and items[n].ticked]


def targets(ob):
    """Ticked keys, or the active key when nothing is ticked. Never the Basis."""
    key = ob.data.shape_keys
    names = ticked(key)
    active = ob.active_shape_key
    if not names and active and active != key.reference_key:
        names = [active.name]
    return names


classes = (KeyDeckFolder, KeyDeckItem, KeyDeckData)

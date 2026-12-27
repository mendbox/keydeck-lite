# SPDX-License-Identifier: GPL-3.0-or-later
"""Operators of the free edition: ticks and folders."""
import collections
import re

import bpy

from . import data


def key_of(context):
    ob = context.active_object
    if ob is None or ob.type != "MESH" or ob.data.shape_keys is None:
        return None
    key = ob.data.shape_keys
    blocked = key.library or ob.data.library or ob.data.override_library
    return None if blocked else key


class _Keys:
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return key_of(context) is not None


class KEYDECK_OT_tick(_Keys, bpy.types.Operator):
    bl_idname = "keydeck.tick"
    bl_label = "Tick Shape Key"
    bl_description = "Tick for batch actions. Shift-click ticks a range"
    bl_options = {"INTERNAL"}  # no undo step per tick

    key_name: bpy.props.StringProperty()
    extend: bpy.props.BoolProperty(options={"SKIP_SAVE"})

    def invoke(self, context, event):
        self.extend = event.shift
        return self.execute(context)

    def execute(self, context):
        key = key_of(context)
        if self.key_name not in key.key_blocks:
            return {"CANCELLED"}
        data.sync(key)
        state = not data.item_for(key, self.key_name).ticked
        names = [self.key_name]
        shown = data.visible(key)
        last = key.keydeck.last_tick
        if self.extend and last in shown and self.key_name in shown:
            a, b = sorted((shown.index(last), shown.index(self.key_name)))
            names, state = shown[a:b + 1], True
        for name in names:
            if name != key.reference_key.name:
                data.item_for(key, name).ticked = state
        key.keydeck.last_tick = self.key_name
        return {"FINISHED"}


class KEYDECK_OT_tick_all(_Keys, bpy.types.Operator):
    bl_idname = "keydeck.tick_all"
    bl_label = "Tick Shape Keys"
    bl_options = {"UNDO"}  # no redo box in the viewport
    bl_description = "Tick or invert the keys that the list shows now. None clears every tick"

    mode: bpy.props.EnumProperty(items=[("ALL", "All", ""), ("NONE", "None", ""),
                                        ("INVERT", "Invert", "")])

    def execute(self, context):
        key = key_of(context)
        items = data.sync(key)
        if self.mode == "NONE":  # also clears ticks on hidden keys
            for item in items.values():
                item.ticked = False
            return {"FINISHED"}
        for name in data.visible(key):
            if name != key.reference_key.name:
                item = data.item_for(key, name)
                item.ticked = True if self.mode == "ALL" else not item.ticked
        return {"FINISHED"}


class KEYDECK_OT_view(_Keys, bpy.types.Operator):
    bl_idname = "keydeck.view"
    bl_label = "Show Folder"
    bl_options = {"INTERNAL"}

    view: bpy.props.StringProperty(default="ALL")
    folder: bpy.props.StringProperty()

    def execute(self, context):
        deck = key_of(context).keydeck
        deck.view, deck.view_folder = self.view, self.folder
        return {"FINISHED"}


def move(key, names, folder):
    for name in names:
        data.item_for(key, name).folder = folder


class KEYDECK_OT_move(_Keys, bpy.types.Operator):
    bl_idname = "keydeck.move"
    bl_label = "Move to Folder"
    bl_description = "Move the ticked keys (or the active key) to this folder"

    folder: bpy.props.StringProperty()

    def execute(self, context):
        key = key_of(context)
        data.sync(key)
        names = data.targets(context.active_object)
        data.add_folder(key, self.folder)
        move(key, names, self.folder)
        self.report({"INFO"}, f"{data.keys_text(len(names))} moved")
        return {"FINISHED"}


class KEYDECK_OT_folder_new(_Keys, bpy.types.Operator):
    bl_idname = "keydeck.folder_new"
    bl_label = "New Folder"
    bl_description = "Make a folder. Ticked keys go into it"

    name: bpy.props.StringProperty(name="Name", default="Folder")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        key = key_of(context)
        name = self.name.strip()
        if not name:
            return {"CANCELLED"}
        data.sync(key)
        data.add_folder(key, name)
        move(key, data.ticked(key), name)
        return {"FINISHED"}


class _Folder(_Keys):
    """Acts on the folder that the list shows."""

    @classmethod
    def poll(cls, context):
        key = key_of(context)
        return key is not None and key.keydeck.view == "FOLDER" and key.keydeck.view_folder in key.keydeck.folders


class KEYDECK_OT_folder_rename(_Folder, bpy.types.Operator):
    bl_idname = "keydeck.folder_rename"
    bl_label = "Rename Folder"

    name: bpy.props.StringProperty(name="Name")

    def invoke(self, context, event):
        self.name = key_of(context).keydeck.view_folder
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        key = key_of(context)
        deck = key.keydeck
        old, new = deck.view_folder, self.name.strip()
        if not new or (new != old and new in deck.folders):
            self.report({"ERROR"}, "The name is empty or already used")
            return {"CANCELLED"}
        for item in data.sync(key).values():
            if item.folder == old:
                item.folder = new
        deck.folders[old].name = new
        deck.view_folder = new
        return {"FINISHED"}


class KEYDECK_OT_folder_delete(_Folder, bpy.types.Operator):
    bl_idname = "keydeck.folder_delete"
    bl_label = "Delete Folder"
    bl_description = "Delete the folder. Its keys stay and become unsorted"

    def execute(self, context):
        key = key_of(context)
        deck = key.keydeck
        old = deck.view_folder
        for item in data.sync(key).values():
            if item.folder == old:
                item.folder = ""
        deck.folders.remove(deck.folders.find(old))
        deck.view = "ALL"
        return {"FINISHED"}


def prefix_of(name):
    """'vrc.v_aa' -> 'vrc', 'browDownLeft' -> 'brow', 'Mouth_Open' -> 'Mouth'."""
    m = re.match(r"[A-Z]?[a-z]+(?=[A-Z])|[^._ -]+(?=[._ -])", name)
    return m.group(0) if m and len(m.group(0)) > 1 else ""


def prefix_groups(names):
    """{folder name: keys}. A long start that a whole family shares (Face.M_F00_000_00_Fcl_ on
    VRoid avatars) says nothing, so the words after it decide, if that gives two folders or more."""
    def group(short):
        groups = collections.defaultdict(list)
        for name, rest in short.items():
            groups[prefix_of(rest)].append(name)
        return groups

    def split(name):
        return re.split(r"[._ -]+", name, maxsplit=1)

    short = {name: name for name in names}
    families = collections.defaultdict(list)
    for name in names:
        if len(split(name)) > 1:
            families[split(name)[0]].append(name)
    for members in families.values():
        cut, words = {name: name for name in members}, 0
        while all(len(split(rest)) > 1 for rest in cut.values()) and len({split(r)[0] for r in cut.values()}) == 1:
            cut, words = {name: split(rest)[1] for name, rest in cut.items()}, words + 1
        # one shared word is an ordinary family (mouth_...), unless it is most of the keys
        if (words >= 2 or len(members) > 0.5 * len(names)) and \
                sum(1 for folder, keys in group(cut).items() if folder and len(keys) >= 3) >= 2:
            short.update(cut)
    return group(short)


class KEYDECK_OT_auto_folders(_Keys, bpy.types.Operator):
    bl_idname = "keydeck.auto_folders"
    bl_label = "Folders from Names"
    bl_description = "Put unsorted keys that start the same way into folders (vrc, eye, mouth ...)"

    def execute(self, context):
        key = key_of(context)
        items = data.sync(key)
        # group all keys, so a key added later joins its family; sorted keys stay where they are
        groups = prefix_groups([kb.name for kb in key.key_blocks if kb != key.reference_key])
        made = 0
        for folder, names in groups.items():
            big = len(names) >= 3
            names = [n for n in names if not (n in items and items[n].folder)]
            if folder and big and names:
                data.add_folder(key, folder)
                move(key, names, folder)
                made += 1
        self.report({"INFO"}, f"{made} folders filled")
        return {"FINISHED"}


classes = (KEYDECK_OT_tick, KEYDECK_OT_tick_all, KEYDECK_OT_view, KEYDECK_OT_move,
           KEYDECK_OT_folder_new, KEYDECK_OT_folder_rename, KEYDECK_OT_folder_delete,
           KEYDECK_OT_auto_folders)

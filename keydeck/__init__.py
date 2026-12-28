# SPDX-License-Identifier: GPL-3.0-or-later
import collections
import os

import bpy

from . import data, feedback, ops

try:
    from . import full
except ImportError as e:
    if os.path.exists(os.path.join(os.path.dirname(__file__), "full.py")):
        raise  # a real error in the paid edition must not look like the free one
    full = None

if full is None and os.path.exists(os.path.join(os.path.dirname(__file__), "upsell.py")):
    from . import upsell
else:
    upsell = None  # paid edition, or the free zip for stores that forbid advertising

FULL_FEATURES = (
    ("rename", "Batch Rename", "Rename many keys at once, with VRChat presets", "SORTALPHA"),
    ("mirror", "Mirror Left/Right", "Make the other side of a key", "MOD_MIRROR"),
    ("split", "Split into L and R", "Cut one key into a left and a right key", "MOD_EDGESPLIT"),
    ("transfer", "Transfer Keys", "Copy keys to a mesh with the same topology", "UV_SYNC_SELECT"),
)


class KEYDECK_UL_keys(bpy.types.UIList):
    def draw_item(self, context, layout, key, kb, icon, active_data, active_propname):
        row = layout.row(align=True)
        if kb == key.reference_key:
            row.label(text=kb.name, icon="BLANK1")
            return
        item = key.keydeck.items.get(kb.name)
        row.operator("keydeck.tick", text="", emboss=False,
                     icon="CHECKBOX_HLT" if item and item.ticked else "CHECKBOX_DEHLT").key_name = kb.name
        split = row.split(factor=0.6, align=True)
        split.prop(kb, "name", text="", emboss=False)
        value = split.row(align=True)
        value.prop(kb, "value", text="")
        value.prop(kb, "mute", text="", emboss=False,
                   icon="HIDE_ON" if kb.mute else "HIDE_OFF")

    def filter_items(self, context, key, propname):
        shown = set(data.visible(key))
        return [self.bitflag_filter_item if kb.name in shown else 0 for kb in key.key_blocks], []


class KEYDECK_MT_view(bpy.types.Menu):
    bl_label = "Folders"

    def draw(self, context):
        key = ops.key_of(context)
        deck = key.keydeck
        counts = collections.Counter(item.folder for item in data.resolve(key).values())
        layout = self.layout
        layout.operator("keydeck.view", text="All").view = "ALL"
        layout.operator("keydeck.view", text="Unsorted").view = "UNSORTED"
        layout.separator()
        for folder in deck.folders:
            op = layout.operator("keydeck.view", text=f"{folder.name}  ({counts[folder.name]})", icon="FILE_FOLDER")
            op.view, op.folder = "FOLDER", folder.name


class KEYDECK_MT_move(bpy.types.Menu):
    bl_label = "Move to Folder"

    def draw(self, context):
        layout = self.layout
        layout.operator("keydeck.move", text="Unsorted").folder = ""
        for folder in ops.key_of(context).keydeck.folders:
            layout.operator("keydeck.move", text=folder.name, icon="FILE_FOLDER").folder = folder.name


class KEYDECK_PT_panel(bpy.types.Panel):
    bl_label = "KeyDeck"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "KeyDeck"

    @feedback.below
    def draw(self, context):
        layout = self.layout
        key = ops.key_of(context)
        if key is None:
            ob = context.active_object
            target = bool(ob and ob.type == "MESH" and ob.data.shape_keys is None)
            source = target and any(o != ob and o.type == "MESH" and o.data.shape_keys and o.data.shape_keys.use_relative
                                    for o in context.selected_objects)
            layout.label(text="This mesh has no shape keys yet" if source
                         else "Select a mesh with shape keys", icon="INFO")
            if target:
                full_buttons(layout, FULL_FEATURES[-1:])  # copy keys onto this mesh
            return
        deck = key.keydeck
        row = layout.row(align=True)
        title = {"ALL": "All", "UNSORTED": "Unsorted"}.get(deck.view, deck.view_folder)
        row.menu("KEYDECK_MT_view", text=title, icon="FILE_FOLDER")
        row.operator("keydeck.folder_new", text="", icon="NEWFOLDER")
        row.operator("keydeck.folder_rename", text="", icon="GREASEPENCIL")
        row.operator("keydeck.folder_delete", text="", icon="TRASH")
        row.operator("keydeck.auto_folders", text="", icon="OUTLINER")
        layout.prop(deck, "search", text="", icon="VIEWZOOM")
        layout.template_list("KEYDECK_UL_keys", "", key, "key_blocks",
                             context.active_object, "active_shape_key_index", rows=12)
        row = layout.row(align=True)
        for mode, text in (("ALL", "All"), ("NONE", "None"), ("INVERT", "Invert")):
            row.operator("keydeck.tick_all", text=text).mode = mode
        names = data.ticked(key)
        hidden = len(set(names) - set(data.visible(key)))
        text = f"{len(names)} ticked" + (f" ({hidden} hidden by the filter)" if hidden else "")
        layout.label(text=text if names else "Nothing ticked: actions use the active key")
        layout.menu("KEYDECK_MT_move", icon="FILE_FOLDER")
        full_buttons(layout, FULL_FEATURES)


def full_buttons(layout, features):
    if full is None:
        if upsell is None:
            return
        upsell.draw_locked(layout, "Full version of KeyDeck", "LOCKED", [text for _op, text, _about, _icon in features])
        upsell.draw_full(layout)
        return
    col = layout.column(align=True)
    for op, text, _about, icon in features:
        col.operator(f"keydeck.{op}", text=text, icon=icon)


classes = data.classes + ops.classes + (full.classes if full else upsell.classes if upsell else ()) + (
    KEYDECK_UL_keys, KEYDECK_MT_view, KEYDECK_MT_move, KEYDECK_PT_panel)


def register():
    if hasattr(bpy.types, "KEYDECK_PT_panel"):
        raise RuntimeError("KeyDeck and KeyDeck Lite cannot both be enabled. Disable one of them")
    done = []
    try:
        for c in classes:
            bpy.utils.register_class(c)
            done.append(c)
    except Exception:
        for c in reversed(done):
            bpy.utils.unregister_class(c)
        raise
    bpy.types.Key.keydeck = bpy.props.PointerProperty(type=data.KeyDeckData)
    bpy.app.timers.register(data.watch, first_interval=0.3, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(data.watch):
        bpy.app.timers.unregister(data.watch)
    del bpy.types.Key.keydeck
    for c in reversed(classes):
        bpy.utils.unregister_class(c)

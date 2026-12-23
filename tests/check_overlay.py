"""Exercise add-in event flow against mocks restricted to Fusion's Python API definitions."""

import os
from pathlib import Path
import sys
from unittest.mock import create_autospec

defs = os.getenv("FUSION_API_DEFS")
if not defs:
    defs = Path(os.environ['APPDATA']) / 'Autodesk/Autodesk Fusion 360/API/Python/defs'
sys.path.insert(0, str(defs))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'BRepEdges'))
import adsk.core as c
import adsk.fusion as f
import BRepEdges as addon


def obj(cls, **fields):
    return create_autospec(cls, instance=True, spec_set=True, **fields)


def scene():
    groups = []
    collection = obj(f.CustomGraphicsGroups)

    def add():
        group = obj(f.CustomGraphicsGroup, isValid=True, id='')
        group.addCurve.side_effect = lambda curve: obj(f.CustomGraphicsCurve) if curve else None

        def delete():
            groups.remove(group)
            group.isValid = False
            return True

        group.deleteMe.side_effect = delete
        groups.append(group)
        return group

    collection.add.side_effect = add
    collection.add().id = 'unrelated'
    root = obj(f.Component, isValid=True, bRepBodies=[], allOccurrences=[],
               customGraphicsGroups=collection)
    return obj(f.Design, rootComponent=root), groups


def body(label, visible=True):
    edge = obj(f.BRepEdge, isDegenerate=False, geometry=label)
    return obj(f.BRepBody, name=label, edges=[edge], isValid=True,
               isVisible=visible, revisionId='r1')


def main():
    ui = obj(c.UserInterface)
    view = obj(c.Viewport, visualStyle=2)
    design, groups = scene()
    root = design.rootComponent
    app = obj(c.Application, userInterface=ui, activeViewport=view, activeProduct=design)
    c.Application.get = lambda: app
    f.Design.cast = lambda x: x
    panel = obj(c.ToolbarPanel)
    ui.workspaces.itemById.return_value.toolbarPanels.itemById.return_value = panel
    panel.controls.itemById.return_value = None
    ui.commandDefinitions.itemById.return_value = None
    definition = obj(c.CommandDefinition)
    ui.commandDefinitions.addButtonDefinition.return_value = definition
    event = obj(c.CustomEvent)
    app.registerCustomEvent.return_value = event
    app.fireCustomEvent.return_value = True
    addon.run(None)
    ui.messageBox.assert_not_called()
    cmd = obj(c.Command)
    definition.commandCreated.add.call_args.args[0].notify(obj(c.CommandCreatedEventArgs, command=cmd))
    toggle = cmd.execute.add.call_args.args[0]
    ended = ui.commandTerminated.add.call_args.args[0]
    activated = app.documentActivated.add.call_args.args[0]
    refresh = event.add.call_args.args[0]

    def finish(name='Extrude'):
        ended.notify(obj(c.ApplicationCommandEventArgs, commandId=name))

    def idle():
        assert addon._pending
        refresh.notify(None)
        assert not addon._pending

    finish()
    app.fireCustomEvent.assert_not_called()
    toggle.notify(None)
    finish(addon._ID)
    assert not addon._pending and view.visualStyle == 0 and len(groups) == 1
    # The new solid becomes available after commandTerminated, before idle.
    finish()
    finish()
    app.fireCustomEvent.assert_called_once_with(addon._EVENT_ID)
    first = body('one')
    root.bRepBodies.extend([first, body('hidden', False)])
    idle()
    assert len(groups) == 2
    original = groups[1]
    original.addCurve.assert_called_once_with('one')
    assert not original.isSelectable and not original.isChildrenSelectable
    second = body('two')
    root.bRepBodies.append(second)
    finish()
    idle()
    assert len(groups) == 3 and groups[1] is original
    groups[2].addCurve.assert_called_once_with('two')
    view.refresh.reset_mock()
    finish('Orbit')
    idle()
    view.refresh.assert_not_called()
    print('PASS mesh only -> first and second solids, coalescing, unchanged bodies')

    first.revisionId = 'r2'
    finish('Fillet')
    idle()
    assert not original.isValid and len(groups) == 3
    root.bRepBodies.pop()
    finish('Undo')
    idle()
    assert len(groups) == 2
    root.bRepBodies.append(second)
    finish('Redo')
    idle()
    assert len(groups) == 3
    first.isVisible = second.isVisible = False
    finish('Hide')
    idle()
    assert len(groups) == 1
    second.isVisible = True
    finish()
    idle()
    assert len(groups) == 2
    print('PASS modification, undo/redo, zero visible bodies and reappearance')

    proxy = body('proxy')
    matrix = obj(c.Matrix3D)
    matrix.asArray.return_value = [1, 0]
    occ = obj(f.Occurrence, isVisible=True, bRepBodies=[proxy], transform2=matrix)
    root.allOccurrences.extend([occ, obj(f.Occurrence, isVisible=False)])
    finish()
    idle()
    before_move = groups[-1]
    before_move.addCurve.assert_called_once_with('proxy')
    matrix.asArray.return_value = [1, 1]
    finish('Move')
    idle()
    assert not before_move.isValid and len(groups) == 3
    print('PASS visible and hidden occurrences, component movement')

    finish()
    other, other_groups = scene()
    app.activeProduct = other
    other.rootComponent.bRepBodies.append(body('other'))
    idle()
    assert len(other_groups) == 1
    toggle.notify(None)
    assert len(other_groups) == 2
    app.activeProduct = design
    root.bRepBodies.append(body('third'))
    activated.notify(None)
    idle()
    assert len(groups) == 4
    finish()
    toggle.notify(None)
    idle()
    assert len(groups) == 1 and groups[0].id == 'unrelated'
    print('PASS document switches, pending callback after toggle off')

    app.activeProduct = other
    finish()
    addon.stop(None)
    refresh.notify(None)
    ui.commandTerminated.remove.assert_called_once_with(ended)
    app.documentActivated.remove.assert_called_once_with(activated)
    app.unregisterCustomEvent.assert_called_once_with(addon._EVENT_ID)
    event.remove.assert_called_once_with(refresh)
    assert not addon._overlays and not addon._handlers and not addon._subscriptions
    assert len(other_groups) == 1 and other_groups[0].id == 'unrelated'
    ui.messageBox.assert_not_called()
    app.log.assert_not_called()
    print('PASS Stop removes handlers and only owned graphics')


if __name__ == '__main__':
    main()

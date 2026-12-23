"""BRep edge overlay for Autodesk Fusion. Refresh after commands on the UI thread."""

from typing import NamedTuple
import os
import traceback

import adsk.core
import adsk.fusion

# Visual settings. Stop and run the add-in again after editing these values.
LINE_WIDTH_PX = 1.5
LINE_RGB = (22, 29, 38)
DEPTH_PRIORITY = 1

_NAME = 'BRep Edges'
_ID = 'BRepEdges_b09c94b2_Toggle'
_GROUP_ID = _ID + '_Graphics'
_EVENT_ID = _ID + '_Refresh'
_handlers = []
_subscriptions = []
_overlays = []
_refresh_event = None
_pending = False


def _visible_bodies(root):
    # The slot is just a lookup hint. A changed order or a replacement in the
    # same slot must still pass the body identity, revision and placement checks.
    for i, body in enumerate(root.bRepBodies):
        if body.isVisible:
            yield (-1, i), body, ()
    # These proxies already use root coordinates. The matrix is only a cache key.
    for j, occurrence in enumerate(root.allOccurrences):
        if not occurrence.isVisible:
            continue
        placement = tuple(occurrence.transform2.asArray())
        for i, body in enumerate(occurrence.bRepBodies):
            if body.isVisible:
                yield (j, i), body, placement


def _draw_edge(group, edge):
    """Use native curves for zoom-dependent quality. Stroke only on failure."""
    try:
        graphic = group.addCurve(edge.geometry)
    except (RuntimeError, ValueError, TypeError):
        graphic = None
    if graphic is None:
        evaluator = edge.evaluator
        ok, lo, hi = evaluator.getParameterExtents()
        if not ok:
            raise ValueError('Missing edge bounds')
        # Fusion uses cm. A chord error of 0.0005 cm equals 0.005 mm.
        ok, points = evaluator.getStrokes(lo, hi, 0.0005)
        if not ok or len(points) < 2:
            raise ValueError('Cannot sample edge')
        xyz = [v for p in points for v in (p.x, p.y, p.z)]
        coords = adsk.fusion.CustomGraphicsCoordinates.create(xyz)
        graphic = group.addLines(coords, [], True)
    if graphic is None:
        raise RuntimeError('Cannot create graphics')
    graphic.weight = LINE_WIDTH_PX
    graphic.depthPriority = DEPTH_PRIORITY
    graphic.isSelectable = False


class _Drawing(NamedTuple):
    body: adsk.fusion.BRepBody
    revision: str
    placement: tuple
    group: adsk.fusion.CustomGraphicsGroup

    def matches(self, body, revision, placement):
        return (self.group.isValid and self.body.isValid and self.body == body
                and self.revision == revision and self.placement == placement)

    def remove(self):
        if self.group.isValid and not self.group.deleteMe():
            raise RuntimeError('Fusion не смог удалить линии BRep Edges.')


def _draw_body(app, root, body, revision, placement):
    group = root.customGraphicsGroups.add()
    if group is None:
        raise RuntimeError('Fusion не смог создать группу Custom Graphics.')
    try:
        group.id = _GROUP_ID
        group.name = _NAME
        group.isVisible = False
        group.isChildrenSelectable = False
        group.isSelectable = False
        color = adsk.core.Color.create(*LINE_RGB, 255)
        group.color = adsk.fusion.CustomGraphicsSolidColorEffect.create(color)
        skipped = 0
        for edge in body.edges:
            try:
                if not edge.isDegenerate:
                    _draw_edge(group, edge)
            except (RuntimeError, ValueError, TypeError) as error:
                if skipped < 3:
                    app.log(f'{_NAME} / {body.name}: {error}')
                skipped += 1
        group.isVisible = True
        return _Drawing(body, revision, placement, group), skipped
    except Exception:
        if group.isValid:
            group.deleteMe()
        raise


class _Overlay:
    """Keep the enabled state even when the last body is hidden or undone."""

    def __init__(self, root):
        self.root = root
        self.drawings = {}

    def clear(self):
        for key in list(self.drawings):
            self.drawings[key].remove()
            del self.drawings[key]

    def sync(self, app):
        visible = set()
        changed = False
        skipped = 0
        for key, body, placement in _visible_bodies(self.root):
            visible.add(key)
            old = self.drawings.get(key)
            revision = body.revisionId
            if old and old.matches(body, revision, placement):
                continue
            new, errors = _draw_body(app, self.root, body, revision, placement)
            if old:
                try:
                    old.remove()
                except Exception:
                    new.remove()
                    raise
            self.drawings[key] = new
            skipped += errors
            changed = True
        for key in self.drawings.keys() - visible:
            self.drawings[key].remove()
            del self.drawings[key]
            changed = True
        if changed:
            app.activeViewport.refresh()
        return skipped


def _find_overlay(root):
    _overlays[:] = [o for o in _overlays if o.root.isValid]
    return next((o for o in _overlays if o.root == root), None)


def _toggle(app):
    design = adsk.fusion.Design.cast(app.activeProduct)
    if not design:
        return 'Открой модель в рабочей области Design.'
    root = design.rootComponent
    overlay = _find_overlay(root)
    if overlay:
        overlay.clear()
        _overlays.remove(overlay)
        app.activeViewport.refresh()
        return None

    overlay = _Overlay(root)
    try:
        skipped = overlay.sync(app)
        app.activeViewport.visualStyle = adsk.core.VisualStyles.ShadedVisualStyle
    except Exception:
        overlay.clear()
        raise
    _overlays.append(overlay)
    if skipped:
        return f'Пропущено рёбер — {skipped}. Подробности в Text Commands.'
    return None


def _queue_refresh():
    # Wait for Fusion to commit the operation. Several notifications can share
    # one idle callback. Never keep a command's transient bodies in the queue.
    global _pending
    if _refresh_event is None or _pending or not _overlays:
        return
    app = adsk.core.Application.get()
    try:
        _pending = app.fireCustomEvent(_EVENT_ID)
        if not _pending:
            app.log(f'{_NAME}: failed to queue refresh')
    except Exception:
        app.log(traceback.format_exc())


class _CommandEnded(adsk.core.ApplicationCommandEventHandler):
    def notify(self, args):
        if args.commandId != _ID:
            _queue_refresh()


class _Activated(adsk.core.DocumentEventHandler):
    def notify(self, args):
        _queue_refresh()


class _Refresh(adsk.core.CustomEventHandler):
    def notify(self, args):
        global _pending
        _pending = False
        if _refresh_event is None or not _overlays:
            return
        app = adsk.core.Application.get()
        try:
            # Recheck the active document and toggle state after the queue drains.
            product = app.activeProduct
            design = adsk.fusion.Design.cast(product) if product else None
            if design:
                overlay = _find_overlay(design.rootComponent)
                if overlay:
                    overlay.sync(app)
        except Exception:
            # An automatic refresh must never interrupt an unrelated command.
            app.log(traceback.format_exc())


def _listen(event, handler):
    if not event.add(handler):
        raise RuntimeError('Could not register Fusion event handler.')
    _subscriptions.append((event, handler))


def _disconnect(app):
    global _refresh_event, _pending
    _pending = False
    while _subscriptions:
        event, handler = _subscriptions.pop()
        try:
            event.remove(handler)
        except RuntimeError:
            app.log(traceback.format_exc())
    if _refresh_event is not None:
        _refresh_event = None
        app.unregisterCustomEvent(_EVENT_ID)


class _Execute(adsk.core.CommandEventHandler):
    def notify(self, args):
        app = adsk.core.Application.get()
        try:
            message = _toggle(app)
            if message:
                app.userInterface.messageBox(message, _NAME)
        except Exception:
            app.userInterface.messageBox(traceback.format_exc(), _NAME)


class _Created(adsk.core.CommandCreatedEventHandler):
    def __init__(self, execute):
        super().__init__()
        self._execute = execute

    def notify(self, args):
        try:
            args.command.execute.add(self._execute)
        except Exception:
            adsk.core.Application.get().userInterface.messageBox(
                traceback.format_exc(), _NAME)


def _panel(ui):
    workspace = ui.workspaces.itemById('FusionSolidEnvironment')
    if workspace:
        return workspace.toolbarPanels.itemById('SolidScriptsAddinsPanel')
    return None


def _remove_ui(ui):
    panel = _panel(ui)
    control = panel.controls.itemById(_ID) if panel else None
    if control:
        control.deleteMe()
    definition = ui.commandDefinitions.itemById(_ID)
    if definition:
        definition.deleteMe()
    _handlers.clear()


def run(context):
    global _refresh_event
    app = adsk.core.Application.get()
    ui = app.userInterface
    try:
        _disconnect(app)
        _remove_ui(ui)
        panel = _panel(ui)
        if not panel:
            raise RuntimeError('Панель Add-Ins недоступна. Открой Design и запусти аддон снова.')
        resources = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'resources', '')
        definition = ui.commandDefinitions.addButtonDefinition(
            _ID, _NAME,
            'Показать рёбра видимых тел в Shaded или убрать линии. Сетка Mesh остаётся скрытой.',
            resources)
        execute = _Execute()
        created = _Created(execute)
        _handlers.extend((created, execute))
        definition.commandCreated.add(created)
        control = panel.controls.addCommand(definition)
        control.isPromotedByDefault = True
        control.isPromoted = True
        _refresh_event = app.registerCustomEvent(_EVENT_ID)
        if _refresh_event is None:
            raise RuntimeError('Could not register BRep Edges refresh event.')
        _listen(_refresh_event, _Refresh())
        _listen(ui.commandTerminated, _CommandEnded())
        _listen(app.documentActivated, _Activated())
    except Exception:
        _disconnect(app)
        ui.messageBox(traceback.format_exc(), _NAME)
        _remove_ui(ui)


def stop(context):
    app = adsk.core.Application.get()
    _disconnect(app)
    for overlay in _overlays:
        try:
            if overlay.root.isValid:
                overlay.clear()
        except RuntimeError:
            app.log(traceback.format_exc())
    _overlays.clear()
    try:
        _remove_ui(app.userInterface)
        if app.activeViewport:
            app.activeViewport.refresh()
    except Exception:
        app.log(traceback.format_exc())

"""Manual BRep edge overlay for Autodesk Fusion. No model-change handlers."""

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
_handlers = []
_groups = []


def _visible_bodies(root):
    for body in root.bRepBodies:
        if body.isVisible:
            yield body
    # allOccurrences and occurrence.bRepBodies return proxies relative to root.
    # Do not transform these edges again, even for nested component instances.
    for occurrence in root.allOccurrences:
        if occurrence.isVisible:
            for body in occurrence.bRepBodies:
                if body.isVisible:
                    yield body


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


def _remove_overlay(root):
    groups = root.customGraphicsGroups
    removed = False
    for i in range(groups.count - 1, -1, -1):
        group = groups.item(i)
        if group.id == _GROUP_ID:
            if not group.deleteMe():
                raise RuntimeError('Fusion не смог удалить линии BRep Edges.')
            removed = True
    return removed


def _toggle(app):
    design = adsk.fusion.Design.cast(app.activeProduct)
    if not design:
        return 'Открой модель в рабочей области Design.'
    root = design.rootComponent
    viewport = app.activeViewport
    if _remove_overlay(root):
        viewport.refresh()
        return None

    bodies = list(_visible_bodies(root))
    if not bodies:
        return 'Нет видимых BRep-тел. Включи видимость Solid или Surface в Browser.'

    group = root.customGraphicsGroups.add()
    if group is None:
        raise RuntimeError('Fusion не смог создать группу Custom Graphics.')
    keep = False
    drawn = skipped = 0
    try:
        group.id = _GROUP_ID
        group.name = _NAME
        group.isVisible = False
        group.isChildrenSelectable = False
        group.isSelectable = False
        color = adsk.core.Color.create(*LINE_RGB, 255)
        group.color = adsk.fusion.CustomGraphicsSolidColorEffect.create(color)
        for body in bodies:
            for edge in body.edges:
                try:
                    if edge.isDegenerate:
                        continue
                    _draw_edge(group, edge)
                    drawn += 1
                except (RuntimeError, ValueError, TypeError) as error:
                    if skipped < 3:
                        app.log(f'{_NAME} / {body.name}: {error}')
                    skipped += 1
        if not drawn:
            return ('Нет рёбер, которые можно отобразить. '
                    f'Ошибок отрисовки — {skipped}.')
        viewport.visualStyle = adsk.core.VisualStyles.ShadedVisualStyle
        group.isVisible = True
        viewport.refresh()
        _groups[:] = [g for g in _groups if g.isValid]
        _groups.append(group)
        keep = True
    finally:
        if not keep and group.isValid:
            group.deleteMe()
    if skipped:
        return (f'Отрисовано рёбер — {drawn}. Пропущено из-за ошибок — {skipped}.\n'
                'Подробности в Text Commands.')
    return None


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
    ui = adsk.core.Application.get().userInterface
    try:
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
    except Exception:
        ui.messageBox(traceback.format_exc(), _NAME)
        _remove_ui(ui)


def stop(context):
    app = adsk.core.Application.get()
    for group in _groups:
        try:
            if group.isValid and group.id == _GROUP_ID:
                group.deleteMe()
        except RuntimeError:
            app.log(traceback.format_exc())
    _groups.clear()
    try:
        _remove_ui(app.userInterface)
        if app.activeViewport:
            app.activeViewport.refresh()
    except Exception:
        app.log(traceback.format_exc())

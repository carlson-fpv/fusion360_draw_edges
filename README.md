# fusion360_draw_edges
Add-on for fusion 360 which draws BREP edges even when "shaded" visual style is enabled. Suitable for reviewing BREPs and mesh simultaneously in one scene.

![Before and after enabling BRep Edges in Fusion’s Shaded view. The plate edges become visible while the scan stays shaded.](./docs/before-after.jpg)

## Installation

1. On GitHub, select **Code → Download ZIP** and extract the archive to a permanent location. You can also clone the repository.
2. Open a design in Autodesk Fusion and press **Shift + S** to open **Scripts and Add-Ins**.
3. Click **+** and choose **Script or add-in from device**.
4. Select the [`BRepEdges`](./BRepEdges) folder inside the repository. It should contain both `BRepEdges.manifest` and `BRepEdges.py`.
5. Select **BRepEdges** in the add-ins list and click **Run**. Optionally, enable **Run on Startup** to load the add-in whenever Fusion starts.

Fusion links to the folder you selected. If you move it, repeat steps 2–5 to link the new location.

## Show or hide BRep edges

In the **Design** workspace, make the mesh and the BRep bodies visible. Press **S**, search for **BRep Edges**, and run the command. Fusion switches to **Shaded** and draws the edges of visible solids and surfaces while keeping the mesh triangles hidden.

Run **BRep Edges** again to hide the outlines. The view stays in **Shaded** mode. If you edit a body, move a component, or change visibility, toggle the outlines off and back on to refresh them.

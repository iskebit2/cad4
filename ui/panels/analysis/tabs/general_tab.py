# ui/panels/analysis/tabs/general_tab.py
from __future__ import annotations

from imgui_bundle import imgui

from analysis.state import AnalysisState


class GeneralTab:
    title = "Genel"
    default_open = True

    def __init__(self, state: AnalysisState) -> None:
        self.state = state

    def is_available(self) -> bool:
        return self.state.has_results

    def draw(self) -> None:
        r = self.state.bundle.result
        ndof = r.K.shape[0]
        imgui.text(f"Toplam DOF   : {ndof}")
        imgui.text(f"Mesnetli DOF : {len(r.fixed_dofs)}")
        imgui.text(
            f"Frame (eklendi/atlandı): "
            f"{r.stiffness.frame_count} / {len(r.stiffness.skipped)}"
        )
        imgui.text(
            f"Area: {getattr(r.stiffness, 'area_count', 0)} | "
            f"Link: {getattr(r.stiffness, 'link_count', 0)} | "
            f"Spring Node: {getattr(r.stiffness, 'spring_node_count', 0)}"
        )

        if r.stiffness.skipped:
            imgui.separator()
            if imgui.tree_node(f"Atlanan elemanlar ({len(r.stiffness.skipped)})"):
                for item in r.stiffness.skipped[:50]:
                    if isinstance(item, (tuple, list)) and len(item) >= 2:
                        label, reason = item[0], item[1]
                    else:
                        label, reason = str(item), ""
                    imgui.text_colored(
                        imgui.ImVec4(0.9, 0.7, 0.4, 1.0),
                        f"  {label}: {reason}",
                    )
                if len(r.stiffness.skipped) > 50:
                    imgui.text(f"  ... ve {len(r.stiffness.skipped) - 50} tane daha")
                imgui.tree_pop()

        warns = list(r.warnings)
        if warns:
            imgui.separator()
            imgui.text_colored(imgui.ImVec4(0.9, 0.8, 0.4, 1.0), "Uyarılar:")
            for w in warns[:20]:
                imgui.text_colored(imgui.ImVec4(0.9, 0.75, 0.5, 1.0), f"  • {w}")
            if len(warns) > 20:
                imgui.text(f"  ... ve {len(warns) - 20} tane daha")
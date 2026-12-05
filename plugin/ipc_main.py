"""KiCad Current Density - IPC API plugin entry (KiCad 9.0+ / 10.x / 11).

KiCad launches this with KICAD_API_SOCKET / KICAD_API_TOKEN set; requires
"Enable KiCad API" in Preferences > Plugins.
"""
import os
import sys
import traceback

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, here)


def main():
    import wx
    app = wx.App(False)
    try:
        from kipy import KiCad
        from kicad_current_density import kicad_ipc
        from kicad_current_density.viewer import ViewerFrame
        from kicad_current_density.solver import Settings
        kicad = KiCad()
        board = kicad.get_board()
        snap = kicad_ipc.snapshot(board)
        nets = kicad_ipc.selected_nets(board)
        contacts = kicad_ipc.selection_contacts(board, snap, nets[0] if len(nets) == 1 else None)
        if contacts:
            contacts[0].current = 1.0
            for c in contacts[1:]:
                c.current = -1.0 / (len(contacts) - 1)
        try:
            ver = kicad.get_version()
        except Exception:
            ver = "?"
        fr = ViewerFrame(snap, contacts, nets[:1], Settings(), None, kicad_ipc.IpcHooks(board, snap),
                         title_suffix=f"  (KiCad {ver}, IPC API)")
        fr.Show()
    except Exception as ex:
        wx.MessageBox(f"{ex}\n\n{traceback.format_exc()}", "KiCad Current Density (IPC) - error", wx.ICON_ERROR)
        return 1
    app.MainLoop()
    return 0


if __name__ == "__main__":
    sys.exit(main())

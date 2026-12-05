"""Load a board as a BoardSnapshot from .kicad_pcb (needs pcbnew) or .json."""
from __future__ import annotations

from typing import Optional, Sequence, Tuple

from .geometry import BoardSnapshot


def load(path: str, nets: Optional[Sequence[str]] = None, refill: bool = False):
    """Return (snapshot, pcbnew_board_or_None)."""
    if path.endswith(".json"):
        s = BoardSnapshot.load(path)
        return (s.filter_nets(nets) if nets else s), None
    import pcbnew  # noqa: F401  (SWIG; KiCad 9/10)
    from . import kicad_swig
    board = pcbnew.LoadBoard(path)
    if board is None:
        raise RuntimeError(f"KiCad could not load '{path}' (unsupported/legacy file version or not a board). "
                           "Open and re-save it in the current KiCad first.")
    if refill:
        filler = pcbnew.ZONE_FILLER(board)
        filler.Fill(board.Zones())
    return kicad_swig.snapshot(board, nets), board

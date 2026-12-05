import math
from kicad_current_density.geometry import BoardSnapshot, Shape, Track, Via, Contact, Layer, rect_ring, circle_ring, default_layers


def plate(L=30.0, W=1.0, layer="F.Cu"):
    b = BoardSnapshot("t", default_layers(2), shapes=[Shape(layer, "N", [[rect_ring(0, -W / 2, L, W / 2)]])], nets=["N"])
    return b


def end_contacts(L, W, I=5.0, ext=2.0, layer="F.Cu"):
    return [Contact("A", I, [layer], polys={layer: [[rect_ring(-1, -W, ext, W)]]}),
            Contact("B", -I, [layer], polys={layer: [[rect_ring(L - ext, -W, L + 1, W)]]})]

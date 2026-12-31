from typing import Annotated

from gdsfactory import Component
from gdsfactory._gdsf import kernel
from pydantic.functional_serializers import PlainSerializer

RFMaterialSpec = dict[str, dict[str, float | int]]
CapacitanceDict = dict[tuple[str, str], float]
ScatteringDict = dict[tuple[str, str], float]
AnyRegion = Annotated[
    kernel.Region,
    PlainSerializer(lambda region: region.to_s(), when_used="json"),
]
GFComponent = Annotated[
    Component, PlainSerializer(lambda x: x.to_dict(), when_used="json")
]

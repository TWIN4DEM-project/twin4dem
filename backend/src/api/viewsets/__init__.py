from ._country import router as country_router
from ._institution import router as institution_router
from ._institution_kind import router as institution_kind_router
from ._office_holding import router as office_holding_router
from ._party import router as party_router
from ._party_leadership import router as party_leadership_router
from ._party_membership import router as party_membership_router
from ._party_position import router as party_position_router
from ._person import router as person_router
from ._simulation import router as simulation_router
from ._virtual_timeline import router as timeline_router


__all__ = [
    "country_router",
    "institution_router",
    "institution_kind_router",
    "office_holding_router",
    "party_router",
    "party_leadership_router",
    "party_membership_router",
    "party_position_router",
    "person_router",
    "simulation_router",
    "timeline_router",
]

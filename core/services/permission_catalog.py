from collections import defaultdict
from typing import Dict, Iterable, List, Optional

from core.schemas import PermissionCatalogItem


def _match_rank(name: str, query: str) -> int:
    normalized = name.casefold()
    if normalized == query:
        return 0
    if normalized.startswith(query):
        return 1
    return 2


def build_permission_catalog(
    permissions: Iterable,
    endpoint_index: Dict[str, List[str]],
    q: Optional[str] = None,
) -> List[dict]:
    query = q.strip().casefold() if q and q.strip() else None
    groups = defaultdict(list)
    for permission in permissions:
        searchable = f"{permission.name} {permission.description or ''} {permission.area or ''}".casefold()
        if query and query not in searchable:
            continue
        groups[permission.area or "미분류"].append(
            PermissionCatalogItem(
                id=permission.id,
                name=permission.name,
                description=permission.description,
                area=permission.area,
                endpoints=sorted(endpoint_index.get(permission.name, [])),
            )
        )
    result = []
    for area in sorted(groups):
        items = groups[area]
        items.sort(key=lambda item: ((_match_rank(item.name, query) if query else 0), item.name))
        result.append({"area": area, "items": items})
    return result

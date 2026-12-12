from typing import Any, Callable

from services.place_service import PlaceSearchService


def create_search_places_node(search_func: Callable):
    """
    创建生活服务地点搜索节点。
    """

    service = PlaceSearchService(
        search_func=search_func,
        max_distance=5000,
        max_results=5,
    )

    def search_places_node(state: dict[str, Any]) -> dict[str, Any]:

        tasks = state.get("tasks", [])

        if not tasks:
            return {
                "errors": ["没有可供搜索的生活事务"],
                "status": "failed",
            }

        try:
            candidates = service.search_for_tasks(
                tasks=tasks,
                start_location=state.get("start_location"),
            )

            if not candidates:
                return {
                    "place_candidates": [],
                    "status": "places_not_found",
                }

            return {
                "place_candidates": candidates,
                "status": "places_found",
            }

        except Exception as exc:
            return {
                "errors": [f"地点搜索失败：{str(exc)}"],
                "status": "failed",
            }

    return search_places_node
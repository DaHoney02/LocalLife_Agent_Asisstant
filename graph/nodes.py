from typing import Any, Callable

from services.place_service import PlaceSearchService
from services.route_service import RoutePlanningService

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

def create_route_planning_node(
        geocode_func:Callable,
        route_func:Callable
):
    """创建多任务离线规划节点"""
    route_service=RoutePlanningService(
        route_func=route_func
    )
    def route_planning_node(state:dict[str,Any])->dict[str,Any]:
        start_location=state.get("start_location")
        tasks=state.get("tasks",[])
        candidates=state.get("place_candidates",[])

        if not start_location:
            return {
                "route_segments": [],
                "non_blocking_warnings": [
                    "未提供起点地址，暂时无法计算交通路线"
                ],
                "status": "route_unavailable",
            }

        try:
            geocode_result=geocode_func(start_location)
            locations=geocode_result.get("locations",[])
            if not locations:
                return {
                    "route_segments": [],
                    "non_blocking_warnings": [
                        "起点地址无法转换为经纬度，请检查地址"
                    ],
                    "status": "route_unavailable",
                }
            # 暂时采用地理编码返回的第一个匹配结果。
            start_point = locations[0]

            result = route_service.build_routes(
                tasks=tasks,
                place_candidates=candidates,
                start_location=start_location,
                start_coordinate=start_point["location"],
                start_city_code=start_point.get("citycode"),
            )
            # 先保留前序节点的提示
            warnings = list(
                state.get("non_blocking_warnings", [])
            )

            # 再合并当前路线节点的提示
            warnings.extend(result["warnings"])

            return {
                "route_segments": result["route_segments"],
                "execution_order": result["execution_order"],
                "non_blocking_warnings":  list(dict.fromkeys(warnings)),
                "total_travel_minutes": result["total_travel_minutes"],
                "status": (
                    "routes_generated"
                    if result["route_segments"]
                    else "route_unavailable"
                ),
            }

        except Exception as exc:
            return {
                "route_segments": [],
                "non_blocking_warnings": [
                    f"路线规划失败：{exc}"
                ],
                "status": "route_unavailable",
            }

    return route_planning_node

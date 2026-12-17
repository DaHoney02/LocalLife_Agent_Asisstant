
import re
from typing import Any, Callable

from services.place_service import PlaceSearchService
from services.route_service import RoutePlanningService


def create_search_places_node(
    search_func: Callable,
    geocode_func: Callable,
):
    """创建附近 POI 搜索节点。"""

    service = PlaceSearchService(
        search_func=search_func,
        max_distance=5000,
        max_results=5,
    )

    def search_places_node(
        state: dict[str, Any],
    ) -> dict[str, Any]:

        tasks = state.get("tasks", [])
        start_location = state.get("start_location")

        if not tasks:
            return {
                "errors": ["没有可供搜索的生活事务"],
                "status": "failed",
            }

        if not start_location:
            return {
                "errors": ["缺少出发地点，无法搜索附近服务"],
                "status": "failed",
            }

        try:
            # 从起点地址提取城市名称，例如深圳市
            match = re.search(
                r"[\u4e00-\u9fff]{2,}(?:市|州|地区|盟)",
                start_location,
            )

            city = match.group(0) if match else ""

            # 先地理编码，获取起点坐标
            geocode_result = geocode_func(
                start_location,
                city,
            )

            locations = geocode_result.get(
                "locations", []
            )

            if not locations:
                return {
                    "errors": ["无法获取起点经纬度"],
                    "status": "failed",
                }

            # 优先匹配包含目标城市的地址
            matched_locations = [
                item for item in locations
                if city and city in item.get("address", "")
            ]

            if not matched_locations:
                return {
                    "errors": [
                        f"起点地理编码结果与目标城市「{city}」不匹配"
                    ],
                    "status": "failed",
                }

            start_point = matched_locations[0]

            center_coordinate = start_point.get("location")
            city_code = start_point.get("citycode")

            if not center_coordinate or not city_code:
                return {
                    "errors": ["起点坐标或城市编码缺失"],
                    "status": "failed",
                }

            # 使用真实坐标搜索附近 POI
            candidates = service.search_for_tasks(
                tasks=tasks,
                center_coordinate=center_coordinate,
            )

            if not candidates:
                return {
                    "place_candidates": [],
                    "start_coordinate": center_coordinate,
                    "start_city_code": city_code,
                    "errors": ["起点附近没有找到有效生活服务地点"],
                    "status": "places_not_found",
                }

            return {
                "place_candidates": candidates,
                "start_coordinate": center_coordinate,
                "start_city_code": city_code,
                "status": "places_found",
            }

        except Exception as exc:
            return {
                "errors": [f"附近地点搜索失败：{exc}"],
                "status": "failed",
            }

    return search_places_node




def create_route_planning_node(
    geocode_func: Callable,
    route_func: Callable,
):
    """创建多候选地点路线优化节点。"""

    route_service = RoutePlanningService(
        route_func=route_func,
        beam_width=5,
    )

    def route_planning_node(state: dict[str, Any]) -> dict[str, Any]:

        start_location = state.get("start_location")
        tasks = state.get("tasks", [])
        candidates = state.get("place_candidates", [])

        if not start_location:
            return {
                "route_segments": [],
                "non_blocking_warnings": ["未提供起点地址"],
                "status": "route_unavailable",
            }

        try:
            # 优先复用 POI 搜索节点已经获取的坐标。
            start_coordinate = state.get("start_coordinate")
            start_city_code = state.get("start_city_code")

            # 兼容旧状态：没有缓存时再执行地理编码。
            if not start_coordinate or not start_city_code:
                geocode_result = geocode_func(start_location)
                locations = geocode_result.get("locations", [])

                if not locations:
                    return {
                        "route_segments": [],
                        "non_blocking_warnings": [
                            "起点地址无法转换为经纬度"
                        ],
                        "status": "route_unavailable",
                    }

                start_point = locations[0]
                start_coordinate = start_point.get("location")
                start_city_code = start_point.get("citycode")

            if not start_coordinate or not start_city_code:
                return {
                    "route_segments": [],
                    "non_blocking_warnings": [
                        "缺少有效的起点坐标或城市编码"
                    ],
                    "status": "route_unavailable",
                }

            result = route_service.build_routes(
                tasks=tasks,
                place_candidates=candidates,
                start_location=start_location,
                start_coordinate=start_coordinate,
                start_city_code=start_city_code,
            )

            warnings = list(
                state.get("non_blocking_warnings", [])
            )
            warnings.extend(result["warnings"])

            return {
                "route_segments": result["route_segments"],
                "execution_order": result["execution_order"],
                "total_travel_minutes": result["total_travel_minutes"],
                "non_blocking_warnings": list(
                    dict.fromkeys(warnings)
                ),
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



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
                if city and city in (item.get("address") or "")
            ]

            if city and not matched_locations:
                return {
                    "errors": [f"起点地理编码结果与目标城市「{city}」不匹配"],
                    "status": "failed",
                }
            if not city:
                # 未写城市时只接受唯一坐标，避免把同名地点误当起点。
                locations = list({item.get("location"): item for item in locations
                                  if item.get("location")}.values())
                if len(locations) != 1:
                    return {
                        "errors": ["起点存在多个匹配，请补充所在城市和详细地址。"],
                        "status": "failed",
                    }
            start_point = matched_locations[0] if city else locations[0]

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
    """创建多任务、多候选地点联合路线优化节点。"""

    route_service = RoutePlanningService(
        route_func=route_func,
        beam_width=5,
        max_candidates=5,
    )

    def route_planning_node(
        state: dict[str, Any],
    ) -> dict[str, Any]:

        start_location = state.get("start_location")
        tasks = state.get("tasks", [])
        candidates = state.get("place_candidates", [])

        # 最终目的地意图和具体地址分开读取
        end_location = state.get("end_location")
        end_location_address = state.get("end_location_address")

        if not start_location:
            return {
                "route_segments": [],
                "execution_order": [],
                "total_travel_minutes": 0,
                "non_blocking_warnings": ["未提供起点地址"],
                "status": "route_unavailable",
                "final_route": None,
            }

        try:
            # 优先复用 POI 搜索节点已经获取的坐标
            start_coordinate = state.get("start_coordinate")
            start_city_code = state.get("start_city_code")

            # 兼容旧状态：没有缓存时再执行地理编码
            if not start_coordinate or not start_city_code:

                geocode_result = geocode_func(start_location)
                locations = geocode_result.get("locations", [])
                if not locations:
                    return {
                        "route_segments": [],
                        "execution_order": [],
                        "total_travel_minutes": 0,
                        "non_blocking_warnings": [
                            "起点地址无法转换为经纬度"
                        ],
                        "status": "route_unavailable",
                        "final_route": None,
                    }

                start_point = locations[0]

                start_coordinate = start_point.get("location")
                start_city_code = start_point.get("citycode")

            if not start_coordinate or not start_city_code:
                return {
                    "route_segments": [],
                    "execution_order": [],
                    "total_travel_minutes": 0,
                    "non_blocking_warnings": [
                        "缺少有效的起点坐标或城市编码"
                    ],
                    "status": "route_unavailable",
                    "final_route": None,
                }

            # 读取任务顺序约束
            preserve_task_order = state.get(
                "preserve_task_order",
                True,
            )

            # 执行多任务联合路线规划
            result = route_service.build_routes(
                tasks=tasks,
                place_candidates=candidates,
                start_location=start_location,
                start_coordinate=start_coordinate,
                start_city_code=start_city_code,
                preserve_task_order=preserve_task_order,
            )

            # 统一维护警告，避免后续重新初始化导致信息丢失
            warnings = list(
                state.get("non_blocking_warnings", [])
            )
            warnings.extend(result.get("warnings", []))

            route_segments = list(
                result.get("route_segments", [])
            )

            execution_order = result.get(
                "execution_order", []
            )

            final_route = None
            final_travel_minutes = 0

            # ==================================================
            # 最终目的地路线规划
            # 最后一个任务地点 -> 用户指定的最终目的地
            # ==================================================

            if end_location or end_location_address:

                # 只有意图，没有具体地址时不调用地理编码
                if not end_location_address:
                    warnings.append(
                        f"用户指定了最终目的地「{end_location}」，"
                        "但没有提供具体地址，无法规划终点路线"
                    )

                    final_route = {
                        "segment_type": "final_destination",
                        "task_index": None,
                        "from_task_index": None,
                        "destination_name": end_location,
                        "destination_address": None,
                        "status": "unavailable",
                        "duration_minutes": None,
                        "selected_option": None,
                    }

                else:
                    # 获取最后一个有效任务地点
                    last_item = next(
                        (
                            item
                            for item in reversed(execution_order)
                            if item.get("place")
                        ),
                        None,
                    )

                    if not last_item:
                        warnings.append(
                            "用户指定了最终目的地，但没有最后一个任务地点，"
                            "无法规划终点路线"
                        )

                        final_route = {
                            "segment_type": "final_destination",
                            "task_index": None,
                            "from_task_index": None,
                            "destination_name": end_location,
                            "destination_address": end_location_address,
                            "status": "unavailable",
                            "duration_minutes": None,
                            "selected_option": None,
                        }

                    else:
                        last_task_index = last_item.get("task_index")
                        last_place = last_item.get("place") or {}

                        # 检查最后一个任务是否有可用路线
                        last_task_route = next(
                            (
                                segment
                                for segment in route_segments
                                if (
                                    segment.get("segment_type")
                                    != "final_destination"
                                    and segment.get("task_index")
                                    == last_task_index
                                )
                            ),
                            None,
                        )

                        if (
                            not last_task_route
                            or last_task_route.get("status") != "available"
                        ):
                            final_route = {
                                "segment_type": "final_destination",
                                "task_index": None,
                                "from_task_index": last_task_index,
                                "destination_name": end_location,
                                "destination_address": end_location_address,
                                "status": "unavailable",
                                "duration_minutes": None,
                                "selected_option": None,
                            }

                            warnings.append(
                                "最后一个任务地点尚未确认可达，"
                                "无法可靠规划最终目的地路线"
                            )

                        else:
                            try:
                                # 使用具体地址提取城市，不能使用
                                # “回家”“去公司”等目的地意图进行地理编码
                                city_match = re.search(
                                    r"[\u4e00-\u9fff]{2,}(?:市|州|地区|盟)",
                                    end_location_address,
                                )

                                end_city = (
                                    city_match.group(0)
                                    if city_match
                                    else ""
                                )

                                # 未明确包含城市时，使用起点城市辅助消歧
                                if not end_city:
                                    start_match = re.search(
                                        r"[\u4e00-\u9fff]{2,}(?:市|州|地区|盟)",
                                        start_location,
                                    )

                                    end_city = (
                                        start_match.group(0)
                                        if start_match
                                        else ""
                                    )

                                # 使用具体地址进行地理编码
                                geocode_result = geocode_func(
                                    end_location_address,
                                    end_city,
                                )

                                end_points = geocode_result.get(
                                    "locations", []
                                )

                                # 优先匹配最后一个任务地点所在城市
                                last_city_code = last_place.get(
                                    "citycode"
                                )

                                valid_end_points = [
                                    point
                                    for point in end_points
                                    if (
                                        point.get("location")
                                        and point.get("citycode")
                                    )
                                ]

                                if end_city:
                                    matched_end_points = [
                                        point
                                        for point in valid_end_points
                                        if end_city in (
                                            point.get("address") or ""
                                        )
                                    ]
                                else:
                                    matched_end_points = []

                                # 如果城市名称匹配不到，尝试匹配城市编码
                                if (
                                    not matched_end_points
                                    and last_city_code
                                ):
                                    matched_end_points = [
                                        point
                                        for point in valid_end_points
                                        if (
                                            point.get("citycode")
                                            == last_city_code
                                        )
                                    ]

                                # 不再盲目使用首个结果，避免跨城市误匹配
                                if not matched_end_points:
                                    raise ValueError(
                                        "最终目的地无法匹配到与任务地点同城的有效地址，"
                                        "请用户补充更完整的地址"
                                    )

                                end_point = matched_end_points[0]

                                origin = last_place.get("location")
                                origin_city_code = last_place.get(
                                    "citycode"
                                )

                                destination = end_point.get("location")
                                destination_city_code = end_point.get(
                                    "citycode"
                                )

                                if not origin or not destination:
                                    raise ValueError(
                                        "最终目的地路线缺少有效起终点坐标"
                                    )

                                # 查询最后一个任务地点到最终目的地的路线
                                route_result = route_func(
                                    origin=origin,
                                    destination=destination,
                                    origin_city_code=origin_city_code,
                                    dest_city_code=destination_city_code,
                                )

                                options = route_result.get(
                                    "public_transport_options",
                                    [],
                                )

                                best_option = (
                                    route_service._get_best_option(
                                        options
                                    )
                                )

                                if best_option is None:
                                    raise ValueError(
                                        "最终目的地没有可用的公共交通方案"
                                    )

                                duration_seconds = best_option.get(
                                    "duration"
                                )

                                if (
                                    duration_seconds is None
                                    or not isinstance(
                                        duration_seconds,
                                        (int, float),
                                    )
                                    or duration_seconds < 0
                                ):
                                    raise ValueError(
                                        "最终目的地路线耗时数据无效"
                                    )

                                final_travel_minutes = round(
                                    duration_seconds / 60,
                                    1,
                                )

                                final_route = {
                                    "segment_type": "final_destination",
                                    "task_index": None,
                                    "from_task_index": last_task_index,
                                    "from_location": origin,
                                    "to_location": destination,
                                    "from_city_code": origin_city_code,
                                    "to_city_code": destination_city_code,
                                    "destination_name": (
                                        end_location
                                        or end_location_address
                                    ),
                                    "destination_address": end_location_address,
                                    "distance": route_result.get("distance"),
                                    "duration_seconds": duration_seconds,
                                    "duration_minutes": final_travel_minutes,
                                    "selected_option": best_option,
                                    "all_options": options,
                                    "status": "available",
                                }

                            except Exception as exc:
                                final_route = {
                                    "segment_type": "final_destination",
                                    "task_index": None,
                                    "from_task_index": last_task_index,
                                    "destination_name": (
                                        end_location
                                        or end_location_address
                                    ),
                                    "destination_address": end_location_address,
                                    "status": "unavailable",
                                    "duration_minutes": None,
                                    "selected_option": None,
                                }

                                warnings.append(
                                    f"最终目的地路线规划失败：{exc}"
                                )

                # 将最终目的地路线加入路线集合
                # 供预算、日程和最终校验使用
                if final_route:
                    route_segments.append(final_route)

            # ==================================================
            # 路线可用性检查
            # ==================================================

            # 任务路线与最终目的地路线分开统计
            task_route_segments = [
                segment
                for segment in route_segments
                if (
                    segment.get("segment_type")
                    != "final_destination"
                )
            ]

            final_route_segments = [
                segment
                for segment in route_segments
                if (
                    segment.get("segment_type")
                    == "final_destination"
                )
            ]

            # 检查所有任务路线
            task_routes_available = (
                len(task_route_segments) == len(tasks)
                and all(
                    segment.get("status") == "available"
                    for segment in task_route_segments
                )
                and len(execution_order) == len(tasks)
                and all(
                    item.get("place") is not None
                    for item in execution_order
                )
            )

            # 检查最终目的地路线
            if end_location or end_location_address:
                final_route_available = (
                    len(final_route_segments) == 1
                    and final_route_segments[0].get("status")
                    == "available"
                    and final_route_segments[0].get(
                        "duration_minutes"
                    ) is not None
                )
            else:
                final_route_available = True

            # 汇总所有路线状态
            all_routes_available = (
                task_routes_available
                and final_route_available
            )

            # 任务路线总耗时 + 最终目的地路线耗时
            total_travel_minutes = (
                result.get("total_travel_minutes", 0)
                + final_travel_minutes
            )

            return {
                "route_segments": route_segments,
                "execution_order": execution_order,
                "total_travel_minutes": total_travel_minutes,
                "final_route": final_route,
                "non_blocking_warnings": list(
                    dict.fromkeys(warnings)
                ),
                "status": (
                    "routes_generated"
                    if all_routes_available
                    else "route_unavailable"
                ),
            }

        except Exception as exc:
            return {
                "route_segments": [],
                "execution_order": [],
                "total_travel_minutes": 0,
                "final_route": None,
                "non_blocking_warnings": [
                    f"路线规划失败：{exc}"
                ],
                "status": "route_unavailable",
            }

    return route_planning_node

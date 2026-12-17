
from typing import Any, Callable


class RoutePlanningService:
    """基于累计公共交通耗时，优化多任务地点组合。"""

    def __init__(
        self,
        route_func: Callable,
        beam_width: int = 5,
    ):
        self.route_func = route_func
        self.beam_width = beam_width

    @staticmethod
    def _to_int(value: Any, default: int = 0) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    @classmethod
    def _get_best_option(
        cls,
        options: list[dict],
    ) -> dict | None:
        """优先选择耗时最短的公共交通方案，同耗时比较步行距离。"""

        valid_options = []

        for option in options:
            duration = cls._to_int(option.get("duration"), -1)

            if duration < 0:
                continue

            walking_distance = cls._to_int(
                option.get("walking_distance"),
                0,
            )

            valid_options.append({
                **option,
                "duration": duration,
                "walking_distance": walking_distance,
            })

        if not valid_options:
            return None

        return min(
            valid_options,
            key=lambda item: (
                item["duration"],
                item["walking_distance"],
            ),
        )

    @staticmethod
    def _get_task_candidates(
        candidates: list[dict[str, Any]],
        task_index: int,
    ) -> list[dict]:
        """获取当前任务的全部有效地点候选。"""

        matched = [
            item
            for item in candidates
            if item.get("task_index") == task_index
            and item.get("location")
        ]

        return matched[:5]

    def build_routes(
        self,
        tasks: list[dict[str, Any]],
        place_candidates: list[dict[str, Any]],
        start_location: str,
        start_coordinate: str,
        start_city_code: str,
    ) -> dict[str, Any]:

        if not start_coordinate:
            raise ValueError("起点坐标不能为空")

        if not start_city_code:
            raise ValueError("起点城市编码不能为空")

        # 路线查询缓存，避免重复请求相同起终点。
        route_cache: dict[tuple, dict] = {}

        # 每个状态代表一种当前可行的地点组合。
        beam = [{
            "current_coordinate": start_coordinate,
            "current_city_code": start_city_code,
            "current_task_index": None,
            "total_seconds": 0,
            "total_distance": 0,
            "route_segments": [],
            "execution_order": [],
            "warnings": [],
        }]

        for task_index, task in enumerate(tasks):
            task_candidates = self._get_task_candidates(
                place_candidates,
                task_index,
            )

            # 当前任务没有候选地点，不影响后续任务继续规划。
            if not task_candidates:
                for item in beam:
                    item["execution_order"].append({
                        "task_index": task_index,
                        "task": task,
                        "place": None,
                    })
                    item["warnings"].append(
                        f"任务「{task.get('title', '未命名任务')}」"
                        "没有可用于路线规划的地点"
                    )
                continue

            expanded = []

            for current in beam:
                for place in task_candidates:
                    destination = place["location"]
                    destination_city_code = place.get("citycode")

                    if not destination_city_code:
                        continue

                    cache_key = (
                        current["current_coordinate"],
                        destination,
                        current["current_city_code"],
                        destination_city_code,
                    )

                    try:
                        if cache_key not in route_cache:
                            route_cache[cache_key] = self.route_func(
                                origin=current["current_coordinate"],
                                destination=destination,
                                origin_city_code=current["current_city_code"],
                                dest_city_code=destination_city_code,
                            )

                        route_result = route_cache[cache_key]

                        options = route_result.get(
                            "public_transport_options",
                            [],
                        )

                        best_option = self._get_best_option(options)

                        if best_option is None:
                            continue

                        duration = best_option["duration"]

                        distance = self._to_int(
                            route_result.get("distance"),
                            0,
                        )

                        segment = {
                            "from_location": current["current_coordinate"],
                            "to_location": destination,
                            "from_city_code": current["current_city_code"],
                            "to_city_code": destination_city_code,
                            "from_task_index": current["current_task_index"],
                            "task_index": task_index,
                            "task_title": task.get("title"),
                            "place_id": place.get("place_id"),
                            "place_name": place.get("name"),
                            "distance": route_result.get("distance"),
                            "duration_seconds": duration,
                            "duration_minutes": round(duration / 60, 1),
                            "selected_option": best_option,
                            "all_options": options,
                        }

                        expanded.append({
                            "current_coordinate": destination,
                            "current_city_code": destination_city_code,
                            "current_task_index": task_index,
                            "total_seconds": (
                                current["total_seconds"] + duration
                            ),
                            "total_distance": (
                                current["total_distance"] + distance
                            ),
                            "route_segments": (
                                current["route_segments"] + [segment]
                            ),
                            "execution_order": (
                                current["execution_order"] + [{
                                    "task_index": task_index,
                                    "task": task,
                                    "place": place,
                                }]
                            ),
                            "warnings": list(current["warnings"]),
                        })

                    except Exception:
                        # 单个候选路线失败，不影响其他候选路线。
                        continue

            if expanded:
                # 保留累计耗时最短的前 N 个组合。
                expanded.sort(
                    key=lambda item: (
                        item["total_seconds"],
                        item["total_distance"],
                    )
                )

                beam = expanded[:self.beam_width]

            else:
                # 当前任务所有候选都无法获得有效路线。
                # 保留距离最近的候选，避免整个计划中断。
                fallback = min(
                    task_candidates,
                    key=lambda item: self._to_int(
                        item.get("distance"),
                        10**9,
                    ),
                )

                for item in beam:
                    item["execution_order"].append({
                        "task_index": task_index,
                        "task": task,
                        "place": fallback,
                    })

                    item["warnings"].append(
                        f"任务「{task.get('title')}」"
                        "未获取到有效公共交通路线，"
                        "暂时保留距离最近的地点"
                    )

                    # 后续任务仍以该地点作为路线起点。
                    item["current_coordinate"] = fallback["location"]

                    if fallback.get("citycode"):
                        item["current_city_code"] = fallback["citycode"]

                    item["current_task_index"] = task_index

        # 最终选择累计耗时最短的组合。
        best_plan = min(
            beam,
            key=lambda item: (
                item["total_seconds"],
                item["total_distance"],
            ),
        )

        total_seconds = best_plan["total_seconds"]

        return {
            "route_segments": best_plan["route_segments"],
            "execution_order": best_plan["execution_order"],
            "total_travel_seconds": total_seconds,
            "total_travel_minutes": round(
                total_seconds / 60,
                1,
            ),
            "warnings": list(dict.fromkeys(best_plan["warnings"])),
        }

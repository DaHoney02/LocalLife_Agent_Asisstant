
from typing import Any, Callable


class RoutePlanningService:
    """联合优化任务执行顺序与 POI 地点组合。"""

    def __init__(
        self,
        route_func: Callable,
        beam_width: int = 5,
        max_candidates: int = 5,
    ):
        self.route_func = route_func
        self.beam_width = beam_width
        self.max_candidates = max_candidates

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
        """优先选择公共交通耗时最短的方案。"""

        valid_options = []

        for option in options:
            duration = cls._to_int(
                option.get("duration"),
                -1,
            )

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

    def _get_task_candidates(
        self,
        candidates: list[dict[str, Any]],
        task_index: int,
    ) -> list[dict]:
        """获取任务对应的有效 POI 候选。"""

        matched = [
            item
            for item in candidates
            if (
                item.get("task_index") == task_index
                and item.get("location")
            )
        ]

        return matched[:self.max_candidates]

    @staticmethod
    def _get_fallback_place(
        candidates: list[dict],
    ) -> dict:
        """路线不可用时，选择距离起点较近的候选地点。"""

        return min(
            candidates,
            key=lambda item: RoutePlanningService._to_int(
                item.get("distance"),
                10**9,
            ),
        )

    @staticmethod
    def _has_special_constraints(
        tasks: list[dict[str, Any]],
    ) -> bool:
        """
        判断任务是否存在优先级或截止时间约束。

        为避免破坏用户的业务意图，
        此类任务暂不进行自动顺序重排。
        """

        for task in tasks:
            priority = RoutePlanningService._to_int(
                task.get("priority"),
                3,
            )

            if priority != 3:
                return True

            if task.get("deadline"):
                return True

        return False

    @staticmethod
    def _rank_plan(plan: dict) -> tuple:
        """
        方案排序：

        1. 优先减少无可用路线的任务数量。
        2. 再比较累计公共交通耗时。
        3. 最后比较累计路线距离。
        """

        return (
            plan["unavailable_count"],
            plan["total_seconds"],
            plan["total_distance"],
        )

    def build_routes(
        self,
        tasks: list[dict[str, Any]],
        place_candidates: list[dict[str, Any]],
        start_location: str,
        start_coordinate: str,
        start_city_code: str,
        preserve_task_order: bool = True,
    ) -> dict[str, Any]:

        if not start_coordinate:
            raise ValueError("起点坐标不能为空")

        if not start_city_code:
            raise ValueError("起点城市编码不能为空")

        if not tasks:
            return {
                "route_segments": [],
                "execution_order": [],
                "total_travel_seconds": 0,
                "total_travel_minutes": 0,
                "warnings": [],
            }

        warnings = []

        # 存在优先级或截止时间时，保守保留原始顺序。
        if (
            not preserve_task_order
            and self._has_special_constraints(tasks)
        ):
            preserve_task_order = True
            warnings.append(
                "检测到任务优先级或截止时间约束，"
                "本次保留用户原始任务顺序，避免影响任务安排"
            )

        # 确定本次允许搜索的任务索引。
        if preserve_task_order:
            task_orders = [
                tuple(range(len(tasks)))
            ]
        else:
            # 使用有限宽度搜索任务顺序，
            # 不提前生成全部排列，避免阶乘级增长。
            task_orders = None

        # 路线查询缓存。
        # 同一组起终点只请求一次高德接口。
        route_cache: dict[tuple, dict | None] = {}

        initial_plan = {
            "current_coordinate": start_coordinate,
            "current_city_code": start_city_code,
            "current_task_index": None,
            "remaining": tuple(range(len(tasks))),
            "total_seconds": 0,
            "total_distance": 0,
            "unavailable_count": 0,
            "route_segments": [],
            "execution_order": [],
            "warnings": [],
        }

        beam = [initial_plan]

        while beam and beam[0]["remaining"]:

            expanded = []

            for current in beam:

                remaining_indexes = current["remaining"]

                # 固定顺序模式只允许选择剩余任务中的第一项。
                if preserve_task_order:
                    next_indexes = remaining_indexes[:1]
                else:
                    next_indexes = remaining_indexes

                for task_index in next_indexes:

                    task = tasks[task_index]

                    task_candidates = self._get_task_candidates(
                        place_candidates,
                        task_index,
                    )

                    next_remaining = tuple(
                        index
                        for index in remaining_indexes
                        if index != task_index
                    )

                    # 当前任务没有可用地点。
                    if not task_candidates:

                        expanded.append({
                            **current,
                            "remaining": next_remaining,
                            "unavailable_count": (
                                current["unavailable_count"] + 1
                            ),
                            "execution_order": (
                                current["execution_order"] + [{
                                    "task_index": task_index,
                                    "task": task,
                                    "place": None,
                                }]
                            ),
                            "warnings": (
                                current["warnings"] + [
                                    f"任务「{task.get('title', '未命名任务')}」"
                                    "没有找到可用地点"
                                ]
                            ),
                        })

                        continue

                    for place in task_candidates:

                        destination = place["location"]
                        destination_city_code = (
                            place.get("citycode")
                            or current["current_city_code"]
                        )

                        cache_key = (
                            current["current_coordinate"],
                            destination,
                            current["current_city_code"],
                            destination_city_code,
                        )

                        # 缓存路线查询结果，包括失败结果。
                        if cache_key not in route_cache:

                            try:
                                route_cache[cache_key] = (
                                    self.route_func(
                                        origin=current[
                                            "current_coordinate"
                                        ],
                                        destination=destination,
                                        origin_city_code=current[
                                            "current_city_code"
                                        ],
                                        dest_city_code=destination_city_code,
                                    )
                                )

                            except Exception:
                                route_cache[cache_key] = None

                        route_result = route_cache[cache_key]

                        best_option = None

                        if route_result:
                            best_option = self._get_best_option(
                                route_result.get(
                                    "public_transport_options",
                                    [],
                                )
                            )

                        # 路线有效。
                        if best_option is not None:

                            duration = best_option["duration"]

                            distance = self._to_int(
                                route_result.get("distance"),
                                0,
                            )

                            segment = {
                                "from_location": current[
                                    "current_coordinate"
                                ],
                                "to_location": destination,
                                "from_city_code": current[
                                    "current_city_code"
                                ],
                                "to_city_code": destination_city_code,
                                "from_task_index": current[
                                    "current_task_index"
                                ],
                                "task_index": task_index,
                                "task_id": task.get("task_id"),
                                "task_title": task.get("title"),
                                "place_id": place.get("place_id"),
                                "place_name": place.get("name"),
                                "distance": route_result.get("distance"),
                                "duration_seconds": duration,
                                "duration_minutes": round(
                                    duration / 60,
                                    1,
                                ),
                                "selected_option": best_option,
                                "all_options": route_result.get(
                                    "public_transport_options",
                                    [],
                                ),
                                "status": "available",
                            }

                            expanded.append({
                                "current_coordinate": destination,
                                "current_city_code": destination_city_code,
                                "current_task_index": task_index,
                                "remaining": next_remaining,
                                "total_seconds": (
                                    current["total_seconds"] + duration
                                ),
                                "total_distance": (
                                    current["total_distance"] + distance
                                ),
                                "unavailable_count": (
                                    current["unavailable_count"]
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

                        else:
                            # 路线不可用时仍保留任务与地点，
                            # 明确记录缺失路线，不能伪装成零耗时。
                            segment = {
                                "from_location": current[
                                    "current_coordinate"
                                ],
                                "to_location": destination,
                                "from_city_code": current[
                                    "current_city_code"
                                ],
                                "to_city_code": destination_city_code,
                                "from_task_index": current[
                                    "current_task_index"
                                ],
                                "task_index": task_index,
                                "task_id": task.get("task_id"),
                                "task_title": task.get("title"),
                                "place_id": place.get("place_id"),
                                "place_name": place.get("name"),
                                "distance": None,
                                "duration_seconds": None,
                                "duration_minutes": None,
                                "selected_option": None,
                                "all_options": [],
                                "status": "unavailable",
                            }

                            expanded.append({
                                "current_coordinate": destination,
                                "current_city_code": destination_city_code,
                                "current_task_index": task_index,
                                "remaining": next_remaining,
                                "total_seconds": (
                                    current["total_seconds"]
                                ),
                                "total_distance": (
                                    current["total_distance"]
                                ),
                                "unavailable_count": (
                                    current["unavailable_count"] + 1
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
                                "warnings": (
                                    current["warnings"] + [
                                        f"任务「{task.get('title')}」"
                                        "已匹配地点，但没有可用公共交通路线"
                                    ]
                                ),
                            })

            if not expanded:
                break

            # 保留当前阶段最有希望的前 N 个组合。
            expanded.sort(key=self._rank_plan)

            beam = expanded[:self.beam_width]

        if not beam:
            raise RuntimeError("无法生成有效的任务执行方案")

        # 最终选择路线可达性较高、累计耗时较短的方案。
        best_plan = min(
            beam,
            key=self._rank_plan,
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
            "warnings": list(dict.fromkeys(
                warnings + best_plan["warnings"]
            )),
        }
